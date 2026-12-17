package dev.ramprakashraja.roxy.phone;

import android.Manifest;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.speech.RecognitionListener;
import android.speech.RecognizerIntent;
import android.speech.SpeechRecognizer;
import android.util.Log;

import androidx.core.content.ContextCompat;

import java.util.ArrayList;
import java.util.Locale;

/**
 * Always-on low-overhead "Hey ROXY" wake-word listener running on Android main looper
 * (preferring on-device recognition when supported) while Wake Word mode is enabled.
 */
public class RoxyWakeWordMonitor {

    private static final String TAG = "RoxyWakeWordMonitor";

    public interface WakeListener {
        void onWakeTriggered(String transcript);
    }

    private final Context context;
    private final WakeListener listener;
    private final Handler mainHandler = new Handler(Looper.getMainLooper());
    private SpeechRecognizer recognizer;
    private boolean active = false;
    private boolean paused = false;
    private long restartDelayMs = 800L;

    private final Runnable startRunnable = this::startListeningInternal;

    public RoxyWakeWordMonitor(Context context, WakeListener listener) {
        this.context = context.getApplicationContext();
        this.listener = listener;
    }

    public void start() {
        mainHandler.post(() -> {
            if (active) {
                return;
            }
            active = true;
            paused = false;
            restartDelayMs = 800L;
            startListeningInternal();
        });
    }

    public void setPaused(boolean shouldPause) {
        mainHandler.post(() -> {
            paused = shouldPause;
            if (paused) {
                mainHandler.removeCallbacks(startRunnable);
                destroyRecognizer();
            } else if (active) {
                scheduleRestart(400L);
            }
        });
    }

    public void stop() {
        mainHandler.post(() -> {
            active = false;
            paused = false;
            mainHandler.removeCallbacks(startRunnable);
            destroyRecognizer();
        });
    }

    private void destroyRecognizer() {
        if (recognizer != null) {
            try {
                recognizer.cancel();
                recognizer.destroy();
            } catch (Exception ignored) {
            }
            recognizer = null;
        }
    }

    private void scheduleRestart(long delayMs) {
        mainHandler.removeCallbacks(startRunnable);
        if (active && !paused) {
            mainHandler.postDelayed(startRunnable, delayMs);
        }
    }

    private void startListeningInternal() {
        if (!active || paused) {
            return;
        }
        if (ContextCompat.checkSelfPermission(context, Manifest.permission.RECORD_AUDIO)
                != PackageManager.PERMISSION_GRANTED) {
            return;
        }
        if (!SpeechRecognizer.isRecognitionAvailable(context)) {
            return;
        }

        destroyRecognizer();
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S
                    && SpeechRecognizer.isOnDeviceRecognitionAvailable(context)) {
                recognizer = SpeechRecognizer.createOnDeviceSpeechRecognizer(context);
            } else {
                recognizer = SpeechRecognizer.createSpeechRecognizer(context);
            }
        } catch (Exception e) {
            Log.w(TAG, "SpeechRecognizer init error: " + e.getMessage());
            scheduleRestart(3500L);
            return;
        }

        recognizer.setRecognitionListener(new RecognitionListener() {
            @Override
            public void onReadyForSpeech(Bundle params) {
                restartDelayMs = 800L;
            }

            @Override
            public void onBeginningOfSpeech() {
            }

            @Override
            public void onRmsChanged(float rmsdB) {
            }

            @Override
            public void onBufferReceived(byte[] buffer) {
            }

            @Override
            public void onEndOfSpeech() {
            }

            @Override
            public void onError(int error) {
                long backoff = (error == SpeechRecognizer.ERROR_RECOGNIZER_BUSY
                        || error == SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS)
                        ? 3000L
                        : restartDelayMs;
                restartDelayMs = Math.min(restartDelayMs + 400L, 4000L);
                scheduleRestart(backoff);
            }

            @Override
            public void onResults(Bundle results) {
                if (!checkMatches(results)) {
                    scheduleRestart(600L);
                }
            }

            @Override
            public void onPartialResults(Bundle partialResults) {
                checkMatches(partialResults);
            }

            @Override
            public void onEvent(int eventType, Bundle params) {
            }
        });

        Intent intent = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
        intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
        intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE, Locale.US.toString());
        intent.putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true);
        intent.putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 3);
        try {
            recognizer.startListening(intent);
        } catch (Exception e) {
            scheduleRestart(2500L);
        }
    }

    private boolean checkMatches(Bundle bundle) {
        if (bundle == null || !active || paused) {
            return false;
        }
        ArrayList<String> matches = bundle.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION);
        if (matches == null) {
            return false;
        }
        for (String phrase : matches) {
            if (phrase == null) {
                continue;
            }
            String lower = phrase.toLowerCase(Locale.ROOT).trim();
            if (lower.contains("hey roxy")
                    || lower.contains("ok roxy")
                    || lower.contains("okay roxy")
                    || lower.contains("hey roxi")
                    || lower.equals("roxy")) {
                paused = true;
                destroyRecognizer();
                listener.onWakeTriggered(phrase);
                return true;
            }
        }
        return false;
    }
}
