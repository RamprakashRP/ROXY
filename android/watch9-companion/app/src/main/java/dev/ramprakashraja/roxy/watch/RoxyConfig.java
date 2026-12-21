package dev.ramprakashraja.roxy.watch;

import android.content.Context;
import android.content.SharedPreferences;

import java.util.LinkedHashSet;
import java.util.Set;

/**
 * Shared configuration store for Samsung Galaxy Watch9 ROXY companion.
 */
public final class RoxyConfig {

    public static final String PREFS_NAME = "roxy_watch9_prefs";
    public static final String DEFAULT_GATEWAY_URL = "https://roxy.ramprakashraja.dev";
    public static final String DEVICE_ID = "watch9-bridge";
    public static final String DEVICE_NAME = "Samsung Galaxy Watch9";
    public static final String DEVICE_TYPE = "samsung-watch9";
    public static final String DEVICE_ROOM = "bedroom";

    public static final String ACTION_STATUS_CHANGED = "dev.ramprakashraja.roxy.watch.STATUS_CHANGED";
    public static final String EXTRA_STATUS = "status";

    private static final String KEY_GATEWAY_URL = "gateway_url";
    private static final String KEY_DEVICE_TOKEN = "device_token";
    private static final String KEY_STATUS_TEXT = "status_text";
    private static final String KEY_SPEAK_ALOUD = "speak_aloud";
    private static final String KEY_PROCESSED_IDS = "processed_ids";
    private static final int MAX_PROCESSED_IDS = 50;

    private RoxyConfig() {
    }

    private static SharedPreferences prefs(Context context) {
        return context.getApplicationContext().getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE);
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

    public static boolean isSpeakAloudEnabled(Context context) {
        return prefs(context).getBoolean(KEY_SPEAK_ALOUD, true);
    }

    public static void setSpeakAloudEnabled(Context context, boolean enabled) {
        prefs(context).edit().putBoolean(KEY_SPEAK_ALOUD, enabled).apply();
    }

    public static String getStatusText(Context context) {
        return prefs(context).getString(KEY_STATUS_TEXT, "Waiting for pairing");
    }

    public static void setStatusText(Context context, String status) {
        prefs(context).edit().putString(KEY_STATUS_TEXT, status).apply();
    }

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
