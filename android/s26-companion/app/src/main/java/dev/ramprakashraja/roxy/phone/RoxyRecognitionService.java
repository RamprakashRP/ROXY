package dev.ramprakashraja.roxy.phone;

import android.content.Intent;
import android.os.Bundle;
import android.speech.RecognitionService;
import android.speech.SpeechRecognizer;

/**
 * Required RecognitionService companion component so Android VoiceInteractionManagerService
 * validates RoxyVoiceInteractionService as an active Digital Assistant implementation.
 */
public class RoxyRecognitionService extends RecognitionService {

    @Override
    protected void onStartListening(Intent recognizerIntent, Callback listener) {
        try {
            listener.error(SpeechRecognizer.ERROR_CLIENT);
        } catch (Exception ignored) {
        }
    }

    @Override
    protected void onCancel(Callback listener) {
    }

    @Override
    protected void onStopListening(Callback listener) {
        try {
            listener.endOfSpeech();
        } catch (Exception ignored) {
        }
    }

    @Override
    public void onCreate() {
        super.onCreate();
    }

    @Override
    public void onDestroy() {
        super.onDestroy();
    }

    public static Bundle emptyExtras() {
        return new Bundle();
    }
}
