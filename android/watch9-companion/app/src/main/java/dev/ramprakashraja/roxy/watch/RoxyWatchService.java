package dev.ramprakashraja.roxy.watch;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.util.Log;

import androidx.annotation.Nullable;
import androidx.core.app.NotificationCompat;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.concurrent.TimeUnit;

import okhttp3.MediaType;
import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.RequestBody;
import okhttp3.Response;
import okhttp3.WebSocket;
import okhttp3.WebSocketListener;

/**
 * Low-power persistent WebSocket bridge for Galaxy Watch9 (zero continuous mic CPU drain).
 */
public class RoxyWatchService extends Service {

    private static final String TAG = "RoxyWatchService";
    private static final String CHANNEL_ID = "roxy_watch_bridge";
    private static final int FOREGROUND_ID = 2901;

    public static final String ACTION_RECONNECT = "dev.ramprakashraja.roxy.watch.RECONNECT";
    public static final String ACTION_REPORT_BT = "dev.ramprakashraja.roxy.watch.REPORT_BT";

    private final Handler handler = new Handler(Looper.getMainLooper());
    private OkHttpClient client;
    private volatile WebSocket activeSocket;
    private int reconnectDelayMs = 3000;
    private boolean destroyed = false;

    private final Runnable heartbeat = new Runnable() {
        @Override
        public void run() {
            WebSocket ws = activeSocket;
            if (ws != null) {
                ws.send("{\"type\":\"ping\"}");
            }
            if (!destroyed) {
                handler.postDelayed(this, 30000);
            }
        }
    };

    private final Runnable reconnect = () -> {
        if (!destroyed) {
            connectWebSocket();
        }
    };

