package dev.ramprakashraja.roxy.watch;

import android.Manifest;
import android.annotation.SuppressLint;
import android.app.Activity;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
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
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import androidx.core.app.ActivityCompat;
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
import java.util.List;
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
 * Samsung Galaxy Watch9 standalone voice & wrist-control companion UI.
 */
public class MainActivity extends Activity {

    public static final String EXTRA_QUICK_CMD = "quick_cmd";
    private static final int REQ_PERMISSIONS = 1700;
    private static final int SAMPLE_RATE = 16000;
    private static final MediaType JSON_MEDIA = MediaType.get("application/json; charset=utf-8");

    private LinearLayout layoutWatchActive;
    private LinearLayout layoutWatchSetup;
    private LinearLayout layoutWatchConfirm;
    private RoxyJarvisCoreView watchJarvisCore;
    private TextView tvWatchState;
    private TextView tvWatchReply;
    private TextView tvWatchBridgeStatus;
    private TextView tvSetupStatus;
    private Button btnWatchSpeaker;
    private EditText etWatchGateway;
    private EditText etWatchAdminKey;
    private EditText etWatchToken;

    private SpeechRecognizer speechRecognizer;
    private MediaPlayer mediaPlayer;
    private volatile boolean isListening = false;
    private volatile boolean stopRequested = false;

    private final OkHttpClient httpClient = new OkHttpClient.Builder()
            .connectTimeout(10, TimeUnit.SECONDS)
            .readTimeout(25, TimeUnit.SECONDS)
            .build();

