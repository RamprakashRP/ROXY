package dev.ramprakashraja.roxy.phone;

import android.Manifest;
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
import java.util.concurrent.TimeUnit;

import okhttp3.Call;
import okhttp3.Callback;
import okhttp3.MediaType;
import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.RequestBody;
import okhttp3.Response;

/**
 * Translucent bottom-sheet voice overlay launched from System Digital Assistant,
 * Quick Settings Tile, or "Hey ROXY" wake-word detection — works even over locked screens.
 */
public class RoxyAssistActivity extends Activity {

    public static final String EXTRA_AUTO_LISTEN = "auto_listen";
    public static final String EXTRA_SOURCE = "source";
    public static final String ACTION_PAUSE_WAKE = "dev.ramprakashraja.roxy.phone.PAUSE_WAKE";
    public static final String ACTION_RESUME_WAKE = "dev.ramprakashraja.roxy.phone.RESUME_WAKE";

    private static final int SAMPLE_RATE = 16000;
    private static final int SPEECH_RMS_THRESHOLD = 850;
    private static final int SILENCE_RMS_THRESHOLD = 450;
    private static final long SILENCE_STOP_MS = 1250L;
    private static final long MAX_LISTEN_MS = 8500L;
    private static final MediaType JSON_MEDIA = MediaType.get("application/json; charset=utf-8");

    private TextView tvAssistState;
    private TextView tvAssistReply;
    private TextView tvOrbHint;
    private ImageView ivAssistOrb;
    private LinearLayout layoutConfirm;
    private EditText etAssistText;

    private volatile boolean isRecording = false;
    private volatile boolean stopRequested = false;
    private Thread recordThread;
    private MediaPlayer mediaPlayer;

    private final OkHttpClient httpClient = new OkHttpClient.Builder()
            .connectTimeout(15, TimeUnit.SECONDS)
            .readTimeout(30, TimeUnit.SECONDS)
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
        tvOrbHint = findViewById(R.id.tvOrbHint);
        ivAssistOrb = findViewById(R.id.ivAssistOrb);
        layoutConfirm = findViewById(R.id.layoutConfirm);
        etAssistText = findViewById(R.id.etAssistText);

