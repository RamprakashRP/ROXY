package dev.ramprakashraja.roxy.phone;

import android.app.NotificationManager;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageManager;
import android.hardware.camera2.CameraCharacteristics;
import android.hardware.camera2.CameraManager;
import android.media.AudioManager;
import android.os.Build;
import android.os.SystemClock;
import android.provider.AlarmClock;
import android.provider.Settings;
import android.util.Log;
import android.view.KeyEvent;

import androidx.core.content.ContextCompat;

import org.json.JSONObject;

import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;

/**
 * Executes native Android OS & hardware actions on Phone or Tablet:
 * calls, Clock alarms, app launches, volume/mute, media playback, flashlight, brightness, and DND.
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
        if ("os_volume".equals(actionType)) {
            return controlVolume(context, payload);
        }
        if ("os_hardware".equals(actionType)) {
            return controlHardware(context, payload);
        }
        if ("os_wake_word".equals(actionType)) {
            return toggleWakeWord(context, payload);
        }
        if ("bt_audio_connect".equals(actionType)) {
            String target = payload.optString("audio_device", "").trim();
            return BluetoothAudioManager.connectAudioDevice(context, target);
        }
        if ("bt_audio_disconnect".equals(actionType)) {
            String target = payload.isNull("audio_device") ? "" : payload.optString("audio_device", "").trim();
            return BluetoothAudioManager.disconnectAudioDevice(context, target);
        }
        if ("bt_audio_refresh".equals(actionType)) {
            Intent refreshIntent = new Intent(context, RoxyPhoneService.class);
            refreshIntent.setAction(RoxyPhoneService.ACTION_REPORT_BT);
            try {
                ContextCompat.startForegroundService(context, refreshIntent);
            } catch (Exception ignored) {
            }
            return "Scanning paired Bluetooth devices";
        }
        return "Ignored unsupported action: " + actionType;
    }

    private static String toggleWakeWord(Context context, JSONObject payload) {
        boolean enabled = payload.optBoolean("enabled", false);
        RoxyConfig.setWakeWordEnabled(context, enabled);
        Intent serviceIntent = new Intent(context, RoxyPhoneService.class);
        serviceIntent.setAction(enabled ? RoxyPhoneService.ACTION_ENABLE_WAKE : RoxyPhoneService.ACTION_DISABLE_WAKE);
        try {
            ContextCompat.startForegroundService(context, serviceIntent);
            return enabled ? "Hey ROXY wake word ON" : "Hey ROXY wake word OFF";
        } catch (Exception e) {
            Log.w(TAG, "Wake word service toggle note: " + e.getMessage());
            return "Updated Hey ROXY setting";
        }
    }

    private static int resolveAudioStream(String streamName) {
        String s = streamName == null ? "media" : streamName.toLowerCase(Locale.ROOT).trim();
        switch (s) {
            case "ring":
            case "ringer":
                return AudioManager.STREAM_RING;
            case "alarm":
                return AudioManager.STREAM_ALARM;
            case "call":
            case "voice":
                return AudioManager.STREAM_VOICE_CALL;
            default:
                return AudioManager.STREAM_MUSIC;
        }
    }

    private static String controlVolume(Context context, JSONObject payload) {
        AudioManager audio = (AudioManager) context.getSystemService(Context.AUDIO_SERVICE);
        if (audio == null) {
            return "AudioManager unavailable";
        }
        String command = payload.optString("command", "").toLowerCase(Locale.ROOT);
        int stream = resolveAudioStream(payload.optString("stream", "media"));
        int flags = AudioManager.FLAG_SHOW_UI;

        try {
            if ("volume_set".equals(command)) {
                int pct = Math.max(0, Math.min(100, payload.optInt("level", 50)));
                int max = audio.getStreamMaxVolume(stream);
                int target = Math.round((pct / 100.0f) * max);
                audio.setStreamVolume(stream, target, flags);
                return "Set volume to " + pct + "%";
            }
            if ("mute".equals(command)) {
                audio.adjustStreamVolume(stream, AudioManager.ADJUST_MUTE, flags);
                return "Muted audio";
            }
            if ("unmute".equals(command)) {
                audio.adjustStreamVolume(stream, AudioManager.ADJUST_UNMUTE, flags);
                return "Unmuted audio";
            }
            int steps = Math.max(1, Math.min(10, payload.optInt("steps", 2)));
            int dir = "volume_up".equals(command) ? AudioManager.ADJUST_RAISE : AudioManager.ADJUST_LOWER;
            for (int i = 0; i < steps; i++) {
                audio.adjustStreamVolume(stream, dir, i == steps - 1 ? flags : 0);
            }
            return "volume_up".equals(command) ? "Raised volume" : "Reduced volume";
        } catch (Exception e) {
            Log.e(TAG, "Volume control failed: " + e.getMessage());
            return "Volume error: " + e.getMessage();
        }
    }

    private static String controlHardware(Context context, JSONObject payload) {
        String cmd = payload.optString("command", "").toLowerCase(Locale.ROOT);
        switch (cmd) {
            case "media_pause":
                return sendMediaKey(context, KeyEvent.KEYCODE_MEDIA_PAUSE, "Paused media");
            case "media_play":
                return sendMediaKey(context, KeyEvent.KEYCODE_MEDIA_PLAY, "Resumed media");
            case "media_next":
                return sendMediaKey(context, KeyEvent.KEYCODE_MEDIA_NEXT, "Next track");
            case "media_previous":
                return sendMediaKey(context, KeyEvent.KEYCODE_MEDIA_PREVIOUS, "Previous track");
            case "flashlight_on":
                return setFlashlight(context, true);
            case "flashlight_off":
                return setFlashlight(context, false);
            case "brightness_up":
                return adjustBrightness(context, +40, -1);
            case "brightness_down":
                return adjustBrightness(context, -40, -1);
            case "brightness_set":
                return adjustBrightness(context, 0, payload.optInt("level", 50));
            case "dnd_on":
                return setDnd(context, true);
            case "dnd_off":
                return setDnd(context, false);
            default:
                return "Unsupported hardware command: " + cmd;
        }
    }

    private static String sendMediaKey(Context context, int keyCode, String label) {
        AudioManager audio = (AudioManager) context.getSystemService(Context.AUDIO_SERVICE);
        if (audio == null) {
            return "AudioManager unavailable";
        }
        long now = SystemClock.uptimeMillis();
        audio.dispatchMediaKeyEvent(new KeyEvent(now, now, KeyEvent.ACTION_DOWN, keyCode, 0));
        audio.dispatchMediaKeyEvent(new KeyEvent(now, now + 10, KeyEvent.ACTION_UP, keyCode, 0));
        return label;
    }

    private static String setFlashlight(Context context, boolean enable) {
        try {
            CameraManager cm = (CameraManager) context.getSystemService(Context.CAMERA_SERVICE);
            if (cm == null) {
                return "CameraManager unavailable";
            }
            for (String id : cm.getCameraIdList()) {
                CameraCharacteristics chars = cm.getCameraCharacteristics(id);
                Boolean hasFlash = chars.get(CameraCharacteristics.FLASH_INFO_AVAILABLE);
                Integer facing = chars.get(CameraCharacteristics.LENS_FACING);
                if (Boolean.TRUE.equals(hasFlash)
                        && (facing == null || facing == CameraCharacteristics.LENS_FACING_BACK)) {
                    cm.setTorchMode(id, enable);
                    return enable ? "Flashlight ON" : "Flashlight OFF";
                }
            }
            return "No flashlight hardware found";
        } catch (Exception e) {
            Log.e(TAG, "Flashlight error: " + e.getMessage());
            return "Flashlight error: " + e.getMessage();
        }
    }

    private static String adjustBrightness(Context context, int delta, int percentOverride) {
        if (!Settings.System.canWrite(context)) {
            return "WRITE_SETTINGS permission not granted";
        }
        try {
            Settings.System.putInt(
                    context.getContentResolver(),
                    Settings.System.SCREEN_BRIGHTNESS_MODE,
                    Settings.System.SCREEN_BRIGHTNESS_MODE_MANUAL
            );
            int target;
            if (percentOverride >= 0) {
                int pct = Math.max(2, Math.min(100, percentOverride));
                target = Math.round((pct / 100.0f) * 255.0f);
            } else {
                int cur = Settings.System.getInt(
                        context.getContentResolver(),
                        Settings.System.SCREEN_BRIGHTNESS,
                        128
                );
                target = Math.max(10, Math.min(255, cur + delta));
            }
            Settings.System.putInt(context.getContentResolver(), Settings.System.SCREEN_BRIGHTNESS, target);
            return "Brightness set (" + Math.round((target / 255.0f) * 100) + "%)";
        } catch (Exception e) {
            return "Brightness error: " + e.getMessage();
        }
    }

    private static String setDnd(Context context, boolean enable) {
        NotificationManager nm = context.getSystemService(NotificationManager.class);
        if (nm == null) {
            return "NotificationManager unavailable";
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M && !nm.isNotificationPolicyAccessGranted()) {
            return "DND policy access not granted";
        }
        nm.setInterruptionFilter(
                enable ? NotificationManager.INTERRUPTION_FILTER_PRIORITY : NotificationManager.INTERRUPTION_FILTER_ALL
        );
        return enable ? "Do Not Disturb ON" : "Do Not Disturb OFF";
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
