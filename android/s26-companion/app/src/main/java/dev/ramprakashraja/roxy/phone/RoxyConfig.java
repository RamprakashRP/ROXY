package dev.ramprakashraja.roxy.phone;

import android.content.Context;
import android.content.SharedPreferences;
import android.content.res.Configuration;

import java.util.LinkedHashSet;
import java.util.Set;

/**
 * Shared configuration and lightweight state store for the unified ROXY Mobile App (Phone & Tab).
 */
public final class RoxyConfig {

    public static final String PREFS_NAME = "roxy_s26_prefs";
    public static final String DEFAULT_GATEWAY_URL = "https://roxy.ramprakashraja.dev";
    public static final String DEVICE_ID = "s26-ultra-bridge";
    public static final String DEVICE_NAME = "Samsung S26 Ultra Bridge";
    public static final String DEVICE_TYPE = "samsung-s26-ultra";
    public static final String TABLET_DEVICE_ID = "tab-s12-ultra-bridge";
    public static final String TABLET_DEVICE_NAME = "Galaxy Tab S12 Ultra Bridge";
    public static final String TABLET_DEVICE_TYPE = "samsung-tab-s12";
    public static final String DEVICE_ROOM = "bedroom";

    public static final String ACTION_STATUS_CHANGED = "dev.ramprakashraja.roxy.phone.STATUS_CHANGED";
    public static final String EXTRA_STATUS = "status";

    private static final String KEY_GATEWAY_URL = "gateway_url";
    private static final String KEY_DEVICE_TOKEN = "device_token";
    private static final String KEY_DEVICE_ID = "device_id";
    private static final String KEY_DEVICE_NAME = "device_name";
    private static final String KEY_DEVICE_TYPE = "device_type";
    private static final String KEY_STATUS_TEXT = "status_text";
    private static final String KEY_WAKE_WORD_ENABLED = "wake_word_enabled";
    private static final String KEY_PROCESSED_IDS = "processed_ids";
    private static final int MAX_PROCESSED_IDS = 50;

    private RoxyConfig() {
    }

    private static SharedPreferences prefs(Context context) {
        return context.getApplicationContext().getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE);
    }

    public static boolean isTabletHardware(Context context) {
        Configuration cfg = context.getResources().getConfiguration();
        return cfg.smallestScreenWidthDp >= 600;
    }

    public static String getDeviceId(Context context) {
        String saved = prefs(context).getString(KEY_DEVICE_ID, "");
        if (saved != null && !saved.trim().isEmpty()) {
            return saved.trim();
        }
        return isTabletHardware(context) && !hasCredentials(context) ? TABLET_DEVICE_ID : DEVICE_ID;
    }

    public static String getDeviceType(Context context) {
        String saved = prefs(context).getString(KEY_DEVICE_TYPE, "");
        if (saved != null && !saved.trim().isEmpty()) {
            return saved.trim();
        }
        return isTabletHardware(context) && !hasCredentials(context) ? TABLET_DEVICE_TYPE : DEVICE_TYPE;
    }

    public static String getDeviceName(Context context) {
        String saved = prefs(context).getString(KEY_DEVICE_NAME, "");
        if (saved != null && !saved.trim().isEmpty()) {
            return saved.trim();
        }
        return isTabletHardware(context) && !hasCredentials(context) ? TABLET_DEVICE_NAME : DEVICE_NAME;
    }

    public static void setDeviceProfile(Context context, String deviceId, String deviceType, String deviceName) {
        prefs(context).edit()
                .putString(KEY_DEVICE_ID, deviceId)
                .putString(KEY_DEVICE_TYPE, deviceType)
                .putString(KEY_DEVICE_NAME, deviceName)
                .apply();
    }

    public static boolean isWakeWordEnabled(Context context) {
        return prefs(context).getBoolean(KEY_WAKE_WORD_ENABLED, false);
    }

    public static void setWakeWordEnabled(Context context, boolean enabled) {
        prefs(context).edit().putBoolean(KEY_WAKE_WORD_ENABLED, enabled).apply();
    }

    public static String getGatewayUrl(Context context) {
        String raw = prefs(context).getString(KEY_GATEWAY_URL, DEFAULT_GATEWAY_URL);
        if (raw == null || raw.trim().isEmpty()) {
            return DEFAULT_GATEWAY_URL;
        }
        String trimmed = raw.trim();
        while (trimmed.endsWith("/")) {
            trimmed = trimmed.substring(0, trimmed.length() - 1);
        }
        return trimmed;
    }

    public static void setGatewayUrl(Context context, String url) {
        String cleaned = (url == null || url.trim().isEmpty()) ? DEFAULT_GATEWAY_URL : url.trim();
        while (cleaned.endsWith("/")) {
            cleaned = cleaned.substring(0, cleaned.length() - 1);
        }
        prefs(context).edit().putString(KEY_GATEWAY_URL, cleaned).apply();
    }

    public static String getDeviceToken(Context context) {
        String token = prefs(context).getString(KEY_DEVICE_TOKEN, "");
        return token == null ? "" : token.trim();
    }

    public static void setDeviceToken(Context context, String token) {
        String cleaned = token == null ? "" : token.trim();
        prefs(context).edit().putString(KEY_DEVICE_TOKEN, cleaned).apply();
    }

    public static boolean hasCredentials(Context context) {
        return !getDeviceToken(context).isEmpty();
    }

    public static String getStatusText(Context context) {
        return prefs(context).getString(KEY_STATUS_TEXT, "Waiting for pairing");
    }

    public static void setStatusText(Context context, String status) {
        prefs(context).edit().putString(KEY_STATUS_TEXT, status).apply();
    }

    /**
     * Marks an action ID as handled and returns true if it has NOT been seen before.
     * Prevents double execution when WebSocket push, catch-up poll, and assist response overlap.
     */
    public static synchronized boolean markActionIfNew(Context context, String actionId) {
        if (actionId == null || actionId.trim().isEmpty()) {
            return true;
        }
        String existing = prefs(context).getString(KEY_PROCESSED_IDS, "");
        Set<String> ordered = new LinkedHashSet<>();
        if (existing != null && !existing.isEmpty()) {
            for (String item : existing.split(",")) {
                if (!item.isEmpty()) {
                    ordered.add(item);
                }
            }
        }
        if (ordered.contains(actionId)) {
            return false;
        }
        ordered.add(actionId);
        while (ordered.size() > MAX_PROCESSED_IDS) {
            String first = ordered.iterator().next();
            ordered.remove(first);
        }
        StringBuilder sb = new StringBuilder();
        for (String item : ordered) {
            if (sb.length() > 0) {
                sb.append(',');
            }
            sb.append(item);
        }
        prefs(context).edit().putString(KEY_PROCESSED_IDS, sb.toString()).apply();
        return true;
    }

    public static String toWebSocketUrl(String gatewayHttpUrl) {
        if (gatewayHttpUrl.startsWith("https://")) {
            return "wss://" + gatewayHttpUrl.substring("https://".length()) + "/v1/ws";
        }
        if (gatewayHttpUrl.startsWith("http://")) {
            return "ws://" + gatewayHttpUrl.substring("http://".length()) + "/v1/ws";
        }
        return "wss://" + gatewayHttpUrl + "/v1/ws";
    }
}
