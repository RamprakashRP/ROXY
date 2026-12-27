package dev.ramprakashraja.roxy.tv;

import android.accessibilityservice.AccessibilityService;
import android.app.SearchManager;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageManager;
import android.media.AudioManager;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.PowerManager;
import android.os.SystemClock;
import android.provider.MediaStore;
import android.provider.Settings;
import android.view.KeyEvent;
import android.view.accessibility.AccessibilityNodeInfo;
import android.widget.Toast;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import org.json.JSONObject;

public final class TvCommandExecutor {
    private static final Handler MAIN = new Handler(Looper.getMainLooper());
    private static volatile boolean localMuted = false;
    private static volatile int savedPreMuteVolume = -1;

    private static final Map<String, String[]> KNOWN_TV_PACKAGES = new LinkedHashMap<>();

    static {
        KNOWN_TV_PACKAGES.put("youtube", new String[]{"com.google.android.youtube.tv", "com.google.android.youtube"});
        KNOWN_TV_PACKAGES.put("yt", new String[]{"com.google.android.youtube.tv", "com.google.android.youtube"});
        KNOWN_TV_PACKAGES.put("youtube music", new String[]{"com.google.android.youtube.tvmusic", "com.google.android.apps.youtube.music"});
        KNOWN_TV_PACKAGES.put("youtube_music", new String[]{"com.google.android.youtube.tvmusic", "com.google.android.apps.youtube.music"});
        KNOWN_TV_PACKAGES.put("netflix", new String[]{"com.netflix.ninja", "com.netflix.mediaclient"});
        KNOWN_TV_PACKAGES.put("spotify", new String[]{"com.spotify.tv.android", "com.spotify.music"});
        KNOWN_TV_PACKAGES.put("prime", new String[]{"com.amazon.amazonvideo.livingroom", "com.amazon.avod.thirdpartyclient"});
        KNOWN_TV_PACKAGES.put("prime video", new String[]{"com.amazon.amazonvideo.livingroom", "com.amazon.avod.thirdpartyclient"});
        KNOWN_TV_PACKAGES.put("prime_video", new String[]{"com.amazon.amazonvideo.livingroom", "com.amazon.avod.thirdpartyclient"});
        KNOWN_TV_PACKAGES.put("amazon prime", new String[]{"com.amazon.amazonvideo.livingroom", "com.amazon.avod.thirdpartyclient"});
        KNOWN_TV_PACKAGES.put("disney", new String[]{"com.disney.disneyplus", "com.disney.disneyplus.androidtv"});
        KNOWN_TV_PACKAGES.put("disney+", new String[]{"com.disney.disneyplus", "com.disney.disneyplus.androidtv"});
        KNOWN_TV_PACKAGES.put("disney_plus", new String[]{"com.disney.disneyplus", "com.disney.disneyplus.androidtv"});
        KNOWN_TV_PACKAGES.put("apple tv", new String[]{"com.apple.atve.androidtv.appletv"});
        KNOWN_TV_PACKAGES.put("apple_tv", new String[]{"com.apple.atve.androidtv.appletv"});
        KNOWN_TV_PACKAGES.put("hotstar", new String[]{"in.startv.hotstar", "in.startv.hotstar.dplus"});
        KNOWN_TV_PACKAGES.put("jiohotstar", new String[]{"in.startv.hotstar", "in.startv.hotstar.dplus"});
        KNOWN_TV_PACKAGES.put("crunchyroll", new String[]{"com.crunchyroll.crunchyroid"});
        KNOWN_TV_PACKAGES.put("plex", new String[]{"com.plexapp.android"});
        KNOWN_TV_PACKAGES.put("stremio", new String[]{"com.stremio.one"});
        KNOWN_TV_PACKAGES.put("cloudstream", new String[]{"com.lagradost.cloudstream3", "com.lagradost.cloudstream3.prerelease"});
        KNOWN_TV_PACKAGES.put("kodi", new String[]{"org.xbmc.kodi"});
        KNOWN_TV_PACKAGES.put("vlc", new String[]{"org.videolan.vlc"});
        KNOWN_TV_PACKAGES.put("twitch", new String[]{"tv.twitch.android.app"});
        KNOWN_TV_PACKAGES.put("tubi", new String[]{"com.tubitv"});
        KNOWN_TV_PACKAGES.put("play store", new String[]{"com.android.vending"});
        KNOWN_TV_PACKAGES.put("play_store", new String[]{"com.android.vending"});
    }