        findViewById(R.id.assistRoot).setOnClickListener(v -> finish());
        findViewById(R.id.btnAssistClose).setOnClickListener(v -> finish());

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
            if (isRecording) {
                stopRequested = true;
            } else {
                startVoiceCapture();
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
            tvAssistReply.setText("Open the ROXY app -> Bridge tab to pair once first.");
            return;
        }
        boolean autoListen = intent == null || intent.getBooleanExtra(EXTRA_AUTO_LISTEN, true);
        if (autoListen) {
            startVoiceCapture();
        }
    }

    private void submitTypedText() {
        String text = etAssistText.getText().toString().trim();
        if (text.isEmpty()) {
            return;
        }
        etAssistText.setText("");
        if (isRecording) {
            stopRequested = true;
        }
        sendTextTurn(text);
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

    @SuppressLint("MissingPermission")
    private void startVoiceCapture() {
        if (isRecording) {
            return;
        }
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO)
                != PackageManager.PERMISSION_GRANTED) {
            tvAssistState.setText("Microphone permission missing.");
            tvAssistReply.setVisibility(View.VISIBLE);
            tvAssistReply.setText("Grant RECORD_AUDIO in ROXY app -> Bridge tab, or type below.");
            return;
        }

        stopMediaPlayer();
        notifyWakeMonitor(ACTION_PAUSE_WAKE);
        isRecording = true;
        stopRequested = false;
        layoutConfirm.setVisibility(View.GONE);
        tvAssistState.setText("Listening, Sir...");
        tvOrbHint.setText("Tap orb anytime to send immediately");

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
                    runOnUiThread(() -> tvAssistState.setText("Mic unavailable — please type below."));
                    return;
                }
                recorder.startRecording();
                short[] frame = new short[640]; // 40ms at 16kHz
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
                    float scale = (float) Math.min(1.35, 1.0 + (rms / 4500.0));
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
                runOnUiThread(() -> tvAssistState.setText("Mic error: " + e.getMessage()));
            } finally {
                isRecording = false;
                runOnUiThread(() -> {
                    ivAssistOrb.setScaleX(1.0f);
                    ivAssistOrb.setScaleY(1.0f);
                });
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
                runOnUiThread(() -> tvAssistState.setText("Tap the red orb to speak or type below."));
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
            body.put("include_audio", true);
            dispatchBridgeTurn(body, "Thinking...");
        } catch (Exception e) {
            tvAssistState.setText("Failed to encode audio turn.");
            notifyWakeMonitor(ACTION_RESUME_WAKE);
        }
    }

    private void sendTextTurn(String text) {
        try {
            JSONObject body = new JSONObject();
            body.put("text", text);
            body.put("include_audio", true);
            dispatchBridgeTurn(body, "Processing \"" + text + "\"...");
        } catch (Exception e) {
            tvAssistState.setText("Failed to build request.");
        }
    }

    private void dispatchBridgeTurn(JSONObject body, String statusBanner) {
        String gatewayUrl = RoxyConfig.getGatewayUrl(this);
        String token = RoxyConfig.getDeviceToken(this);
        runOnUiThread(() -> tvAssistState.setText(statusBanner));

        Request req = new Request.Builder()
                .url(gatewayUrl + "/v1/bridges/mobile")
                .addHeader("Authorization", "Bearer " + token)
                .post(RequestBody.create(body.toString(), JSON_MEDIA))
                .build();

        httpClient.newCall(req).enqueue(new Callback() {
            @Override
            public void onFailure(Call call, IOException e) {
                notifyWakeMonitor(ACTION_RESUME_WAKE);
                runOnUiThread(() -> tvAssistState.setText("Network error: " + e.getMessage()));
            }

            @Override
            public void onResponse(Call call, Response response) throws IOException {
                notifyWakeMonitor(ACTION_RESUME_WAKE);
                String raw = response.body() != null ? response.body().string() : "";
                if (!response.isSuccessful()) {
                    runOnUiThread(() -> tvAssistState.setText("Gateway HTTP " + response.code()));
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
                        if (silenced) {
                            tvAssistState.setText("Didn't catch speech — tap orb to try again.");
                            return;
                        }
                        tvAssistState.setText("ROXY");
                        tvAssistReply.setVisibility(View.VISIBLE);
                        tvAssistReply.setText(reply.isEmpty() ? "Done, Sir." : reply);
                        layoutConfirm.setVisibility(pending != null ? View.VISIBLE : View.GONE);
                        if (!audioB64.isEmpty()) {
                            playBase64Audio(audioB64);
                        }
                    });
                } catch (Exception ex) {
                    runOnUiThread(() -> tvAssistState.setText("Invalid response from ROXY."));
                }
            }
        });
    }

    private void playBase64Audio(String audioB64) {
        try {
            stopMediaPlayer();
            byte[] mp3 = Base64.decode(audioB64, Base64.DEFAULT);
            File temp = new File(getCacheDir(), "roxy_assist_reply.mp3");
            try (FileOutputStream fos = new FileOutputStream(temp)) {
                fos.write(mp3);
            }
            mediaPlayer = new MediaPlayer();
            mediaPlayer.setDataSource(temp.getAbsolutePath());
            mediaPlayer.prepare();
            mediaPlayer.start();
        } catch (Exception e) {
            Toast.makeText(this, "TTS playback unavailable", Toast.LENGTH_SHORT).show();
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
        stopRequested = true;
        stopMediaPlayer();
        notifyWakeMonitor(ACTION_RESUME_WAKE);
        super.onDestroy();
    }
}
