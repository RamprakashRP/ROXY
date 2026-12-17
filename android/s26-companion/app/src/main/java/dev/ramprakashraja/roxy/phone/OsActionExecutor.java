package dev.ramprakashraja.roxy.phone;

import android.content.Context;
import android.content.Intent;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageManager;
import android.provider.AlarmClock;
import android.provider.Settings;
import android.util.Log;

import org.json.JSONObject;

import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;

/**
 * Executes native Android OS actions on Phone or Tablet: calls, Clock alarms, and app launches.
 */
public final class OsActionExecutor {

    private static final String TAG = "OsActionExecutor";

    private static final Map<String, String> APP_ALIASES = new HashMap<>();

    static {
        APP_ALIASES.put("youtube", "com.google.android.youtube");
        APP_ALIASES.put("yt", "com.google.android.youtube");
        APP_ALIASES.put("spotify", "com.spotify.music");
        APP_ALIASES.put("whatsapp", "com.whatsapp");
        APP_ALIASES.put("instagram", "com.instagram.android");
        APP_ALIASES.put("netflix", "com.netflix.mediaclient");
        APP_ALIASES.put("chrome", "com.android.chrome");
        APP_ALIASES.put("gmail", "com.google.android.gm");
        APP_ALIASES.put("maps", "com.google.android.apps.maps");
        APP_ALIASES.put("macrodroid", "com.arlosoft.macrodroid");
        APP_ALIASES.put("clock", "com.sec.android.app.clockpackage");
        APP_ALIASES.put("calendar", "com.samsung.android.calendar");
        APP_ALIASES.put("camera", "com.sec.android.app.camera");
    }

    private OsActionExecutor() {
    }

    public static String executeAction(Context context, String actionType, JSONObject payload) {
        if (payload == null) {
            payload = new JSONObject();
        }
        if ("phone_call".equals(actionType)) {
            return PhoneCallExecutor.executePhoneCall(context, payload);
        }
        if ("os_alarm".equals(actionType)) {
            return setNativeAlarm(context, payload);
        }
        if ("os_open_app".equals(actionType)) {
            return openApp(context, payload);
        }
        return "Ignored unsupported action: " + actionType;
    }

    private static String setNativeAlarm(Context context, JSONObject payload) {
        int hour = payload.optInt("hour", -1);
        int minute = payload.optInt("minute", 0);
        String label = payload.optString("label", "ROXY Alarm").trim();
        boolean skipUi = payload.optBoolean("skip_ui", true);

        if (hour < 0 || hour > 23 || minute < 0 || minute > 59) {
            return "Invalid alarm time in payload";
        }
        try {
            Intent alarmIntent = new Intent(AlarmClock.ACTION_SET_ALARM)
                    .putExtra(AlarmClock.EXTRA_HOUR, hour)
                    .putExtra(AlarmClock.EXTRA_MINUTES, minute)
                    .putExtra(AlarmClock.EXTRA_MESSAGE, label.isEmpty() ? "ROXY Alarm" : label)
                    .putExtra(AlarmClock.EXTRA_SKIP_UI, skipUi)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            context.startActivity(alarmIntent);
            return String.format(Locale.US, "Set Clock alarm for %02d:%02d (%s)", hour, minute, label);
        } catch (Exception e) {
            Log.e(TAG, "ACTION_SET_ALARM failed: " + e.getMessage());
            PhoneCallExecutor.postProactiveNotification(
                    context,
                    "ROXY Alarm",
                    String.format(Locale.US, "Tap to open Clock for %02d:%02d (%s)", hour, minute, label)
            );
            return "Posted alarm fallback notification";
        }
    }

    private static String openApp(Context context, JSONObject payload) {
        String query = payload.optString("app", "").trim();
        if (query.isEmpty()) {
            return "No app name specified";
        }
        String lower = query.toLowerCase(Locale.ROOT);
        if ("settings".equals(lower) || "device settings".equals(lower)) {
            Intent settingsIntent = new Intent(Settings.ACTION_SETTINGS);
            settingsIntent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            context.startActivity(settingsIntent);
            return "Opened Settings";
        }

        PackageManager pm = context.getPackageManager();
        String targetPkg = APP_ALIASES.get(lower);

        if (targetPkg != null && pm.getLaunchIntentForPackage(targetPkg) == null) {
            targetPkg = null;
        }

        if (targetPkg == null) {
            List<ApplicationInfo> apps = pm.getInstalledApplications(0);
            for (ApplicationInfo app : apps) {
                CharSequence lbl = pm.getApplicationLabel(app);
                if (lbl == null) {
                    continue;
                }
                String appLabel = lbl.toString().toLowerCase(Locale.ROOT);
                if (appLabel.equals(lower) || appLabel.contains(lower)) {
                    if (pm.getLaunchIntentForPackage(app.packageName) != null) {
                        targetPkg = app.packageName;
                        break;
                    }
                }
            }
        }

        if (targetPkg != null) {
            Intent launch = pm.getLaunchIntentForPackage(targetPkg);
            if (launch != null) {
                launch.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                try {
                    context.startActivity(launch);
                    return "Opened " + query;
                } catch (Exception e) {
                    Log.e(TAG, "Launch failed for " + targetPkg + ": " + e.getMessage());
                }
            }
        }

        PhoneCallExecutor.postProactiveNotification(
                context,
                "ROXY App Launch",
                "Could not open '" + query + "' automatically from background."
        );
        return "App not found: " + query;
    }
}
