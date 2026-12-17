package dev.ramprakashraja.roxy.tv;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Intent;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageManager;
import android.content.pm.ServiceInfo;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import androidx.core.app.NotificationCompat;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.List;
import java.util.concurrent.TimeUnit;
import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.Response;
import okhttp3.WebSocket;
import okhttp3.WebSocketListener;
import org.json.JSONArray;
import org.json.JSONObject;

public class RoxyTvService extends Service {
    public static final String ACTION_STATUS_CHANGED = "dev.ramprakashraja.roxy.tv.STATUS_CHANGED";
    private static final String CHANNEL_ID = "roxy_tv_bridge";
    private static final int NOTIF_ID = 1042;

    private final Handler handler = new Handler(Looper.getMainLooper());
    private OkHttpClient httpClient;
    private volatile WebSocket activeSocket;
    private volatile boolean destroyed = false;
    private long reconnectDelayMs = 2000L;

    @Override
    public void onCreate() {
        super.onCreate();
        createChannel();
        httpClient = new OkHttpClient.Builder()
                .pingInterval(25, TimeUnit.SECONDS)
                .readTimeout(0, TimeUnit.MILLISECONDS)
                .build();
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        Notification notification = buildNotification("ROXY listening for Streamer commands");
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            startForeground(NOTIF_ID, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC);
        } else {
            startForeground(NOTIF_ID, notification);
        }
        boolean forceReconnect = intent != null && intent.getBooleanExtra("force_reconnect", false);
        if (activeSocket == null || forceReconnect) {
            connectWebSocket();
        }
        return START_STICKY;
    }

    @Override
    public void onDestroy() {
        destroyed = true;
        handler.removeCallbacksAndMessages(null);
        WebSocket old = activeSocket;
        activeSocket = null;
        if (old != null) {
            old.close(1000, "Service stopped");
        }
        if (httpClient != null) {
            httpClient.dispatcher().executorService().shutdown();
        }
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    private void connectWebSocket() {
        if (destroyed) {
            return;
        }
        String token = RoxyConfig.getDeviceToken(this);
        if (token.isEmpty()) {
            updateStatus("Missing device token — pair Streamer in app");
            return;
        }
        handler.removeCallbacksAndMessages(null);
        WebSocket previous = activeSocket;
        activeSocket = null;
        if (previous != null) {
            previous.close(1000, "Reconnecting");
        }

        updateStatus("Connecting to " + RoxyConfig.getGatewayUrl(this) + "...");
        Request req = new Request.Builder()
                .url(RoxyConfig.buildWsUrl(this))
                .build();

        activeSocket = httpClient.newWebSocket(req, new WebSocketListener() {
            @Override
            public void onOpen(WebSocket webSocket, Response response) {
                if (webSocket != activeSocket) {
                    webSocket.close(1000, "Stale socket");
                    return;
                }
                reconnectDelayMs = 2000L;
                updateStatus("Connected live via WSS");
                reportInstalledApps(webSocket);
                drainOfflineQueueOnce();
            }

            @Override
            public void onMessage(WebSocket webSocket, String text) {
                if (webSocket != activeSocket) {
                    return;
                }
                handleGatewayFrame(text);
            }

            @Override
            public void onClosing(WebSocket webSocket, int code, String reason) {
                webSocket.close(1000, null);
                if (webSocket != activeSocket) {
                    return;
                }
                activeSocket = null;
                if (code == 4401) {
                    updateStatus("Auth rejected (4401) — re-pair Streamer token");
                } else {
                    scheduleReconnect("Closed (" + code + ")");
                }
            }

            @Override
            public void onFailure(WebSocket webSocket, Throwable t, Response response) {
                if (webSocket != activeSocket) {
                    return;
                }
                activeSocket = null;
                String msg = (t != null && t.getMessage() != null) ? t.getMessage() : "Connection lost";
                scheduleReconnect("Offline: " + msg);
            }
        });
    }

    private void reportInstalledApps(WebSocket ws) {
        try {
            PackageManager pm = getPackageManager();
            List<ApplicationInfo> installed = pm.getInstalledApplications(0);
            List<String[]> pairs = new ArrayList<>();
            for (ApplicationInfo info : installed) {
                if (pm.getLeanbackLaunchIntentForPackage(info.packageName) == null
                        && pm.getLaunchIntentForPackage(info.packageName) == null) {
                    continue;
                }
                if (getPackageName().equals(info.packageName)) {
                    continue;
                }
                String label = pm.getApplicationLabel(info).toString().trim();
                if (!label.isEmpty()) {
                    pairs.add(new String[]{label, info.packageName});
                }
            }
            Collections.sort(pairs, Comparator.comparing(a -> a[0].toLowerCase()));
            JSONArray arr = new JSONArray();
            for (int i = 0; i < Math.min(80, pairs.size()); i++) {
                JSONObject item = new JSONObject();
                item.put("label", pairs.get(i)[0]);
                item.put("package", pairs.get(i)[1]);
                arr.put(item);
            }
            JSONObject report = new JSONObject();
            report.put("type", "device_report");
            report.put("installed_apps", arr);
            ws.send(report.toString());
        } catch (Exception ignored) {
            // Non-fatal app list sync
        }
    }

    private void drainOfflineQueueOnce() {
        String token = RoxyConfig.getDeviceToken(this);
        if (token.isEmpty()) {
            return;
        }
        Request req = new Request.Builder()
                .url(RoxyConfig.getGatewayUrl(this) + "/v1/devices/google-android-tv/actions")
                .header("Authorization", "Bearer " + token)
                .build();
        httpClient.newCall(req).enqueue(new okhttp3.Callback() {
            @Override
            public void onFailure(okhttp3.Call call, java.io.IOException e) {
                // Non-fatal catch-up failure
            }

            @Override
            public void onResponse(okhttp3.Call call, Response response) {
                try (response) {
                    if (!response.isSuccessful() || response.body() == null) {
                        return;
                    }
                    JSONArray arr = new JSONArray(response.body().string());
                    for (int i = 0; i < arr.length(); i++) {
                        JSONObject item = arr.optJSONObject(i);
                        if (item != null) {
                            JSONObject inner = item.optJSONObject("payload");
                            if (inner != null) {
                                String cmd = inner.optString("command", "");
                                if (!cmd.isEmpty()) {
                                    String result = TvCommandExecutor.execute(RoxyTvService.this, cmd, inner);
                                    updateStatus("Executed queued '" + cmd + "': " + result);
                                }
                            }
                        }
                    }
                } catch (Exception ignored) {
                    // Ignore malformed queue entries
                }
            }
        });
    }

    private void handleGatewayFrame(String rawJson) {
        try {
            JSONObject obj = new JSONObject(rawJson);
            String type = obj.optString("type", "");
            if ("device_action".equals(type)) {
                JSONObject wrapper = obj.optJSONObject("payload");
                JSONObject payload = wrapper != null ? wrapper.optJSONObject("payload") : null;
                String cmd = payload != null ? payload.optString("command", "") : "";
                if (!cmd.isEmpty()) {
                    String result = TvCommandExecutor.execute(this, cmd, payload);
                    updateStatus("Last command '" + cmd + "' -> " + result);
                }
            } else if ("proactive_push".equals(type)) {
                JSONObject payload = obj.optJSONObject("payload");
                if (payload != null) {
                    String title = payload.optString("title", "ROXY Alert");
                    String msg = payload.optString("message", "");
                    TvCommandExecutor.showToast(this, title + ": " + msg);
                    updateStatus("Alert: " + title);
                }
            }
        } catch (Exception ignored) {
            // Ignore unrecognized frames
        }
    }

    private void scheduleReconnect(String status) {
        if (destroyed) {
            return;
        }
        updateStatus(status + " — retrying in " + (reconnectDelayMs / 1000) + "s");
        long delay = reconnectDelayMs;
        reconnectDelayMs = Math.min(30_000L, reconnectDelayMs * 2L);
        handler.removeCallbacksAndMessages(null);
        handler.postDelayed(this::connectWebSocket, delay);
    }

    private void updateStatus(String status) {
        RoxyConfig.setLastStatus(this, status);
        Intent bcast = new Intent(ACTION_STATUS_CHANGED);
        bcast.setPackage(getPackageName());
        sendBroadcast(bcast);

        NotificationManager nm = getSystemService(NotificationManager.class);
        if (nm != null) {
            nm.notify(NOTIF_ID, buildNotification(status));
        }
    }

    private void createChannel() {
        NotificationChannel ch = new NotificationChannel(
                CHANNEL_ID,
                "ROXY TV Bridge",
                NotificationManager.IMPORTANCE_LOW
        );
        NotificationManager nm = getSystemService(NotificationManager.class);
        if (nm != null) {
            nm.createNotificationChannel(ch);
        }
    }

    private Notification buildNotification(String statusText) {
        PendingIntent pi = PendingIntent.getActivity(
                this,
                0,
                new Intent(this, MainActivity.class),
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
        );
        return new NotificationCompat.Builder(this, CHANNEL_ID)
                .setSmallIcon(R.drawable.ic_launcher)
                .setContentTitle("ROXY Google TV Companion")
                .setContentText(statusText)
                .setContentIntent(pi)
                .setOngoing(true)
                .build();
    }
}
