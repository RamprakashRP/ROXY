package dev.ramprakashraja.roxy.phone;

import android.content.Intent;
import android.os.Bundle;
import android.service.voice.VoiceInteractionSession;
import android.service.voice.VoiceInteractionSessionService;
import android.util.Log;

/**
 * Handles side-button / corner-swipe / lock-screen assistant invocations from Android OS.
 */
public class RoxyVoiceSessionService extends VoiceInteractionSessionService {

    private static final String TAG = "RoxyVoiceSessionSvc";

    @Override
    public VoiceInteractionSession onNewSession(Bundle args) {
        return new VoiceInteractionSession(this) {
            @Override
            public void onShow(Bundle args, int showFlags) {
                super.onShow(args, showFlags);
                Intent assistIntent = new Intent(getContext(), RoxyAssistActivity.class);
                assistIntent.addFlags(
                        Intent.FLAG_ACTIVITY_NEW_TASK
                                | Intent.FLAG_ACTIVITY_CLEAR_TOP
                                | Intent.FLAG_ACTIVITY_SINGLE_TOP
                );
                assistIntent.putExtra(RoxyAssistActivity.EXTRA_AUTO_LISTEN, true);
                assistIntent.putExtra(RoxyAssistActivity.EXTRA_SOURCE, "system_assist");
                try {
                    startAssistantActivity(assistIntent);
                } catch (Exception e) {
                    Log.w(TAG, "startAssistantActivity fallback: " + e.getMessage());
                    try {
                        getContext().startActivity(assistIntent);
                    } catch (Exception ignored) {
                    }
                }
                hide();
            }
        };
    }
}
