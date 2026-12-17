package dev.ramprakashraja.roxy.tv;

import android.accessibilityservice.AccessibilityService;
import android.content.Context;
import android.content.Intent;
import android.media.AudioManager;
import android.os.Handler;
import android.os.Looper;
import android.os.PowerManager;
import android.os.SystemClock;
import android.view.KeyEvent;
import android.widget.Toast;
import java.util.Locale;

public final class TvCommandExecutor {
    private static final Handler MAIN = new Handler(Looper.getMainLooper());

    private TvCommandExecutor() {}

    public static String execute(Context ctx, String rawCommand) {
        if (rawCommand == null) {
            return "Ignored empty command";
        }
        String cmd = rawCommand.trim().toLowerCase(Locale.ROOT);
        AudioManager audio = (AudioManager) ctx.getSystemService(Context.AUDIO_SERVICE);

        switch (cmd) {
            case "volume_up":
                if (audio != null) {
                    audio.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_RAISE, AudioManager.FLAG_SHOW_UI);
                }
                return "Volume raised";

            case "volume_down":
                if (audio != null) {
                    audio.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_LOWER, AudioManager.FLAG_SHOW_UI);
                }
                return "Volume lowered";

            case "mute":
                if (audio != null) {
                    audio.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_MUTE, AudioManager.FLAG_SHOW_UI);
                }
                return "Muted audio";

            case "unmute":
                if (audio != null) {
                    audio.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_UNMUTE, AudioManager.FLAG_SHOW_UI);
                }
                return "Unmuted audio";

            case "play":
                dispatchMediaKey(audio, KeyEvent.KEYCODE_MEDIA_PLAY);
                return "Dispatched Play";

            case "pause":
                dispatchMediaKey(audio, KeyEvent.KEYCODE_MEDIA_PAUSE);
                return "Dispatched Pause";

            case "play_pause":
                dispatchMediaKey(audio, KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE);
                return "Toggled Play/Pause";

            case "home":
                goHome(ctx);
                return "Returned Home";

            case "back": {
                RoxyAccessibilityService svc = RoxyAccessibilityService.getInstance();
                if (svc != null) {
                    svc.performGlobalAction(AccessibilityService.GLOBAL_ACTION_BACK);
                    return "Pressed Back";
                }
                showToast(ctx, "ROXY: Enable Accessibility Service for Back navigation");
                return "Accessibility required for Back";
            }

            case "on":
                wakeStreamer(ctx);
                return "Woke Google TV Streamer";

            case "off":
                dispatchMediaKey(audio, KeyEvent.KEYCODE_MEDIA_PAUSE);
                RoxyAccessibilityService svc = RoxyAccessibilityService.getInstance();
                if (svc != null) {
                    svc.performGlobalAction(AccessibilityService.GLOBAL_ACTION_LOCK_SCREEN);
                    return "Paused media & slept Streamer";
                }
                goHome(ctx);
                return "Paused media & returned Home (enable Accessibility for Sleep)";

            default:
                return "Unknown command: " + cmd;
        }
    }

    public static void showToast(Context ctx, String text) {
        MAIN.post(() -> Toast.makeText(ctx.getApplicationContext(), text, Toast.LENGTH_LONG).show());
    }

    private static void dispatchMediaKey(AudioManager audio, int keyCode) {
        if (audio == null) {
            return;
        }
        long now = SystemClock.uptimeMillis();
        audio.dispatchMediaKeyEvent(new KeyEvent(now, now, KeyEvent.ACTION_DOWN, keyCode, 0));
        audio.dispatchMediaKeyEvent(new KeyEvent(now, now, KeyEvent.ACTION_UP, keyCode, 0));
    }

    private static void goHome(Context ctx) {
        RoxyAccessibilityService svc = RoxyAccessibilityService.getInstance();
        if (svc != null && svc.performGlobalAction(AccessibilityService.GLOBAL_ACTION_HOME)) {
            return;
        }
        Intent home = new Intent(Intent.ACTION_MAIN);
        home.addCategory(Intent.CATEGORY_HOME);
        home.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        ctx.startActivity(home);
    }

    @SuppressWarnings("deprecation")
    private static void wakeStreamer(Context ctx) {
        PowerManager pm = (PowerManager) ctx.getSystemService(Context.POWER_SERVICE);
        if (pm != null) {
            PowerManager.WakeLock wl = pm.newWakeLock(
                    PowerManager.SCREEN_BRIGHT_WAKE_LOCK | PowerManager.ACQUIRE_CAUSES_WAKEUP,
                    "RoxyTV:WakeLock"
            );
            wl.acquire(3000L);
        }
        Intent wake = new Intent(ctx, WakeScreenActivity.class);
        wake.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        ctx.startActivity(wake);
    }
}
