package dev.ramprakashraja.roxy.tv;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

public class BootReceiver extends BroadcastReceiver {
    @Override
    public void onReceive(Context context, Intent intent) {
        String action = intent.getAction();
        if (!Intent.ACTION_BOOT_COMPLETED.equals(action)
                && !Intent.ACTION_MY_PACKAGE_REPLACED.equals(action)) {
            return;
        }
        if (!RoxyConfig.getDeviceToken(context).isEmpty()) {
            Intent svc = new Intent(context, RoxyTvService.class);
            context.startForegroundService(svc);
        }
    }
}
