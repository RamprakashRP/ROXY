package dev.ramprakashraja.roxy.phone;

import android.Manifest;
import android.animation.AnimatorSet;
import android.animation.ObjectAnimator;
import android.animation.ValueAnimator;
import android.annotation.SuppressLint;
import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.media.AudioFormat;
import android.media.AudioRecord;
import android.media.MediaPlayer;
import android.media.MediaRecorder;
import android.os.Build;
import android.os.Bundle;
import android.speech.RecognitionListener;
import android.speech.RecognizerIntent;
import android.speech.SpeechRecognizer;
import android.util.Base64;
import android.view.View;
import android.view.inputmethod.EditorInfo;
import android.widget.Button;
import android.widget.EditText;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import androidx.core.content.ContextCompat;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.util.ArrayList;
import java.util.Locale;
import java.util.concurrent.TimeUnit;

import okhttp3.Call;
import okhttp3.Callback;
import okhttp3.MediaType;
import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.RequestBody;
import okhttp3.Response;

/**
 * Translucent Google-style compact crimson bottom overlay with animated thinking/listening states,
 * low-latency SpeechRecognizer primary capture (+ WAV fallback), and live OS execution.
 */
public class RoxyAssistActivity extends Activity {

    public static final String EXTRA_AUTO_LISTEN = "auto_listen";
    public static final String EXTRA_SOURCE = "source";
    public static final String ACTION_PAUSE_WAKE = "dev.ramprakashraja.roxy.phone.PAUSE_WAKE";
    public static final String ACTION_RESUME_WAKE = "dev.ramprakashraja.roxy.phone.RESUME_WAKE";

    private static final int SAMPLE_RATE = 16000;
    private static final int SPEECH_RMS_THRESHOLD = 700;
    private static final int SILENCE_RMS_THRESHOLD = 420;
    private static final long SILENCE_STOP_MS = 750L;
    private static final long MAX_LISTEN_MS = 7500L;
    private static final MediaType JSON_MEDIA = MediaType.get("application/json; charset=utf-8");

    private TextView tvAssistState;
    private TextView tvAssistReply;
    private TextView tvThinkingLabel;
    private ImageView ivAssistOrb;
    private LinearLayout layoutConfirm;
    private LinearLayout layoutQuickText;
    private LinearLayout layoutThinkingAnim;
    private View dot1;
    private View dot2;
    private View dot3;
    private EditText etAssistText;

    private SpeechRecognizer speechRecognizer;
    private volatile boolean isListening = false;
    private volatile boolean stopRequested = false;
    private Thread recordThread;
    private MediaPlayer mediaPlayer;
    private AnimatorSet thinkingAnimSet;
    private ObjectAnimator orbPulseAnim;

