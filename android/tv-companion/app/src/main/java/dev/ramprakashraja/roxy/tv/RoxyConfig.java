package dev.ramprakashraja.roxy.tv;

import android.content.Context;
import android.content.SharedPreferences;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;

public final class RoxyConfig {
    private static final String PREFS = "roxy_tv_prefs";
    private static final String KEY_URL = "gateway_url";
    private static final String KEY_TOKEN = "device_token";
    private static final String KEY_DEVICE_ID = "device_id";
    private static final String KEY_STATUS = "last_status";

    public static final String DEFAULT_URL = "https://roxy.ramprakashraja.dev";
    public static final String DEFAULT_DEVICE_ID = "streamer-4k";

    private RoxyConfig() {}

    private static SharedPreferences prefs(Context ctx) {
        return ctx.getApplicationContext().getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    public static String getGatewayUrl(Context ctx) {
        String raw = prefs(ctx).getString(KEY_URL, DEFAULT_URL);
        if (raw == null || raw.trim().isEmpty()) {
            return DEFAULT_URL;
        }
        return raw.trim().replaceAll("/+$", "");
    }

    public static void setGatewayUrl(Context ctx, String url) {
        String clean = (url == null || url.trim().isEmpty()) ? DEFAULT_URL : url.trim().replaceAll("/+$", "");
        prefs(ctx).edit().putString(KEY_URL, clean).apply();
    }

    public static String getDeviceToken(Context ctx) {
        String token = prefs(ctx).getString(KEY_TOKEN, "");
        return token == null ? "" : token.trim();
    }

    public static void setDeviceToken(Context ctx, String token) {
        prefs(ctx).edit().putString(KEY_TOKEN, token == null ? "" : token.trim()).apply();
    }

    public static String getDeviceId(Context ctx) {
        String id = prefs(ctx).getString(KEY_DEVICE_ID, DEFAULT_DEVICE_ID);
        return (id == null || id.trim().isEmpty()) ? DEFAULT_DEVICE_ID : id.trim();
    }

    public static String getLastStatus(Context ctx) {
        return prefs(ctx).getString(KEY_STATUS, "Waiting for configuration");
    }

    public static void setLastStatus(Context ctx, String status) {
        prefs(ctx).edit().putString(KEY_STATUS, status).apply();
    }

    public static String buildWsUrl(Context ctx) {
        String base = getGatewayUrl(ctx);
        String wsBase;
        if (base.startsWith("https://")) {
            wsBase = "wss://" + base.substring("https://".length());
        } else if (base.startsWith("http://")) {
            wsBase = "ws://" + base.substring("http://".length());
        } else {
            wsBase = "wss://" + base;
        }
        String encodedToken = URLEncoder.encode(getDeviceToken(ctx), StandardCharsets.UTF_8);
        return wsBase + "/v1/ws?token=" + encodedToken;
    }
}