    private TvCommandExecutor() {}

    public static String execute(Context ctx, String rawCommand) {
        return execute(ctx, rawCommand, null);
    }

    public static String execute(Context ctx, String rawCommand, JSONObject payload) {
        if (rawCommand == null) {
            return "Ignored empty command";
        }
        String cmd = rawCommand.trim().toLowerCase(Locale.ROOT);
        AudioManager audio = (AudioManager) ctx.getSystemService(Context.AUDIO_SERVICE);

        switch (cmd) {
            case "volume_up":
                if (audio != null) {
                    localMuted = false;
                    audio.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_RAISE, AudioManager.FLAG_SHOW_UI);
                }
                return "Volume raised";

            case "volume_down":
                if (audio != null) {
                    audio.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_LOWER, AudioManager.FLAG_SHOW_UI);
                }
                return "Volume lowered";

            case "mute_toggle":
                return toggleMute(audio);

            case "mute":
                return setMuted(audio, true);

            case "unmute":
                return setMuted(audio, false);

            case "play":
                dispatchMediaKey(audio, KeyEvent.KEYCODE_MEDIA_PLAY);
                return "Dispatched Play";

            case "pause":
                dispatchMediaKey(audio, KeyEvent.KEYCODE_MEDIA_PAUSE);
                return "Dispatched Pause";

            case "play_pause":
                dispatchMediaKey(audio, KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE);
                return "Toggled Play/Pause";

            case "rewind":
                dispatchMediaKey(audio, KeyEvent.KEYCODE_MEDIA_REWIND);
                return "Dispatched Rewind";

            case "fast_forward":
                dispatchMediaKey(audio, KeyEvent.KEYCODE_MEDIA_FAST_FORWARD);
                return "Dispatched Fast Forward";

            case "home":
                goHome(ctx);
                return "Returned Home";

            case "back":
                return runAccessibilityAction(ctx, AccessibilityService.GLOBAL_ACTION_BACK, "Pressed Back", "Accessibility required for Back");

            case "up":
                return runDpadGlobalAction(ctx, 16, "D-Pad Up"); // GLOBAL_ACTION_DPAD_UP

            case "down":
                return runDpadGlobalAction(ctx, 17, "D-Pad Down"); // GLOBAL_ACTION_DPAD_DOWN

            case "left":
                return runDpadGlobalAction(ctx, 18, "D-Pad Left"); // GLOBAL_ACTION_DPAD_LEFT

            case "right":
                return runDpadGlobalAction(ctx, 19, "D-Pad Right"); // GLOBAL_ACTION_DPAD_RIGHT

            case "select":
                return runDpadGlobalAction(ctx, 20, "D-Pad OK"); // GLOBAL_ACTION_DPAD_CENTER

            case "settings":
                openSettings(ctx);
                return "Opened TV Settings";

            case "open_app": {
                String appName = payload != null ? payload.optString("app", "").trim() : "";
                return openTvApp(ctx, appName);
            }

            case "play_media": {
                String appName = payload != null ? payload.optString("app", "").trim() : "";
                String query = payload != null ? payload.optString("query", "").trim() : "";
                return playMediaOnTv(ctx, appName, query);
            }

            case "input_text": {
                String text = payload != null ? payload.optString("text", "") : "";
                boolean submit = payload != null && payload.optBoolean("submit", false);
                return typeTextOnTv(ctx, text, submit);
            }

            case "clear_text":
                return clearFocusedTvInput(ctx);

            case "backspace":
                return backspaceFocusedTvInput(ctx);

            case "space":
                return typeTextOnTv(ctx, " ", false);

            case "enter":
                return pressEnterOnTv(ctx);

            case "search":
                return triggerTvSearch(ctx, payload != null ? payload.optString("text", "").trim() : "");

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

