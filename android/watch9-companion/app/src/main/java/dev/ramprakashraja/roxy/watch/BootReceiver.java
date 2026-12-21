package dev.ramprakashraja.roxy.watch;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

import androidx.core.content.ContextCompat;

/**
 * Restarts ROXY Watch bridge cleanly after reboot or app upgrade.
 */
public class BootReceiver extends BroadcastReceiver {
    @Override
    public void onReceive(Context context, Intent intent) {
        if (intent == null || intent.getAction() == null) {
            return;
        }
        String action = intent.getAction();
        if (!Intent.ACTION_BOOT_COMPLETED.equals(action)
                && !Intent.ACTION_MY_PACKAGE_REPLACED.equals(action)) {
            return;
        }
        if (RoxyConfig.hasCredentials(context)) {
            ContextCompat.startForegroundService(context, new Intent(context, RoxyWatchService.class));
        }
    }
}
