package dev.ramprakashraja.roxy.watch;

import android.Manifest;
import android.annotation.SuppressLint;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.bluetooth.BluetoothAdapter;
import android.bluetooth.BluetoothDevice;
import android.bluetooth.BluetoothProfile;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageManager;
import android.media.AudioManager;
import android.os.Build;
import android.os.VibrationEffect;
import android.os.Vibrator;
import android.provider.AlarmClock;
import android.provider.Settings;
import android.util.Log;

import androidx.core.app.NotificationCompat;
import androidx.core.content.ContextCompat;

import org.json.JSONArray;
import org.json.JSONObject;

import java.lang.reflect.Method;
import java.util.List;
import java.util.Locale;
import java.util.Set;

/**
 * Executes native Wear OS actions on Galaxy Watch9: Bluetooth headset routing,
 * native Watch Clock alarms, app launches, volume adjustments, and haptic alerts.
 */
public final class WatchActionExecutor {

    private static final String TAG = "WatchActionExecutor";
    public static final String ALERT_CHANNEL_ID = "roxy_watch_alerts";

    private WatchActionExecutor() {
    }

    public static void ensureAlertChannel(Context context) {
        NotificationManager nm = context.getSystemService(NotificationManager.class);
        if (nm != null && nm.getNotificationChannel(ALERT_CHANNEL_ID) == null) {
            NotificationChannel ch = new NotificationChannel(
                    ALERT_CHANNEL_ID,
                    "ROXY Watch Alerts",
                    NotificationManager.IMPORTANCE_HIGH
            );
            ch.enableVibration(true);
            nm.createNotificationChannel(ch);
        }
    }

    public static void pulseHaptic(Context context) {
        try {
            Vibrator vib = context.getSystemService(Vibrator.class);
            if (vib != null && vib.hasVibrator()) {
                vib.vibrate(VibrationEffect.createOneShot(45, VibrationEffect.DEFAULT_AMPLITUDE));
            }
        } catch (Exception ignored) {
        }
    }

    public static void postAlert(Context context, String title, String msg) {
        ensureAlertChannel(context);
        pulseHaptic(context);
        Intent open = new Intent(context, MainActivity.class);
        open.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        PendingIntent pi = PendingIntent.getActivity(
                context,
                (int) (System.currentTimeMillis() & 0xFFFF),
                open,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
        );
        NotificationCompat.Builder b = new NotificationCompat.Builder(context, ALERT_CHANNEL_ID)
                .setSmallIcon(R.drawable.ic_launcher)
                .setContentTitle(title)
                .setContentText(msg)
                .setStyle(new NotificationCompat.BigTextStyle().bigText(msg))
                .setPriority(NotificationCompat.PRIORITY_HIGH)
                .setAutoCancel(true)
                .setContentIntent(pi);
        NotificationManager nm = context.getSystemService(NotificationManager.class);
        if (nm != null) {
            nm.notify((int) (System.currentTimeMillis() & 0x7FFFFFFF), b.build());
        }
    }

    public static String executeAction(Context context, String actionType, JSONObject payload) {
        if (payload == null) {
            payload = new JSONObject();
        }
        switch (actionType) {
            case "os_alarm":
                return setWatchAlarm(context, payload);
            case "os_open_app":
                return openApp(context, payload.optString("app", ""));
            case "os_volume":
                return controlVolume(context, payload);
            case "bt_audio_connect":
                return routeBluetooth(context, payload.optString("audio_device", ""), true);
            case "bt_audio_disconnect":
                String target = payload.isNull("audio_device") ? "" : payload.optString("audio_device", "");
                return routeBluetooth(context, target, false);
            case "bt_audio_refresh":
                Intent i = new Intent(context, RoxyWatchService.class);
                i.setAction(RoxyWatchService.ACTION_REPORT_BT);
                ContextCompat.startForegroundService(context, i);
                return "Scanning watch Bluetooth";
            default:
                return "Ignored action: " + actionType;
        }
    }

    private static String setWatchAlarm(Context context, JSONObject payload) {
        int hour = payload.optInt("hour", -1);
        int minute = payload.optInt("minute", 0);
        String label = payload.optString("label", "ROXY Watch Alarm").trim();
        if (hour < 0 || hour > 23 || minute < 0 || minute > 59) {
            return "Invalid alarm time";
        }
        try {
            Intent alarm = new Intent(AlarmClock.ACTION_SET_ALARM)
                    .putExtra(AlarmClock.EXTRA_HOUR, hour)
                    .putExtra(AlarmClock.EXTRA_MINUTES, minute)
                    .putExtra(AlarmClock.EXTRA_MESSAGE, label.isEmpty() ? "ROXY Alarm" : label)
                    .putExtra(AlarmClock.EXTRA_SKIP_UI, true)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            context.startActivity(alarm);
            pulseHaptic(context);
            return String.format(Locale.US, "Watch alarm set for %02d:%02d", hour, minute);
        } catch (Exception e) {
            return "Alarm failed: " + e.getMessage();
        }
    }