    private static String toggleMute(AudioManager audio) {
        if (audio == null) {
            return "Audio service unavailable";
        }
        int currentVol = audio.getStreamVolume(AudioManager.STREAM_MUSIC);
        boolean shouldUnmute = audio.isStreamMute(AudioManager.STREAM_MUSIC) || localMuted || currentVol == 0;
        return setMuted(audio, !shouldUnmute);
    }

    private static String setMuted(AudioManager audio, boolean mute) {
        if (audio == null) {
            return "Audio service unavailable";
        }
        if (mute) {
            int currentVol = audio.getStreamVolume(AudioManager.STREAM_MUSIC);
            if (currentVol > 0) {
                savedPreMuteVolume = currentVol;
            }
            audio.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_MUTE, AudioManager.FLAG_SHOW_UI);
            if (!audio.isStreamMute(AudioManager.STREAM_MUSIC)) {
                audio.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_TOGGLE_MUTE, AudioManager.FLAG_SHOW_UI);
            }
            localMuted = true;
            return "Muted audio";
        }

        audio.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_UNMUTE, AudioManager.FLAG_SHOW_UI);
        if (audio.isStreamMute(AudioManager.STREAM_MUSIC)) {
            audio.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_TOGGLE_MUTE, AudioManager.FLAG_SHOW_UI);
        }
        if (audio.getStreamVolume(AudioManager.STREAM_MUSIC) == 0) {
            int maxVol = audio.getStreamMaxVolume(AudioManager.STREAM_MUSIC);
            int restore = savedPreMuteVolume > 0 ? savedPreMuteVolume : Math.max(1, maxVol / 3);
            audio.setStreamVolume(AudioManager.STREAM_MUSIC, Math.min(maxVol, restore), AudioManager.FLAG_SHOW_UI);
        }
        localMuted = false;
        return "Unmuted audio";
    }

    private static String runAccessibilityAction(Context ctx, int globalAction, String okMsg, String missingMsg) {
        RoxyAccessibilityService svc = RoxyAccessibilityService.getInstance();
        if (svc != null && svc.performGlobalAction(globalAction)) {
            return okMsg;
        }
        showToast(ctx, "ROXY: " + missingMsg);
        return missingMsg;
    }

    private static String runDpadGlobalAction(Context ctx, int api33Action, String label) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU) {
            return label + " requires Android 13+";
        }
        return runAccessibilityAction(ctx, api33Action, label, "Enable Accessibility for " + label);
    }

    private static void openSettings(Context ctx) {
        Intent intent = new Intent(Settings.ACTION_SETTINGS);
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        ctx.startActivity(intent);
    }

    private static String openTvApp(Context ctx, String rawApp) {
        if (rawApp.isEmpty()) {
            return "Missing app name";
        }
        if ("settings".equalsIgnoreCase(rawApp)) {
            openSettings(ctx);
            return "Opened TV Settings";
        }
        String pkg = resolveAppPackage(ctx, rawApp);
        if (pkg == null) {
            showToast(ctx, "ROXY: App '" + rawApp + "' not found on TV");
            return "App not found: " + rawApp;
        }
        if (launchPackage(ctx, pkg)) {
            return "Opened " + rawApp + " (" + pkg + ")";
        }
        showToast(ctx, "ROXY: Could not launch " + rawApp);
        return "Failed launching " + pkg;
    }

    private static String playMediaOnTv(Context ctx, String rawApp, String query) {
        if (query.isEmpty()) {
            return rawApp.isEmpty() ? "Missing media query" : openTvApp(ctx, rawApp);
        }
        String normalizedApp = rawApp.toLowerCase(Locale.ROOT).trim();
        String pkg = rawApp.isEmpty() ? null : resolveAppPackage(ctx, rawApp);
        String encoded = URLEncoder.encode(query, StandardCharsets.UTF_8);

        // 1. Targeted YouTube search / playback
        if (normalizedApp.contains("youtube") || "yt".equals(normalizedApp)) {
            String ytPkg = pkg != null ? pkg : "com.google.android.youtube.tv";
            if (tryStartActivity(ctx, new Intent(Intent.ACTION_SEARCH).setPackage(ytPkg).putExtra(SearchManager.QUERY, query))
                    || tryStartActivity(ctx, new Intent(Intent.ACTION_VIEW, Uri.parse("https://www.youtube.com/results?search_query=" + encoded)).setPackage(ytPkg))) {
                return "Playing/searching '" + query + "' on YouTube";
            }
        }

        // 2. Targeted Spotify playback
        if (normalizedApp.contains("spotify")) {
            String spPkg = pkg != null ? pkg : "com.spotify.tv.android";
            Intent mediaIntent = new Intent(MediaStore.INTENT_ACTION_MEDIA_PLAY_FROM_SEARCH)
                    .setPackage(spPkg)
                    .putExtra(SearchManager.QUERY, query)
                    .putExtra(MediaStore.EXTRA_MEDIA_FOCUS, "vnd.android.cursor.item/*");
            if (tryStartActivity(ctx, mediaIntent)
                    || tryStartActivity(ctx, new Intent(Intent.ACTION_VIEW, Uri.parse("spotify:search:" + encoded)).setPackage(spPkg))) {
                return "Playing/searching '" + query + "' on Spotify";
            }
        }

        // 3. Targeted Netflix search
        if (normalizedApp.contains("netflix")) {
            String nfPkg = pkg != null ? pkg : "com.netflix.ninja";
            Intent nfSearch = new Intent(Intent.ACTION_VIEW, Uri.parse("https://www.netflix.com/search?q=" + encoded)).setPackage(nfPkg);
            if (tryStartActivity(ctx, new Intent(Intent.ACTION_SEARCH).setPackage(nfPkg).putExtra(SearchManager.QUERY, query))
                    || tryStartActivity(ctx, nfSearch)) {
                return "Searched '" + query + "' on Netflix";
            }
        }

        // 4. Generic app-targeted MEDIA_PLAY_FROM_SEARCH or ACTION_SEARCH
        if (pkg != null) {
            Intent appMedia = new Intent(MediaStore.INTENT_ACTION_MEDIA_PLAY_FROM_SEARCH)
                    .setPackage(pkg)
                    .putExtra(SearchManager.QUERY, query);
            Intent appSearch = new Intent(Intent.ACTION_SEARCH)
                    .setPackage(pkg)
                    .putExtra(SearchManager.QUERY, query);
            if (tryStartActivity(ctx, appMedia) || tryStartActivity(ctx, appSearch)) {
                return "Searching '" + query + "' in " + rawApp;
            }
            if (launchPackage(ctx, pkg)) {
                showToast(ctx, "Opened " + rawApp + " — Search: " + query);
                return "Opened " + rawApp + " (search manually: " + query + ")";
            }
        }

        // 5. Unspecified app: global MEDIA_PLAY_FROM_SEARCH -> YouTube fallback
        Intent globalPlay = new Intent(MediaStore.INTENT_ACTION_MEDIA_PLAY_FROM_SEARCH)
                .putExtra(SearchManager.QUERY, query)
                .putExtra(MediaStore.EXTRA_MEDIA_FOCUS, "vnd.android.cursor.item/*");
        if (tryStartActivity(ctx, globalPlay)) {
            return "Launched media search for '" + query + "'";
        }
        String ytPkg = resolveAppPackage(ctx, "youtube");
        if (ytPkg != null && tryStartActivity(ctx, new Intent(Intent.ACTION_VIEW, Uri.parse("https://www.youtube.com/results?search_query=" + encoded)).setPackage(ytPkg))) {
            return "Opened YouTube search for '" + query + "'";
        }
        showToast(ctx, "ROXY: Could not find a player for '" + query + "'");
        return "No player matched query: " + query;
    }

    private static String resolveAppPackage(Context ctx, String rawApp) {
        String key = rawApp.trim().toLowerCase(Locale.ROOT);
        PackageManager pm = ctx.getPackageManager();

        if (key.contains(".") && !key.contains(" ") && isLaunchable(pm, key)) {
            return key;
        }
        String[] candidates = KNOWN_TV_PACKAGES.get(key);
        if (candidates != null) {
            for (String candidate : candidates) {
                if (isLaunchable(pm, candidate)) {
                    return candidate;
                }
            }
        }
        // Dynamic installed-app label search (covers custom / sideloaded apps automatically)
        String cleanQuery = key.replace(" ", "");
        List<ApplicationInfo> installed = pm.getInstalledApplications(0);
        String partialMatch = null;
        for (ApplicationInfo info : installed) {
            if (!isLaunchable(pm, info.packageName)) {
                continue;
            }
            String label = pm.getApplicationLabel(info).toString().trim().toLowerCase(Locale.ROOT);
            String compactLabel = label.replace(" ", "");
            if (label.equals(key) || compactLabel.equals(cleanQuery)) {
                return info.packageName;
            }
            if (partialMatch == null && (label.contains(key) || compactLabel.contains(cleanQuery))) {
                partialMatch = info.packageName;
            }
        }
        return partialMatch;
    }

    private static boolean isLaunchable(PackageManager pm, String packageName) {
        return pm.getLeanbackLaunchIntentForPackage(packageName) != null
                || pm.getLaunchIntentForPackage(packageName) != null;
    }

    private static boolean launchPackage(Context ctx, String packageName) {
        PackageManager pm = ctx.getPackageManager();
        Intent launch = pm.getLeanbackLaunchIntentForPackage(packageName);
        if (launch == null) {
            launch = pm.getLaunchIntentForPackage(packageName);
        }
        if (launch == null) {
            return false;
        }
        launch.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        return tryStartActivity(ctx, launch);
    }

    private static boolean tryStartActivity(Context ctx, Intent intent) {
        try {
            intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            if (intent.resolveActivity(ctx.getPackageManager()) == null) {
                return false;
            }
            ctx.startActivity(intent);
            return true;
        } catch (Exception ignored) {
            return false;
        }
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

    private static AccessibilityNodeInfo findEditableNode(AccessibilityNodeInfo root) {
        if (root == null) {
            return null;
        }
        if (root.isEditable() && !root.isPassword() && root.isFocused()) {
            return root;
        }
        int childCount = root.getChildCount();
        AccessibilityNodeInfo fallbackEditable = root.isEditable() && !root.isPassword() ? root : null;
        for (int i = 0; i < childCount; i++) {
            AccessibilityNodeInfo child = root.getChild(i);
            if (child == null) {
                continue;
            }
            AccessibilityNodeInfo found = findEditableNode(child);
            if (found != null) {
                if (found.isFocused()) {
                    return found;
                }
                if (fallbackEditable == null) {
                    fallbackEditable = found;
                }
            }
        }
        return fallbackEditable;
    }

    private static AccessibilityNodeInfo resolveInputNode(RoxyAccessibilityService svc) {
        if (svc == null) {
            return null;
        }
        AccessibilityNodeInfo focused = svc.findFocus(AccessibilityNodeInfo.FOCUS_INPUT);
        if (focused != null && !focused.isPassword() && focused.isEditable()) {
            return focused;
        }
        return findEditableNode(svc.getRootInActiveWindow());
    }

    private static String extractNonHintText(AccessibilityNodeInfo node) {
        if (node == null) {
            return "";
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O && node.isShowingHintText()) {
            return "";
        }
        CharSequence existing = node.getText();
        return existing != null ? existing.toString() : "";
    }

    private static String typeTextOnTv(Context ctx, String text, boolean submit) {
        if (text == null || text.isEmpty()) {
            return "Empty text ignored";
        }
        final String[] outcome = new String[]{"Copied to TV clipboard"};
        java.util.concurrent.CountDownLatch latch = new java.util.concurrent.CountDownLatch(1);
        MAIN.post(() -> {
            try {
                ClipboardManager cm = (ClipboardManager) ctx.getSystemService(Context.CLIPBOARD_SERVICE);
                if (cm != null) {
                    cm.setPrimaryClip(ClipData.newPlainText("ROXY Remote Keyboard", text));
                }
                RoxyAccessibilityService svc = RoxyAccessibilityService.getInstance();
                AccessibilityNodeInfo inputNode = resolveInputNode(svc);
                if (inputNode != null) {
                    String nextText = extractNonHintText(inputNode) + text;
                    Bundle args = new Bundle();
                    args.putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, nextText);
                    boolean setOk = inputNode.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, args);
                    if (!setOk) {
                        inputNode.performAction(AccessibilityNodeInfo.ACTION_FOCUS);
                        setOk = inputNode.performAction(AccessibilityNodeInfo.ACTION_PASTE);
                    }
                    if (setOk) {
                        if (submit && Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                            inputNode.performAction(AccessibilityNodeInfo.AccessibilityAction.ACTION_IME_ENTER.getId());
                        }
                        outcome[0] = "Typed on TV" + (submit ? " & submitted" : "");
                    } else {
                        outcome[0] = "Copied to TV clipboard (field rejected input)";
                        Toast.makeText(ctx.getApplicationContext(), "ROXY: Copied to TV clipboard", Toast.LENGTH_SHORT).show();
                    }
                } else {
                    outcome[0] = "Copied to TV clipboard (enable ROXY Accessibility or focus search bar)";
                    Toast.makeText(ctx.getApplicationContext(), "ROXY: Copied to TV clipboard", Toast.LENGTH_SHORT).show();
                }
            } finally {
                latch.countDown();
            }
        });
        try {
            latch.await(1500, java.util.concurrent.TimeUnit.MILLISECONDS);
        } catch (InterruptedException ignored) {
            Thread.currentThread().interrupt();
        }
        return outcome[0];
    }

    private static String clearFocusedTvInput(Context ctx) {
        final String[] outcome = new String[]{"No editable TV field focused"};
        java.util.concurrent.CountDownLatch latch = new java.util.concurrent.CountDownLatch(1);
        MAIN.post(() -> {
            try {
                AccessibilityNodeInfo inputNode = resolveInputNode(RoxyAccessibilityService.getInstance());
                if (inputNode != null) {
                    Bundle args = new Bundle();
                    args.putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, "");
                    if (inputNode.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, args)) {
                        outcome[0] = "Cleared TV input field";
                    }
                }
            } finally {
                latch.countDown();
            }
        });
        try {
            latch.await(1500, java.util.concurrent.TimeUnit.MILLISECONDS);
        } catch (InterruptedException ignored) {
            Thread.currentThread().interrupt();
        }
        return outcome[0];
    }

    private static String backspaceFocusedTvInput(Context ctx) {
        final String[] outcome = new String[]{"No editable TV field focused"};
        java.util.concurrent.CountDownLatch latch = new java.util.concurrent.CountDownLatch(1);
        MAIN.post(() -> {
            try {
                AccessibilityNodeInfo inputNode = resolveInputNode(RoxyAccessibilityService.getInstance());
                if (inputNode != null) {
                    String current = extractNonHintText(inputNode);
                    String trimmed = current.isEmpty() ? "" : current.substring(0, current.length() - 1);
                    Bundle args = new Bundle();
                    args.putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, trimmed);
                    if (inputNode.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, args)) {
                        outcome[0] = "Sent Backspace on TV";
                    }
                }
            } finally {
                latch.countDown();
            }
        });
        try {
            latch.await(1500, java.util.concurrent.TimeUnit.MILLISECONDS);
        } catch (InterruptedException ignored) {
            Thread.currentThread().interrupt();
        }
        return outcome[0];
    }

    private static String pressEnterOnTv(Context ctx) {
        final boolean[] imeHandled = new boolean[]{false};
        java.util.concurrent.CountDownLatch latch = new java.util.concurrent.CountDownLatch(1);
        MAIN.post(() -> {
            try {
                AccessibilityNodeInfo inputNode = resolveInputNode(RoxyAccessibilityService.getInstance());
                if (inputNode != null && Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                    imeHandled[0] = inputNode.performAction(
                            AccessibilityNodeInfo.AccessibilityAction.ACTION_IME_ENTER.getId()
                    );
                }
            } finally {
                latch.countDown();
            }
        });
        try {
            latch.await(1200, java.util.concurrent.TimeUnit.MILLISECONDS);
        } catch (InterruptedException ignored) {
            Thread.currentThread().interrupt();
        }
        if (imeHandled[0]) {
            return "Submitted TV input (Enter)";
        }
        return runDpadGlobalAction(ctx, 20, "Pressed Enter / OK");
    }

    private static String triggerTvSearch(Context ctx, String optionalQuery) {
        if (!optionalQuery.isEmpty()) {
            return typeTextOnTv(ctx, optionalQuery, true);
        }
        return pressEnterOnTv(ctx);
    }
}