    @Override
    public void onCreate() {
        super.onCreate();
        client = new OkHttpClient.Builder()
                .readTimeout(0, TimeUnit.MILLISECONDS)
                .pingInterval(25, TimeUnit.SECONDS)
                .build();
        createChannel();
        WatchActionExecutor.ensureAlertChannel(this);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            startForeground(FOREGROUND_ID, buildNotif("ROXY Watch Initializing..."), ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC);
        } else {
            startForeground(FOREGROUND_ID, buildNotif("ROXY Watch Initializing..."));
        }
        handler.postDelayed(heartbeat, 30000);
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        String action = intent != null ? intent.getAction() : null;
        if (ACTION_REPORT_BT.equals(action)) {
            reportBluetoothInventory();
            return START_STICKY;
        }
        if (ACTION_RECONNECT.equals(action)) {
            reconnectDelayMs = 3000;
            connectWebSocket();
            return START_STICKY;
        }
        if (activeSocket == null) {
            connectWebSocket();
        }
        return START_STICKY;
    }

    @Override
    public void onDestroy() {
        destroyed = true;
        handler.removeCallbacksAndMessages(null);
        if (activeSocket != null) {
            activeSocket.close(1000, "Service stopped");
            activeSocket = null;
        }
        super.onDestroy();
    }

    @Nullable
    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    private synchronized void connectWebSocket() {
        handler.removeCallbacks(reconnect);
        if (!RoxyConfig.hasCredentials(this)) {
            updateStatus("Not paired");
            return;
        }
        if (activeSocket != null) {
            WebSocket old = activeSocket;
            activeSocket = null;
            old.close(1000, "Reconnecting");
        }
        String gatewayUrl = RoxyConfig.getGatewayUrl(this);
        String wsUrl = RoxyConfig.toWebSocketUrl(gatewayUrl);
        String token = RoxyConfig.getDeviceToken(this);

        updateStatus("Connecting...");
        Request req = new Request.Builder()
                .url(wsUrl)
                .addHeader("Authorization", "Bearer " + token)
                .build();

        WebSocket ws = client.newWebSocket(req, new WebSocketListener() {
            @Override
            public void onOpen(WebSocket webSocket, Response response) {
                if (webSocket != activeSocket) {
                    return;
                }
                reconnectDelayMs = 3000;
                updateStatus("Connected • watch9-bridge");
                catchUpPending();
                reportBluetoothInventory();
            }

            @Override
            public void onMessage(WebSocket webSocket, String text) {
                if (webSocket != activeSocket) {
                    return;
                }
                handleFrame(text);
            }

            @Override
            public void onClosing(WebSocket webSocket, int code, String reason) {
                webSocket.close(1000, null);
                if (webSocket != activeSocket) {
                    return;
                }
                activeSocket = null;
                scheduleReconnect("Disconnected");
            }

            @Override
            public void onFailure(WebSocket webSocket, Throwable t, @Nullable Response response) {
                if (webSocket != activeSocket) {
                    return;
                }
                activeSocket = null;
                if (response != null && response.code() == 401) {
                    updateStatus("Auth error (401)");
                    return;
                }
                scheduleReconnect("Reconnecting...");
            }
        });
        activeSocket = ws;
    }

    private void scheduleReconnect(String status) {
        updateStatus(status);
        handler.removeCallbacks(reconnect);
        if (!destroyed) {
            handler.postDelayed(reconnect, reconnectDelayMs);
            reconnectDelayMs = Math.min(reconnectDelayMs * 2, 30000);
        }
    }

    private void catchUpPending() {
        String gatewayUrl = RoxyConfig.getGatewayUrl(this);
        String token = RoxyConfig.getDeviceToken(this);
        if (token.isEmpty()) {
            return;
        }
        Request req = new Request.Builder()
                .url(gatewayUrl + "/v1/bridges/mobile/poll")
                .addHeader("Authorization", "Bearer " + token)
                .build();
        client.newCall(req).enqueue(new okhttp3.Callback() {
            @Override
            public void onFailure(okhttp3.Call call, java.io.IOException e) {
            }

            @Override
            public void onResponse(okhttp3.Call call, Response response) {
                try (response) {
                    if (!response.isSuccessful() || response.body() == null) {
                        return;
                    }
                    JSONObject root = new JSONObject(response.body().string());
                    JSONArray notifs = root.optJSONArray("pending_notifications");
                    if (notifs != null) {
                        for (int i = 0; i < notifs.length(); i++) {
                            JSONObject n = notifs.optJSONObject(i);
                            if (n != null && RoxyConfig.markActionIfNew(RoxyWatchService.this, "notif:" + n.optString("notification_id"))) {
                                WatchActionExecutor.postAlert(RoxyWatchService.this, n.optString("title", "ROXY"), n.optString("message", ""));
                            }
                        }
                    }
                    JSONArray actions = root.optJSONArray("queued_phone_actions");
                    if (actions != null) {
                        for (int i = 0; i < actions.length(); i++) {
                            JSONObject item = actions.optJSONObject(i);
                            if (item == null) {
                                continue;
                            }
                            if (RoxyConfig.markActionIfNew(RoxyWatchService.this, item.optString("action_id"))) {
                                String out = WatchActionExecutor.executeAction(RoxyWatchService.this, item.optString("action_type"), item.optJSONObject("payload"));
                                updateStatus("Live • " + out);
                            }
                        }
                    }
                } catch (Exception e) {
                    Log.w(TAG, "Poll parse failed: " + e.getMessage());
                }
            }
        });
    }

    private void handleFrame(String raw) {
        try {
            JSONObject frame = new JSONObject(raw);
            String type = frame.optString("type", "");
            if ("device_action".equals(type)) {
                JSONObject w = frame.optJSONObject("payload");
                if (w != null && RoxyConfig.markActionIfNew(this, w.optString("action_id"))) {
                    String out = WatchActionExecutor.executeAction(this, w.optString("action_type"), w.optJSONObject("payload"));
                    updateStatus("Live • " + out);
                }
            } else if ("proactive_push".equals(type)) {
                JSONObject p = frame.optJSONObject("payload");
                if (p != null) {
                    WatchActionExecutor.postAlert(this, p.optString("title", "ROXY"), p.optString("message", ""));
                }
            }
        } catch (Exception ignored) {
        }
    }

    private void reportBluetoothInventory() {
        String token = RoxyConfig.getDeviceToken(this);
        if (token.isEmpty()) {
            return;
        }
        try {
            JSONObject body = new JSONObject();
            body.put("bonded", WatchActionExecutor.getBondedBluetoothJson(this));
            Request req = new Request.Builder()
                    .url(RoxyConfig.getGatewayUrl(this) + "/v1/devices/bluetooth/inventory")
                    .addHeader("Authorization", "Bearer " + token)
                    .post(RequestBody.create(body.toString(), MediaType.get("application/json; charset=utf-8")))
                    .build();
            client.newCall(req).enqueue(new okhttp3.Callback() {
                @Override
                public void onFailure(okhttp3.Call call, java.io.IOException e) {
                }

                @Override
                public void onResponse(okhttp3.Call call, Response response) {
                    response.close();
                }
            });
        } catch (Exception ignored) {
        }
    }

    private void updateStatus(String status) {
        RoxyConfig.setStatusText(this, status);
        NotificationManager nm = getSystemService(NotificationManager.class);
        if (nm != null) {
            nm.notify(FOREGROUND_ID, buildNotif(status));
        }
        Intent b = new Intent(RoxyConfig.ACTION_STATUS_CHANGED);
        b.setPackage(getPackageName());
        b.putExtra(RoxyConfig.EXTRA_STATUS, status);
        sendBroadcast(b);
    }

    private Notification buildNotif(String status) {
        Intent open = new Intent(this, MainActivity.class);
        PendingIntent pi = PendingIntent.getActivity(this, 0, open, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        return new NotificationCompat.Builder(this, CHANNEL_ID)
                .setSmallIcon(R.drawable.ic_launcher)
                .setContentTitle("ROXY Watch9")
                .setContentText(status)
                .setOngoing(true)
                .setOnlyAlertOnce(true)
                .setContentIntent(pi)
                .build();
    }

    private void createChannel() {
        NotificationChannel ch = new NotificationChannel(
                CHANNEL_ID,
                "ROXY Watch Bridge",
                NotificationManager.IMPORTANCE_LOW
        );
        NotificationManager nm = getSystemService(NotificationManager.class);
        if (nm != null) {
            nm.createNotificationChannel(ch);
        }
    }
}