    private static String controlVolume(Context context, JSONObject payload) {
        AudioManager audio = (AudioManager) context.getSystemService(Context.AUDIO_SERVICE);
        if (audio == null) {
            return "AudioManager unavailable";
        }
        String cmd = payload.optString("command", "").toLowerCase(Locale.ROOT);
        int stream = AudioManager.STREAM_MUSIC;
        int flags = AudioManager.FLAG_SHOW_UI;
        if ("volume_set".equals(cmd)) {
            int pct = Math.max(0, Math.min(100, payload.optInt("level", 50)));
            int max = audio.getStreamMaxVolume(stream);
            audio.setStreamVolume(stream, Math.round((pct / 100.0f) * max), flags);
            return "Watch volume " + pct + "%";
        }
        if ("mute".equals(cmd)) {
            audio.adjustStreamVolume(stream, AudioManager.ADJUST_MUTE, flags);
            return "Watch muted";
        }
        if ("unmute".equals(cmd)) {
            audio.adjustStreamVolume(stream, AudioManager.ADJUST_UNMUTE, flags);
            return "Watch unmuted";
        }
        int dir = "volume_up".equals(cmd) ? AudioManager.ADJUST_RAISE : AudioManager.ADJUST_LOWER;
        audio.adjustStreamVolume(stream, dir, flags);
        return "Adjusted watch volume";
    }

    private static String openApp(Context context, String query) {
        String lower = query == null ? "" : query.toLowerCase(Locale.ROOT).trim();
        if (lower.isEmpty()) {
            return "No app specified";
        }
        if ("settings".equals(lower)) {
            Intent s = new Intent(Settings.ACTION_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            context.startActivity(s);
            return "Opened Settings";
        }
        PackageManager pm = context.getPackageManager();
        List<ApplicationInfo> apps = pm.getInstalledApplications(0);
        for (ApplicationInfo app : apps) {
            CharSequence lbl = pm.getApplicationLabel(app);
            if (lbl != null && lbl.toString().toLowerCase(Locale.ROOT).contains(lower)) {
                Intent launch = pm.getLaunchIntentForPackage(app.packageName);
                if (launch != null) {
                    launch.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                    context.startActivity(launch);
                    return "Opened " + query;
                }
            }
        }
        return "App not found on Watch: " + query;
    }

    @SuppressLint("MissingPermission")
    public static JSONArray getBondedBluetoothJson(Context context) {
        JSONArray arr = new JSONArray();
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S
                && ContextCompat.checkSelfPermission(context, Manifest.permission.BLUETOOTH_CONNECT)
                != PackageManager.PERMISSION_GRANTED) {
            return arr;
        }
        BluetoothAdapter adapter = BluetoothAdapter.getDefaultAdapter();
        if (adapter == null || !adapter.isEnabled() || adapter.getBondedDevices() == null) {
            return arr;
        }
        for (BluetoothDevice dev : adapter.getBondedDevices()) {
            String name = dev.getName();
            if (name == null || name.trim().isEmpty()) {
                continue;
            }
            boolean connected = false;
            try {
                Method isConn = dev.getClass().getMethod("isConnected");
                Object res = isConn.invoke(dev);
                connected = res instanceof Boolean && (Boolean) res;
            } catch (Exception ignored) {
            }
            try {
                JSONObject obj = new JSONObject();
                obj.put("name", name.trim());
                obj.put("address", dev.getAddress() == null ? "" : dev.getAddress());
                obj.put("connected", connected);
                arr.put(obj);
            } catch (Exception ignored) {
            }
        }
        return arr;
    }

    @SuppressLint("MissingPermission")
    private static String routeBluetooth(Context context, String query, boolean connect) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S
                && ContextCompat.checkSelfPermission(context, Manifest.permission.BLUETOOTH_CONNECT)
                != PackageManager.PERMISSION_GRANTED) {
            return "BLUETOOTH_CONNECT missing";
        }
        BluetoothAdapter adapter = BluetoothAdapter.getDefaultAdapter();
        if (adapter == null || !adapter.isEnabled()) {
            return "Watch Bluetooth off";
        }
        BluetoothDevice target = null;
        String needle = query == null ? "" : query.toLowerCase(Locale.ROOT).trim();
        Set<BluetoothDevice> bonded = adapter.getBondedDevices();
        if (bonded != null && !needle.isEmpty()) {
            for (BluetoothDevice dev : bonded) {
                if (dev.getName() != null && dev.getName().toLowerCase(Locale.ROOT).contains(needle)) {
                    target = dev;
                    break;
                }
            }
        }
        final BluetoothDevice resolved = target;
        if (connect && resolved == null) {
            return "No paired Watch headset matching '" + query + "'";
        }
        for (int prof : new int[]{BluetoothProfile.A2DP, BluetoothProfile.HEADSET}) {
            adapter.getProfileProxy(context.getApplicationContext(), new BluetoothProfile.ServiceListener() {
                @Override
                public void onServiceConnected(int profile, BluetoothProfile proxy) {
                    try {
                        Method m = proxy.getClass().getMethod(connect ? "connect" : "disconnect", BluetoothDevice.class);
                        m.setAccessible(true);
                        if (resolved != null) {
                            m.invoke(proxy, resolved);
                        } else if (!connect) {
                            for (BluetoothDevice active : proxy.getConnectedDevices()) {
                                m.invoke(proxy, active);
                            }
                        }
                    } catch (Exception e) {
                        Log.w(TAG, "Watch BT profile error: " + e.getMessage());
                    } finally {
                        adapter.closeProfileProxy(profile, proxy);
                    }
                }

                @Override
                public void onServiceDisconnected(int profile) {
                }
            }, prof);
        }
        pulseHaptic(context);
        return (connect ? "Connecting " : "Disconnecting ") + (resolved != null ? resolved.getName() : "Watch Bluetooth");
    }
}
