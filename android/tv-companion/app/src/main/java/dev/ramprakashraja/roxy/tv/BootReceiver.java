package dev.ramprakashraja.roxy.tv;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

public class BootReceiver extends BroadcastReceiver {
    @Override
    public void onReceive(Context context, Intent intent) {
        if (!Intent.ACTION_BOOT_COMPLETED.equals(intent.getAction())) {
            return;
        }
        if (!RoxyConfig.getDeviceToken(context).isEmpty()) {
            Intent svc = new Intent(context, RoxyTvService.class);
            context.startForegroundService(svc);
        }
    }
}
