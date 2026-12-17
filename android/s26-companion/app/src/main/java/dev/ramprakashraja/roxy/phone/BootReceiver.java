package dev.ramprakashraja.roxy.phone;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

import androidx.core.content.ContextCompat;

/**
 * Starts the persistent ROXY S26 phone bridge after device reboot or app update.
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
            Intent serviceIntent = new Intent(context, RoxyPhoneService.class);
            ContextCompat.startForegroundService(context, serviceIntent);
        }
    }
}