    private final BroadcastReceiver statusReceiver = new BroadcastReceiver() {
        @Override
        public void onReceive(Context context, Intent intent) {
            if (intent != null && RoxyConfig.ACTION_STATUS_CHANGED.equals(intent.getAction())) {
                String st = intent.getStringExtra(RoxyConfig.EXTRA_STATUS);
                if (st != null) {
                    tvWatchBridgeStatus.setText("Bridge: " + st);
                }
            }
        }
    };

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_main);

        layoutWatchActive = findViewById(R.id.layoutWatchActive);
        layoutWatchSetup = findViewById(R.id.layoutWatchSetup);
        layoutWatchConfirm = findViewById(R.id.layoutWatchConfirm);
        watchJarvisCore = findViewById(R.id.watchJarvisCore);
        tvWatchState = findViewById(R.id.tvWatchState);
        tvWatchReply = findViewById(R.id.tvWatchReply);
        tvWatchBridgeStatus = findViewById(R.id.tvWatchBridgeStatus);
        tvSetupStatus = findViewById(R.id.tvSetupStatus);
        btnWatchSpeaker = findViewById(R.id.btnWatchSpeaker);
        etWatchGateway = findViewById(R.id.etWatchGateway);
        etWatchAdminKey = findViewById(R.id.etWatchAdminKey);
        etWatchToken = findViewById(R.id.etWatchToken);

        etWatchGateway.setText(RoxyConfig.getGatewayUrl(this));

        watchJarvisCore.setOnClickListener(v -> {
            if (isListening) {
                stopListeningEarly();
            } else {
                startVoiceCapture();
            }
        });

        findViewById(R.id.btnWatchConfirmYes).setOnClickListener(v -> {
            layoutWatchConfirm.setVisibility(View.GONE);
            sendTurn("yes");
        });
        findViewById(R.id.btnWatchConfirmNo).setOnClickListener(v -> {
            layoutWatchConfirm.setVisibility(View.GONE);
            sendTurn("no");
        });
        findViewById(R.id.btnQuickTvOff).setOnClickListener(v -> sendTurn("turn off tv"));
        findViewById(R.id.btnQuickTvMute).setOnClickListener(v -> sendTurn("mute tv"));
        findViewById(R.id.btnQuickXm5Phone).setOnClickListener(v -> sendTurn("connect Sony WH-1000XM5 to phone"));
        findViewById(R.id.btnQuickBudsWatch).setOnClickListener(v -> sendTurn("connect Galaxy Buds4 Pro to watch"));
        findViewById(R.id.btnQuickBriefing).setOnClickListener(v -> sendTurn("daily briefing"));
        btnWatchSpeaker.setOnClickListener(v -> {
            boolean next = !RoxyConfig.isSpeakAloudEnabled(this);
            RoxyConfig.setSpeakAloudEnabled(this, next);
            refreshUi();
        });
        findViewById(R.id.btnWatchRepair).setOnClickListener(v -> {
            layoutWatchActive.setVisibility(View.GONE);
            layoutWatchSetup.setVisibility(View.VISIBLE);
        });
        findViewById(R.id.btnWatchQuickPair).setOnClickListener(v -> performQuickPair());
        findViewById(R.id.btnWatchSaveToken).setOnClickListener(v -> saveManualToken());

        requestPermissions();
        refreshUi();

        if (RoxyConfig.hasCredentials(this)) {
            ContextCompat.startForegroundService(this, new Intent(this, RoxyWatchService.class));
        }

        handleIntent(getIntent());
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        handleIntent(intent);
    }

    private void handleIntent(Intent intent) {
        if (intent == null || !RoxyConfig.hasCredentials(this)) {
            return;
        }
        String cmd = intent.getStringExtra(EXTRA_QUICK_CMD);
        String action = intent.getAction();
        if ("listen".equals(cmd)
                || Intent.ACTION_ASSIST.equals(action)
                || Intent.ACTION_VOICE_COMMAND.equals(action)) {
            startVoiceCapture();
        } else if (cmd != null && !cmd.trim().isEmpty()) {
            sendTurn(cmd.trim());
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        IntentFilter filter = new IntentFilter(RoxyConfig.ACTION_STATUS_CHANGED);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            registerReceiver(statusReceiver, filter, Context.RECEIVER_NOT_EXPORTED);
        } else {
            registerReceiver(statusReceiver, filter);
        }
        refreshUi();
    }

    @Override
    protected void onPause() {
        super.onPause();
        try {
            unregisterReceiver(statusReceiver);
        } catch (IllegalArgumentException ignored) {
        }
    }

    private void refreshUi() {
        boolean paired = RoxyConfig.hasCredentials(this);
        layoutWatchActive.setVisibility(paired ? View.VISIBLE : View.GONE);
        layoutWatchSetup.setVisibility(paired ? View.GONE : View.VISIBLE);
        tvWatchBridgeStatus.setText("Bridge: " + RoxyConfig.getStatusText(this));
        btnWatchSpeaker.setText(RoxyConfig.isSpeakAloudEnabled(this) ? "Speaker Audio: ON" : "Speaker Audio: OFF (Silent)");
    }

    private void requestPermissions() {
        List<String> needed = new ArrayList<>();
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO)
                != PackageManager.PERMISSION_GRANTED) {
            needed.add(Manifest.permission.RECORD_AUDIO);
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU
                && ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS)
                != PackageManager.PERMISSION_GRANTED) {
            needed.add(Manifest.permission.POST_NOTIFICATIONS);
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S
                && ContextCompat.checkSelfPermission(this, Manifest.permission.BLUETOOTH_CONNECT)
                != PackageManager.PERMISSION_GRANTED) {
            needed.add(Manifest.permission.BLUETOOTH_CONNECT);
        }
        if (!needed.isEmpty()) {
            ActivityCompat.requestPermissions(this, needed.toArray(new String[0]), REQ_PERMISSIONS);
        }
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

    private void startVoiceCapture() {
        if (isListening || !RoxyConfig.hasCredentials(this)) {
            return;
        }
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO)
                != PackageManager.PERMISSION_GRANTED) {
            requestPermissions();
            return;
        }
        stopMedia();
        isListening = true;
        stopRequested = false;
        layoutWatchConfirm.setVisibility(View.GONE);
        tvWatchReply.setVisibility(View.GONE);
        tvWatchState.setText("Listening, Sir...");
        watchJarvisCore.setMode(RoxyJarvisCoreView.MODE_LISTENING);

        if (!SpeechRecognizer.isRecognitionAvailable(this)) {
            startWavFallback();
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
                    watchJarvisCore.setAmplitude(Math.max(0.05f, Math.min(1.0f, (rmsdB + 2f) / 12f)));
                }

                @Override
                public void onBufferReceived(byte[] buffer) {
                }

                @Override
                public void onEndOfSpeech() {
                    isListening = false;
                    tvWatchState.setText("Thinking...");
                    watchJarvisCore.setMode(RoxyJarvisCoreView.MODE_THINKING);
                }

                @Override
                public void onError(int error) {
                    isListening = false;
                    stopAllCapture();
                    if (error == SpeechRecognizer.ERROR_NO_MATCH || error == SpeechRecognizer.ERROR_SPEECH_TIMEOUT) {
                        watchJarvisCore.setMode(RoxyJarvisCoreView.MODE_IDLE);
                        tvWatchState.setText("Tap core to speak");
                    } else {
                        startWavFallback();
                    }
                }

                @Override
                public void onResults(Bundle results) {
                    isListening = false;
                    ArrayList<String> matches = results.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION);
                    String spoken = (matches != null && !matches.isEmpty()) ? matches.get(0).trim() : "";
                    stopAllCapture();
                    if (spoken.isEmpty()) {
                        watchJarvisCore.setMode(RoxyJarvisCoreView.MODE_IDLE);
                        tvWatchState.setText("Tap core to speak");
                        return;
                    }
                    sendTurn(spoken);
                }

                @Override
                public void onPartialResults(Bundle partialResults) {
                    ArrayList<String> part = partialResults.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION);
                    if (part != null && !part.isEmpty() && !part.get(0).trim().isEmpty()) {
                        tvWatchState.setText("\"" + part.get(0).trim() + "\"");
                    }
                }

                @Override
                public void onEvent(int eventType, Bundle params) {
                }
            });
            Intent i = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
            i.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
            i.putExtra(RecognizerIntent.EXTRA_LANGUAGE, Locale.US.toString());
            i.putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true);
            i.putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_COMPLETE_SILENCE_LENGTH_MILLIS, 700L);
            speechRecognizer.startListening(i);
        } catch (Exception e) {
            stopAllCapture();
            startWavFallback();
        }
    }

    @SuppressLint("MissingPermission")
    private void startWavFallback() {
        isListening = true;
        stopRequested = false;
        new Thread(() -> {
            int minBuf = AudioRecord.getMinBufferSize(SAMPLE_RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT);
            AudioRecord rec = null;
            ByteArrayOutputStream pcm = new ByteArrayOutputStream();
            try {
                rec = new AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, SAMPLE_RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, Math.max(minBuf, 3200));
                if (rec.getState() != AudioRecord.STATE_INITIALIZED) {
                    runOnUiThread(() -> {
                        watchJarvisCore.setMode(RoxyJarvisCoreView.MODE_IDLE);
                        tvWatchState.setText("Mic unavailable");
                    });
                    return;
                }
                rec.startRecording();
                short[] frame = new short[640];
                long start = System.currentTimeMillis();
                boolean startedSpeech = false;
                long silenceStart = 0L;
                while (!stopRequested) {
                    int n = rec.read(frame, 0, frame.length);
                    if (n <= 0) {
                        continue;
                    }
                    double sumSq = 0;
                    ByteBuffer bb = ByteBuffer.allocate(n * 2).order(ByteOrder.LITTLE_ENDIAN);
                    for (int k = 0; k < n; k++) {
                        sumSq += (double) frame[k] * frame[k];
                        bb.putShort(frame[k]);
                    }
                    pcm.write(bb.array());
                    double rms = Math.sqrt(sumSq / n);
                    runOnUiThread(() -> watchJarvisCore.setAmplitude((float) Math.min(1.0, rms / 2800.0)));
                    long now = System.currentTimeMillis();
                    if (rms >= 700) {
                        startedSpeech = true;
                        silenceStart = 0L;
                    } else if (startedSpeech && rms < 420) {
                        if (silenceStart == 0L) {
                            silenceStart = now;
                        } else if (now - silenceStart >= 750L) {
                            break;
                        }
                    }
                    if (now - start >= 7000L) {
                        break;
                    }
                }
            } catch (Exception ignored) {
            } finally {
                isListening = false;
                if (rec != null) {
                    try {
                        rec.stop();
                        rec.release();
                    } catch (Exception ignored) {
                    }
                }
            }
            byte[] raw = pcm.toByteArray();
            if (raw.length < 3200) {
                runOnUiThread(() -> {
                    watchJarvisCore.setMode(RoxyJarvisCoreView.MODE_IDLE);
                    tvWatchState.setText("Tap core to speak");
                });
                return;
            }
            byte[] wav = wrapPcmAsWav(raw);
            sendAudioTurn(Base64.encodeToString(wav, Base64.NO_WRAP));
        }).start();
    }

    private void sendTurn(String text) {
        try {
            JSONObject body = new JSONObject();
            body.put("text", text);
            body.put("include_audio", false);
            dispatchTurn(body);
        } catch (Exception e) {
            tvWatchState.setText("Build error");
        }
    }

    private void sendAudioTurn(String audioB64) {
        try {
            JSONObject body = new JSONObject();
            body.put("audio_base64", audioB64);
            body.put("mime_type", "audio/wav");
            body.put("sample_rate", SAMPLE_RATE);
            body.put("include_audio", false);
            dispatchTurn(body);
        } catch (Exception e) {
            tvWatchState.setText("Encode error");
        }
    }

    private void dispatchTurn(JSONObject body) {
        runOnUiThread(() -> {
            tvWatchState.setText("Thinking...");
            watchJarvisCore.setMode(RoxyJarvisCoreView.MODE_THINKING);
            layoutWatchConfirm.setVisibility(View.GONE);
        });
        Request req = new Request.Builder()
                .url(RoxyConfig.getGatewayUrl(this) + "/v1/bridges/mobile")
                .addHeader("Authorization", "Bearer " + RoxyConfig.getDeviceToken(this))
                .post(RequestBody.create(body.toString(), JSON_MEDIA))
                .build();
        httpClient.newCall(req).enqueue(new Callback() {
            @Override
            public void onFailure(Call call, IOException e) {
                runOnUiThread(() -> {
                    watchJarvisCore.setMode(RoxyJarvisCoreView.MODE_IDLE);
                    tvWatchState.setText("Offline / Error");
                });
            }

            @Override
            public void onResponse(Call call, Response response) throws IOException {
                String raw = response.body() != null ? response.body().string() : "";
                if (!response.isSuccessful()) {
                    runOnUiThread(() -> {
                        watchJarvisCore.setMode(RoxyJarvisCoreView.MODE_IDLE);
                        tvWatchState.setText("HTTP " + response.code());
                    });
                    return;
                }
                try {
                    JSONObject json = new JSONObject(raw);
                    String reply = json.optString("reply_text", "Done, Sir.").trim();
                    JSONObject pending = json.optJSONObject("pending_confirmation");
                    JSONArray queued = json.optJSONArray("queued_phone_actions");
                    if (queued != null) {
                        for (int i = 0; i < queued.length(); i++) {
                            JSONObject item = queued.optJSONObject(i);
                            if (item != null && RoxyConfig.markActionIfNew(MainActivity.this, item.optString("action_id"))) {
                                WatchActionExecutor.executeAction(MainActivity.this, item.optString("action_type"), item.optJSONObject("payload"));
                            }
                        }
                    }
                    runOnUiThread(() -> {
                        WatchActionExecutor.pulseHaptic(MainActivity.this);
                        tvWatchState.setText("ROXY");
                        tvWatchReply.setVisibility(View.VISIBLE);
                        tvWatchReply.setText(reply.isEmpty() ? "Done, Sir." : reply);
                        layoutWatchConfirm.setVisibility(pending != null ? View.VISIBLE : View.GONE);
                        if (RoxyConfig.isSpeakAloudEnabled(MainActivity.this)) {
                            speakAsync(reply);
                        } else {
                            watchJarvisCore.setMode(RoxyJarvisCoreView.MODE_IDLE);
                        }
                    });
                } catch (Exception ignored) {
                    runOnUiThread(() -> watchJarvisCore.setMode(RoxyJarvisCoreView.MODE_IDLE));
                }
            }
        });
    }

    private void speakAsync(String text) {
        if (text == null || text.trim().isEmpty()) {
            watchJarvisCore.setMode(RoxyJarvisCoreView.MODE_IDLE);
            return;
        }
        try {
            JSONObject body = new JSONObject();
            body.put("text", text);
            Request req = new Request.Builder()
                    .url(RoxyConfig.getGatewayUrl(this) + "/v1/voice/speak")
                    .addHeader("Authorization", "Bearer " + RoxyConfig.getDeviceToken(this))
                    .post(RequestBody.create(body.toString(), JSON_MEDIA))
                    .build();
            httpClient.newCall(req).enqueue(new Callback() {
                @Override
                public void onFailure(Call call, IOException e) {
                    runOnUiThread(() -> watchJarvisCore.setMode(RoxyJarvisCoreView.MODE_IDLE));
                }

                @Override
                public void onResponse(Call call, Response response) throws IOException {
                    try (response) {
                        if (!response.isSuccessful() || response.body() == null) {
                            runOnUiThread(() -> watchJarvisCore.setMode(RoxyJarvisCoreView.MODE_IDLE));
                            return;
                        }
                        byte[] mp3 = response.body().bytes();
                        if (mp3.length == 0 || isFinishing() || isDestroyed()) {
                            runOnUiThread(() -> watchJarvisCore.setMode(RoxyJarvisCoreView.MODE_IDLE));
                            return;
                        }
                        runOnUiThread(() -> playMp3(mp3));
                    }
                }
            });
        } catch (Exception e) {
            watchJarvisCore.setMode(RoxyJarvisCoreView.MODE_IDLE);
        }
    }

    private void playMp3(byte[] mp3) {
        try {
            stopMedia();
            File f = new File(getCacheDir(), "roxy_watch_reply.mp3");
            try (FileOutputStream fos = new FileOutputStream(f)) {
                fos.write(mp3);
            }
            mediaPlayer = new MediaPlayer();
            mediaPlayer.setDataSource(f.getAbsolutePath());
            mediaPlayer.setOnCompletionListener(mp -> watchJarvisCore.setMode(RoxyJarvisCoreView.MODE_IDLE));
            mediaPlayer.prepare();
            watchJarvisCore.setMode(RoxyJarvisCoreView.MODE_SPEAKING);
            mediaPlayer.start();
        } catch (Exception e) {
            watchJarvisCore.setMode(RoxyJarvisCoreView.MODE_IDLE);
        }
    }

    private void stopMedia() {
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

    private void performQuickPair() {
        String url = etWatchGateway.getText().toString().trim();
        String adminKey = etWatchAdminKey.getText().toString().trim();
        if (adminKey.isEmpty()) {
            tvSetupStatus.setText("Enter Admin Key");
            return;
        }
        RoxyConfig.setGatewayUrl(this, url);
        tvSetupStatus.setText("Pairing...");
        try {
            JSONObject payload = new JSONObject();
            payload.put("device_id", RoxyConfig.DEVICE_ID);
            payload.put("device_name", RoxyConfig.DEVICE_NAME);
            payload.put("device_type", RoxyConfig.DEVICE_TYPE);
            payload.put("room", RoxyConfig.DEVICE_ROOM);
            Request req = new Request.Builder()
                    .url(RoxyConfig.getGatewayUrl(this) + "/v1/devices/register")
                    .addHeader("X-Admin-Key", adminKey)
                    .post(RequestBody.create(payload.toString(), JSON_MEDIA))
                    .build();
            httpClient.newCall(req).enqueue(new Callback() {
                @Override
                public void onFailure(Call call, IOException e) {
                    runOnUiThread(() -> tvSetupStatus.setText("Pair failed: " + e.getMessage()));
                }

                @Override
                public void onResponse(Call call, Response response) throws IOException {
                    String raw = response.body() != null ? response.body().string() : "";
                    if (!response.isSuccessful()) {
                        runOnUiThread(() -> tvSetupStatus.setText("Pair HTTP " + response.code()));
                        return;
                    }
                    try {
                        String token = new JSONObject(raw).optString("bearer_token", "").trim();
                        if (token.isEmpty()) {
                            runOnUiThread(() -> tvSetupStatus.setText("No token returned"));
                            return;
                        }
                        RoxyConfig.setDeviceToken(MainActivity.this, token);
                        runOnUiThread(() -> {
                            etWatchAdminKey.setText("");
                            tvSetupStatus.setText("");
                            refreshUi();
                            Intent svc = new Intent(MainActivity.this, RoxyWatchService.class);
                            svc.setAction(RoxyWatchService.ACTION_RECONNECT);
                            ContextCompat.startForegroundService(MainActivity.this, svc);
                            Toast.makeText(MainActivity.this, "Watch9 Paired!", Toast.LENGTH_SHORT).show();
                        });
                    } catch (Exception ex) {
                        runOnUiThread(() -> tvSetupStatus.setText("Invalid JSON"));
                    }
                }
            });
        } catch (Exception e) {
            tvSetupStatus.setText("Pair build error");
        }
    }

    private void saveManualToken() {
        String url = etWatchGateway.getText().toString().trim();
        String token = etWatchToken.getText().toString().trim();
        if (token.isEmpty()) {
            tvSetupStatus.setText("Paste token first");
            return;
        }
        RoxyConfig.setGatewayUrl(this, url);
        RoxyConfig.setDeviceToken(this, token);
        etWatchToken.setText("");
        refreshUi();
        Intent svc = new Intent(this, RoxyWatchService.class);
        svc.setAction(RoxyWatchService.ACTION_RECONNECT);
        ContextCompat.startForegroundService(this, svc);
    }

    private static byte[] wrapPcmAsWav(byte[] pcmData) {
        int byteRate = SAMPLE_RATE * 2;
        int totalDataLen = pcmData.length + 36;
        ByteBuffer h = ByteBuffer.allocate(44).order(ByteOrder.LITTLE_ENDIAN);
        h.put(new byte[]{'R', 'I', 'F', 'F'});
        h.putInt(totalDataLen);
        h.put(new byte[]{'W', 'A', 'V', 'E', 'f', 'm', 't', ' '});
        h.putInt(16);
        h.putShort((short) 1);
        h.putShort((short) 1);
        h.putInt(SAMPLE_RATE);
        h.putInt(byteRate);
        h.putShort((short) 2);
        h.putShort((short) 16);
        h.put(new byte[]{'d', 'a', 't', 'a'});
        h.putInt(pcmData.length);
        byte[] out = new byte[44 + pcmData.length];
        System.arraycopy(h.array(), 0, out, 0, 44);
        System.arraycopy(pcmData, 0, out, 44, pcmData.length);
        return out;
    }

    @Override
    protected void onDestroy() {
        stopAllCapture();
        stopMedia();
        super.onDestroy();
    }
}