    private final OkHttpClient httpClient = new OkHttpClient.Builder()
            .connectTimeout(10, TimeUnit.SECONDS)
            .readTimeout(25, TimeUnit.SECONDS)
            .build();

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O_MR1) {
            setShowWhenLocked(true);
            setTurnScreenOn(true);
        }
        setContentView(R.layout.activity_assist);

        tvAssistState = findViewById(R.id.tvAssistState);
        tvAssistReply = findViewById(R.id.tvAssistReply);
        tvThinkingLabel = findViewById(R.id.tvThinkingLabel);
        ivAssistOrb = findViewById(R.id.ivAssistOrb);
        layoutConfirm = findViewById(R.id.layoutConfirm);
        layoutQuickText = findViewById(R.id.layoutQuickText);
        layoutThinkingAnim = findViewById(R.id.layoutThinkingAnim);
        dot1 = findViewById(R.id.dot1);
        dot2 = findViewById(R.id.dot2);
        dot3 = findViewById(R.id.dot3);
        etAssistText = findViewById(R.id.etAssistText);

        findViewById(R.id.assistRoot).setOnClickListener(v -> finish());
        findViewById(R.id.btnAssistClose).setOnClickListener(v -> finish());
        findViewById(R.id.btnToggleKeyboard).setOnClickListener(v -> {
            int next = layoutQuickText.getVisibility() == View.VISIBLE ? View.GONE : View.VISIBLE;
            layoutQuickText.setVisibility(next);
            if (next == View.VISIBLE) {
                etAssistText.requestFocus();
            }
        });

        Button btnConfirmYes = findViewById(R.id.btnConfirmYes);
        Button btnConfirmNo = findViewById(R.id.btnConfirmNo);
        Button btnAssistSend = findViewById(R.id.btnAssistSend);

        btnConfirmYes.setOnClickListener(v -> {
            layoutConfirm.setVisibility(View.GONE);
            sendTextTurn("yes");
        });
        btnConfirmNo.setOnClickListener(v -> {
            layoutConfirm.setVisibility(View.GONE);
            sendTextTurn("no");
        });
        btnAssistSend.setOnClickListener(v -> submitTypedText());
        etAssistText.setOnEditorActionListener((v, actionId, event) -> {
            if (actionId == EditorInfo.IME_ACTION_SEND) {
                submitTypedText();
                return true;
            }
            return false;
        });

        ivAssistOrb.setOnClickListener(v -> {
            if (isListening) {
                stopListeningEarly();
            } else {
                startFastVoiceCapture();
            }
        });

        handleIncomingIntent(getIntent());
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        handleIncomingIntent(intent);
    }

    private void handleIncomingIntent(Intent intent) {
        if (!RoxyConfig.hasCredentials(this)) {
            tvAssistState.setText("Bridge not paired yet.");
            tvAssistReply.setVisibility(View.VISIBLE);
            tvAssistReply.setText("Open the ROXY app → Bridge tab to pair once first.");
            return;
        }
        boolean autoListen = intent == null || intent.getBooleanExtra(EXTRA_AUTO_LISTEN, true);
        if (autoListen) {
            startFastVoiceCapture();
        }
    }

    private void submitTypedText() {
        String text = etAssistText.getText().toString().trim();
        if (text.isEmpty()) {
            return;
        }
        etAssistText.setText("");
        stopAllCapture();
        sendTextTurn(text);
    }

    private void stopListeningEarly() {
        stopRequested = true;
        if (speechRecognizer != null) {
            try {
                speechRecognizer.stopListening();
            } catch (Exception ignored) {
            }
        }
    }

    private void stopAllCapture() {
        stopRequested = true;
        isListening = false;
        if (speechRecognizer != null) {
            try {
                speechRecognizer.cancel();
                speechRecognizer.destroy();
            } catch (Exception ignored) {
            }
            speechRecognizer = null;
        }
    }

    private void notifyWakeMonitor(String action) {
        if (RoxyConfig.isWakeWordEnabled(this)) {
            Intent i = new Intent(this, RoxyPhoneService.class);
            i.setAction(action);
            try {
                startService(i);
            } catch (Exception ignored) {
            }
        }
    }

    private void startListeningAnimation() {
        stopThinkingAnimation();
        orbPulseAnim = ObjectAnimator.ofFloat(ivAssistOrb, "alpha", 1.0f, 0.55f);
        orbPulseAnim.setDuration(550);
        orbPulseAnim.setRepeatMode(ValueAnimator.REVERSE);
        orbPulseAnim.setRepeatCount(ValueAnimator.INFINITE);
        orbPulseAnim.start();
    }

    private void startThinkingAnimation(String label) {
        stopListeningAnimation();
        tvThinkingLabel.setText(label);
        layoutThinkingAnim.setVisibility(View.VISIBLE);

        ObjectAnimator a1 = ObjectAnimator.ofFloat(dot1, "translationY", 0f, -10f, 0f);
        a1.setDuration(600);
        a1.setRepeatCount(ValueAnimator.INFINITE);

        ObjectAnimator a2 = ObjectAnimator.ofFloat(dot2, "translationY", 0f, -10f, 0f);
        a2.setDuration(600);
        a2.setStartDelay(150);
        a2.setRepeatCount(ValueAnimator.INFINITE);

        ObjectAnimator a3 = ObjectAnimator.ofFloat(dot3, "translationY", 0f, -10f, 0f);
        a3.setDuration(600);
        a3.setStartDelay(300);
        a3.setRepeatCount(ValueAnimator.INFINITE);

        orbPulseAnim = ObjectAnimator.ofFloat(ivAssistOrb, "rotation", 0f, 360f);
        orbPulseAnim.setDuration(1400);
        orbPulseAnim.setRepeatCount(ValueAnimator.INFINITE);
        orbPulseAnim.start();

        thinkingAnimSet = new AnimatorSet();
        thinkingAnimSet.playTogether(a1, a2, a3);
        thinkingAnimSet.start();
    }

    private void stopListeningAnimation() {
        if (orbPulseAnim != null) {
            orbPulseAnim.cancel();
            orbPulseAnim = null;
        }
        ivAssistOrb.setAlpha(1.0f);
        ivAssistOrb.setRotation(0f);
        ivAssistOrb.setScaleX(1.0f);
        ivAssistOrb.setScaleY(1.0f);
    }

    private void stopThinkingAnimation() {
        layoutThinkingAnim.setVisibility(View.GONE);
        if (thinkingAnimSet != null) {
            thinkingAnimSet.cancel();
            thinkingAnimSet = null;
        }
        dot1.setTranslationY(0f);
        dot2.setTranslationY(0f);
        dot3.setTranslationY(0f);
        stopListeningAnimation();
    }

    private void startFastVoiceCapture() {
        if (isListening) {
            return;
        }
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO)
                != PackageManager.PERMISSION_GRANTED) {
            tvAssistState.setText("Microphone permission missing.");
            return;
        }

        stopMediaPlayer();
        notifyWakeMonitor(ACTION_PAUSE_WAKE);
        isListening = true;
        stopRequested = false;
        layoutConfirm.setVisibility(View.GONE);
        tvAssistReply.setVisibility(View.GONE);
        tvAssistState.setText("Listening, Sir...");
        startListeningAnimation();

        if (!SpeechRecognizer.isRecognitionAvailable(this)) {
            startWavFallbackCapture();
            return;
        }

        try {
            speechRecognizer = SpeechRecognizer.createSpeechRecognizer(this);
            speechRecognizer.setRecognitionListener(new RecognitionListener() {
                @Override
                public void onReadyForSpeech(Bundle params) {
                }

                @Override
                public void onBeginningOfSpeech() {
                }

                @Override
                public void onRmsChanged(float rmsdB) {
                    float norm = Math.max(0.0f, Math.min(1.0f, (rmsdB + 2.0f) / 12.0f));
                    float scale = 1.0f + (norm * 0.28f);
                    ivAssistOrb.setScaleX(scale);
                    ivAssistOrb.setScaleY(scale);
                }

                @Override
                public void onBufferReceived(byte[] buffer) {
                }

                @Override
                public void onEndOfSpeech() {
                    isListening = false;
                    startThinkingAnimation("Processing...");
                }

                @Override
                public void onError(int error) {
                    isListening = false;
                    stopAllCapture();
                    if (error == SpeechRecognizer.ERROR_NO_MATCH
                            || error == SpeechRecognizer.ERROR_SPEECH_TIMEOUT) {
                        stopThinkingAnimation();
                        tvAssistState.setText("Tap orb to speak again.");
                        notifyWakeMonitor(ACTION_RESUME_WAKE);
                    } else {
                        // Fall back automatically to WAV upload if Android STT errored
                        startWavFallbackCapture();
                    }
                }

                @Override
                public void onResults(Bundle results) {
                    isListening = false;
                    ArrayList<String> matches = results.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION);
                    String spoken = (matches != null && !matches.isEmpty()) ? matches.get(0).trim() : "";
                    stopAllCapture();
                    if (spoken.isEmpty()) {
                        stopThinkingAnimation();
                        tvAssistState.setText("Tap orb to speak again.");
                        notifyWakeMonitor(ACTION_RESUME_WAKE);
                        return;
                    }
                    tvAssistState.setText("\"" + spoken + "\"");
                    sendTextTurn(spoken);
                }

                @Override
                public void onPartialResults(Bundle partialResults) {
                    ArrayList<String> partial = partialResults.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION);
                    if (partial != null && !partial.isEmpty() && !partial.get(0).trim().isEmpty()) {
                        tvAssistState.setText("\"" + partial.get(0).trim() + "\"");
                    }
                }

                @Override
                public void onEvent(int eventType, Bundle params) {
                }
            });

            Intent sttIntent = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
            sttIntent.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
            sttIntent.putExtra(RecognizerIntent.EXTRA_LANGUAGE, Locale.US.toString());
            sttIntent.putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true);
            sttIntent.putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_COMPLETE_SILENCE_LENGTH_MILLIS, 750L);
            sttIntent.putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_POSSIBLY_COMPLETE_SILENCE_LENGTH_MILLIS, 700L);
            speechRecognizer.startListening(sttIntent);
        } catch (Exception e) {
            stopAllCapture();
            startWavFallbackCapture();
        }
    }

    @SuppressLint("MissingPermission")
    private void startWavFallbackCapture() {
        isListening = true;
        stopRequested = false;
        runOnUiThread(() -> {
            tvAssistState.setText("Listening, Sir...");
            startListeningAnimation();
        });

        recordThread = new Thread(() -> {
            int minBuf = AudioRecord.getMinBufferSize(
                    SAMPLE_RATE,
                    AudioFormat.CHANNEL_IN_MONO,
                    AudioFormat.ENCODING_PCM_16BIT
            );
            int bufSize = Math.max(minBuf, SAMPLE_RATE / 5);
            AudioRecord recorder = null;
            ByteArrayOutputStream pcmStream = new ByteArrayOutputStream();
            try {
                recorder = new AudioRecord(
                        MediaRecorder.AudioSource.VOICE_RECOGNITION,
                        SAMPLE_RATE,
                        AudioFormat.CHANNEL_IN_MONO,
                        AudioFormat.ENCODING_PCM_16BIT,
                        bufSize
                );
                if (recorder.getState() != AudioRecord.STATE_INITIALIZED) {
                    runOnUiThread(() -> {
                        stopThinkingAnimation();
                        tvAssistState.setText("Mic unavailable — tap ⌨ to type.");
                    });
                    return;
                }
                recorder.startRecording();
                short[] frame = new short[640];
                long startMs = System.currentTimeMillis();
                boolean speechStarted = false;
                long silenceSinceMs = 0L;

                while (!stopRequested) {
                    int read = recorder.read(frame, 0, frame.length);
                    if (read <= 0) {
                        continue;
                    }
                    double sumSq = 0;
                    ByteBuffer bb = ByteBuffer.allocate(read * 2).order(ByteOrder.LITTLE_ENDIAN);
                    for (int i = 0; i < read; i++) {
                        short s = frame[i];
                        sumSq += (double) s * s;
                        bb.putShort(s);
                    }
                    pcmStream.write(bb.array());

                    double rms = Math.sqrt(sumSq / read);
                    float scale = (float) Math.min(1.30, 1.0 + (rms / 4000.0));
                    runOnUiThread(() -> {
                        ivAssistOrb.setScaleX(scale);
                        ivAssistOrb.setScaleY(scale);
                    });

                    long now = System.currentTimeMillis();
                    if (rms >= SPEECH_RMS_THRESHOLD) {
                        speechStarted = true;
                        silenceSinceMs = 0L;
                    } else if (speechStarted && rms < SILENCE_RMS_THRESHOLD) {
                        if (silenceSinceMs == 0L) {
                            silenceSinceMs = now;
                        } else if (now - silenceSinceMs >= SILENCE_STOP_MS) {
                            break;
                        }
                    }
                    if (now - startMs >= MAX_LISTEN_MS) {
                        break;
                    }
                }
            } catch (Exception e) {
                runOnUiThread(() -> {
                    stopThinkingAnimation();
                    tvAssistState.setText("Mic error: " + e.getMessage());
                });
            } finally {
                isListening = false;
                if (recorder != null) {
                    try {
                        recorder.stop();
                        recorder.release();
                    } catch (Exception ignored) {
                    }
                }
            }

            byte[] pcm = pcmStream.toByteArray();
            if (pcm.length < 3200) {
                runOnUiThread(() -> {
                    stopThinkingAnimation();
                    tvAssistState.setText("Tap orb to speak again.");
                });
                notifyWakeMonitor(ACTION_RESUME_WAKE);
                return;
            }
            byte[] wav = wrapPcmAsWav(pcm, SAMPLE_RATE);
            String b64 = Base64.encodeToString(wav, Base64.NO_WRAP);
            sendAudioTurn(b64);
        });
        recordThread.start();
    }

    private void sendAudioTurn(String audioBase64) {
        try {
            JSONObject body = new JSONObject();
            body.put("audio_base64", audioBase64);
            body.put("mime_type", "audio/wav");
            body.put("sample_rate", SAMPLE_RATE);
            body.put("include_audio", false);
            dispatchBridgeTurn(body, "Thinking...");
        } catch (Exception e) {
            stopThinkingAnimation();
            tvAssistState.setText("Failed to encode audio.");
            notifyWakeMonitor(ACTION_RESUME_WAKE);
        }
    }

    private void sendTextTurn(String text) {
        try {
            JSONObject body = new JSONObject();
            body.put("text", text);
            body.put("include_audio", false);
            dispatchBridgeTurn(body, "Thinking...");
        } catch (Exception e) {
            stopThinkingAnimation();
            tvAssistState.setText("Failed to build request.");
        }
    }

    private void dispatchBridgeTurn(JSONObject body, String thinkingLabel) {
        String gatewayUrl = RoxyConfig.getGatewayUrl(this);
        String token = RoxyConfig.getDeviceToken(this);
        runOnUiThread(() -> startThinkingAnimation(thinkingLabel));

        Request req = new Request.Builder()
                .url(gatewayUrl + "/v1/bridges/mobile")
                .addHeader("Authorization", "Bearer " + token)
                .post(RequestBody.create(body.toString(), JSON_MEDIA))
                .build();

        httpClient.newCall(req).enqueue(new Callback() {
            @Override
            public void onFailure(Call call, IOException e) {
                notifyWakeMonitor(ACTION_RESUME_WAKE);
                runOnUiThread(() -> {
                    stopThinkingAnimation();
                    tvAssistState.setText("Network error: " + e.getMessage());
                });
            }

            @Override
            public void onResponse(Call call, Response response) throws IOException {
                notifyWakeMonitor(ACTION_RESUME_WAKE);
                String raw = response.body() != null ? response.body().string() : "";
                if (!response.isSuccessful()) {
                    runOnUiThread(() -> {
                        stopThinkingAnimation();
                        tvAssistState.setText("Gateway HTTP " + response.code());
                    });
                    return;
                }
                try {
                    JSONObject json = new JSONObject(raw);
                    boolean silenced = json.optBoolean("silence_filtered", false);
                    String reply = json.optString("reply_text", "").trim();
                    String audioB64 = json.optString("audio_base64", "").trim();
                    JSONObject pending = json.optJSONObject("pending_confirmation");
                    JSONArray queued = json.optJSONArray("queued_phone_actions");

                    if (queued != null) {
                        for (int i = 0; i < queued.length(); i++) {
                            JSONObject item = queued.optJSONObject(i);
                            if (item == null) {
                                continue;
                            }
                            String actionId = item.optString("action_id", "");
                            String actionType = item.optString("action_type", "");
                            JSONObject actionPayload = item.optJSONObject("payload");
                            if (actionPayload == null) {
                                actionPayload = item;
                            }
                            if (RoxyConfig.markActionIfNew(RoxyAssistActivity.this, actionId)) {
                                OsActionExecutor.executeAction(RoxyAssistActivity.this, actionType, actionPayload);
                            }
                        }
                    }

                    runOnUiThread(() -> {
                        stopThinkingAnimation();
                        if (silenced) {
                            tvAssistState.setText("Didn't catch speech — tap orb to retry.");
                            return;
                        }
                        String spokenReply = reply.isEmpty() ? "Done, Sir." : reply;
                        tvAssistState.setText("ROXY");
                        tvAssistReply.setVisibility(View.VISIBLE);
                        tvAssistReply.setText(spokenReply);
                        layoutConfirm.setVisibility(pending != null ? View.VISIBLE : View.GONE);
                        if (!audioB64.isEmpty()) {
                            playBase64Audio(audioB64);
                        } else {
                            speakReplyAsync(spokenReply);
                        }
                    });
                } catch (Exception ex) {
                    runOnUiThread(() -> {
                        stopThinkingAnimation();
                        tvAssistState.setText("Invalid response from ROXY.");
                    });
                }
            }
        });
    }

    private void speakReplyAsync(String text) {
        if (text == null || text.trim().isEmpty()) {
            return;
        }
        String gatewayUrl = RoxyConfig.getGatewayUrl(this);
        String token = RoxyConfig.getDeviceToken(this);
        try {
            JSONObject payload = new JSONObject();
            payload.put("text", text);
            Request req = new Request.Builder()
                    .url(gatewayUrl + "/v1/voice/speak")
                    .addHeader("Authorization", "Bearer " + token)
                    .post(RequestBody.create(payload.toString(), JSON_MEDIA))
                    .build();

            httpClient.newCall(req).enqueue(new Callback() {
                @Override
                public void onFailure(Call call, IOException e) {
                }

                @Override
                public void onResponse(Call call, Response response) throws IOException {
                    try (response) {
                        if (!response.isSuccessful() || response.body() == null) {
                            return;
                        }
                        byte[] mp3 = response.body().bytes();
                        if (mp3.length == 0 || isFinishing() || isDestroyed()) {
                            return;
                        }
                        runOnUiThread(() -> playMp3Bytes(mp3));
                    }
                }
            });
        } catch (Exception ignored) {
        }
    }

    private void playBase64Audio(String audioB64) {
        try {
            playMp3Bytes(Base64.decode(audioB64, Base64.DEFAULT));
        } catch (Exception e) {
            Toast.makeText(this, "TTS playback unavailable", Toast.LENGTH_SHORT).show();
        }
    }

    private void playMp3Bytes(byte[] mp3) {
        try {
            stopMediaPlayer();
            File temp = new File(getCacheDir(), "roxy_assist_reply.mp3");
            try (FileOutputStream fos = new FileOutputStream(temp)) {
                fos.write(mp3);
            }
            mediaPlayer = new MediaPlayer();
            mediaPlayer.setDataSource(temp.getAbsolutePath());
            mediaPlayer.prepare();
            mediaPlayer.start();
        } catch (Exception ignored) {
        }
    }

    private void stopMediaPlayer() {
        if (mediaPlayer != null) {
            try {
                if (mediaPlayer.isPlaying()) {
                    mediaPlayer.stop();
                }
                mediaPlayer.release();
            } catch (Exception ignored) {
            }
            mediaPlayer = null;
        }
    }

    private static byte[] wrapPcmAsWav(byte[] pcmData, int sampleRate) {
        int byteRate = sampleRate * 2;
        int totalDataLen = pcmData.length + 36;
        ByteBuffer header = ByteBuffer.allocate(44).order(ByteOrder.LITTLE_ENDIAN);
        header.put(new byte[]{'R', 'I', 'F', 'F'});
        header.putInt(totalDataLen);
        header.put(new byte[]{'W', 'A', 'V', 'E', 'f', 'm', 't', ' '});
        header.putInt(16);
        header.putShort((short) 1);
        header.putShort((short) 1);
        header.putInt(sampleRate);
        header.putInt(byteRate);
        header.putShort((short) 2);
        header.putShort((short) 16);
        header.put(new byte[]{'d', 'a', 't', 'a'});
        header.putInt(pcmData.length);
        byte[] out = new byte[44 + pcmData.length];
        System.arraycopy(header.array(), 0, out, 0, 44);
        System.arraycopy(pcmData, 0, out, 44, pcmData.length);
        return out;
    }

    @Override
    protected void onDestroy() {
        stopAllCapture();
        stopThinkingAnimation();
        stopMediaPlayer();
        notifyWakeMonitor(ACTION_RESUME_WAKE);
        super.onDestroy();
    }
}
