package dev.ramprakashraja.roxy.phone;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Intent;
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

import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.Response;
import okhttp3.WebSocket;
import okhttp3.WebSocketListener;

/**
 * Persistent foreground WebSocket bridge connecting the Samsung S26 Ultra to ROXY Gateway.
 */
public class RoxyPhoneService extends Service {

    private static final String TAG = "RoxyPhoneService";
    private static final String BRIDGE_CHANNEL_ID = "roxy_phone_bridge";
    private static final int FOREGROUND_NOTIF_ID = 2601;

    public static final String ACTION_RECONNECT = "dev.ramprakashraja.roxy.phone.RECONNECT";

    private final Handler mainHandler = new Handler(Looper.getMainLooper());
    private OkHttpClient client;
    private volatile WebSocket activeSocket;
    private int reconnectDelayMs = 2000;
    private boolean destroyed = false;

    private final Runnable heartbeatRunnable = new Runnable() {
        @Override
        public void run() {
            WebSocket ws = activeSocket;
            if (ws != null) {
                ws.send("{\"type\":\"ping\"}");
            }
            if (!destroyed) {
                mainHandler.postDelayed(this, 25000);
            }
        }
    };

    private final Runnable reconnectRunnable = new Runnable() {
        @Override
        public void run() {
            if (!destroyed) {
                connectWebSocket();
            }
        }
    };

    @Override
    public void onCreate() {
        super.onCreate();
        client = new OkHttpClient.Builder()
                .readTimeout(0, TimeUnit.MILLISECONDS)
                .pingInterval(20, TimeUnit.SECONDS)
                .build();
        createNotificationChannel();
        PhoneCallExecutor.ensureAlertChannel(this);
        startForeground(FOREGROUND_NOTIF_ID, buildNotification("Initializing ROXY Phone Bridge..."));
        mainHandler.postDelayed(heartbeatRunnable, 25000);
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent != null && ACTION_RECONNECT.equals(intent.getAction())) {
            reconnectDelayMs = 2000;
        }
        connectWebSocket();
        return START_STICKY;
    }

    @Override
    public void onDestroy() {
        destroyed = true;
        mainHandler.removeCallbacksAndMessages(null);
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
        mainHandler.removeCallbacks(reconnectRunnable);
        if (!RoxyConfig.hasCredentials(this)) {
            updateStatus("Not paired (open app to pair)");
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

        updateStatus("Connecting to " + gatewayUrl + "...");
        Request request = new Request.Builder()
                .url(wsUrl)
                .addHeader("Authorization", "Bearer " + token)
                .build();

        WebSocket ws = client.newWebSocket(request, new WebSocketListener() {
            @Override
            public void onOpen(WebSocket webSocket, Response response) {
                if (webSocket != activeSocket) {
                    return;
                }
                reconnectDelayMs = 2000;
                updateStatus("Connected (WSS Live • " + RoxyConfig.DEVICE_ID + ")");
                catchUpPendingCalls();
            }

            @Override
            public void onMessage(WebSocket webSocket, String text) {
                if (webSocket != activeSocket) {
                    return;
                }
                handleInboundFrame(text);
            }

            @Override
            public void onClosing(WebSocket webSocket, int code, String reason) {
                webSocket.close(1000, null);
                if (webSocket != activeSocket) {
                    return;
                }
                activeSocket = null;
                scheduleReconnect("Disconnected (" + code + ")");
            }

            @Override
            public void onFailure(WebSocket webSocket, Throwable t, @Nullable Response response) {
                if (webSocket != activeSocket) {
                    return;
                }
                activeSocket = null;
                String msg = t.getMessage() == null ? "network error" : t.getMessage();
                if (response != null && response.code() == 401) {
                    updateStatus("Auth failed (401) — please re-pair token");
                    return;
                }
                scheduleReconnect("Reconnecting (" + msg + ")");
            }
        });
        activeSocket = ws;
    }

    private void scheduleReconnect(String reason) {
        updateStatus(reason);
        mainHandler.removeCallbacks(reconnectRunnable);
        if (!destroyed) {
            mainHandler.postDelayed(reconnectRunnable, reconnectDelayMs);
            reconnectDelayMs = Math.min(reconnectDelayMs * 2, 30000);
        }
    }

    private void catchUpPendingCalls() {
        String gatewayUrl = RoxyConfig.getGatewayUrl(this);
        String token = RoxyConfig.getDeviceToken(this);
        if (token.isEmpty()) {
            return;
        }
        Request req = new Request.Builder()
                .url(gatewayUrl + "/v1/bridges/s26-ultra/poll")
                .addHeader("Authorization", "Bearer " + token)
                .build();
        client.newCall(req).enqueue(new okhttp3.Callback() {
            @Override
            public void onFailure(okhttp3.Call call, java.io.IOException e) {
                Log.d(TAG, "Catch-up poll skipped: " + e.getMessage());
            }

            @Override
            public void onResponse(okhttp3.Call call, Response response) {
                try (response) {
                    if (!response.isSuccessful() || response.body() == null) {
                        return;
                    }
                    String body = response.body().string();
                    JSONObject root = new JSONObject(body);
                    JSONArray notifications = root.optJSONArray("pending_notifications");
                    if (notifications != null) {
                        for (int i = 0; i < notifications.length(); i++) {
                            JSONObject notif = notifications.optJSONObject(i);
                            if (notif == null) {
                                continue;
                            }
                            String notifId = "notif:" + notif.optString("notification_id", "");
                            if (RoxyConfig.markActionIfNew(RoxyPhoneService.this, notifId)) {
                                String title = notif.optString("title", "ROXY");
                                String message = notif.optString("message", "");
                                if (!message.isEmpty()) {
                                    PhoneCallExecutor.postProactiveNotification(RoxyPhoneService.this, title, message);
                                }
                            }
                        }
                    }
                    JSONArray actions = root.optJSONArray("queued_phone_actions");
                    if (actions == null) {
                        return;
                    }
                    for (int i = 0; i < actions.length(); i++) {
                        JSONObject actionObj = actions.optJSONObject(i);
                        if (actionObj == null) {
                            continue;
                        }
                        String actionId = actionObj.optString("action_id", "");
                        JSONObject callPayload = actionObj.optJSONObject("payload");
                        if (callPayload == null) {
                            callPayload = actionObj;
                        }
                        if (RoxyConfig.markActionIfNew(RoxyPhoneService.this, actionId)) {
                            String result = PhoneCallExecutor.executePhoneCall(RoxyPhoneService.this, callPayload);
                            updateStatus("Connected • " + result);
                        }
                    }
                } catch (Exception e) {
                    Log.w(TAG, "Catch-up parse failed: " + e.getMessage());
                }
            }
        });
    }

    private void handleInboundFrame(String raw) {
        try {
            JSONObject frame = new JSONObject(raw);
            String type = frame.optString("type", "");
            if ("device_action".equals(type)) {
                JSONObject actionWrapper = frame.optJSONObject("payload");
                if (actionWrapper == null) {
                    return;
                }
                String actionId = actionWrapper.optString("action_id", "");
                String actionType = actionWrapper.optString("action_type", "");
                if (!RoxyConfig.markActionIfNew(this, actionId)) {
                    return;
                }
                if ("phone_call".equals(actionType)) {
                    JSONObject callPayload = actionWrapper.optJSONObject("payload");
                    if (callPayload == null) {
                        callPayload = new JSONObject();
                    }
                    String outcome = PhoneCallExecutor.executePhoneCall(this, callPayload);
                    updateStatus("Connected • " + outcome);
                }
            } else if ("proactive_push".equals(type)) {
                JSONObject push = frame.optJSONObject("payload");
                if (push != null) {
                    String title = push.optString("title", "ROXY");
                    String msg = push.optString("message", "");
                    if (!msg.isEmpty()) {
                        PhoneCallExecutor.postProactiveNotification(this, title, msg);
                    }
                }
            }
        } catch (Exception e) {
            Log.e(TAG, "Inbound WS parse error: " + e.getMessage());
        }
    }

    private void updateStatus(String status) {
        RoxyConfig.setStatusText(this, status);
        NotificationManager manager = getSystemService(NotificationManager.class);
        if (manager != null) {
            manager.notify(FOREGROUND_NOTIF_ID, buildNotification(status));
        }
        Intent broadcast = new Intent(RoxyConfig.ACTION_STATUS_CHANGED);
        broadcast.setPackage(getPackageName());
        broadcast.putExtra(RoxyConfig.EXTRA_STATUS, status);
        sendBroadcast(broadcast);
    }

    private Notification buildNotification(String statusText) {
        Intent openIntent = new Intent(this, MainActivity.class);
        PendingIntent pendingIntent = PendingIntent.getActivity(
                this,
                0,
                openIntent,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
        );

        return new NotificationCompat.Builder(this, BRIDGE_CHANNEL_ID)
                .setSmallIcon(R.drawable.ic_launcher)
                .setContentTitle("ROXY S26 Bridge")
                .setContentText(statusText)
                .setOngoing(true)
                .setOnlyAlertOnce(true)
                .setContentIntent(pendingIntent)
                .build();
    }

    private void createNotificationChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            NotificationChannel channel = new NotificationChannel(
                    BRIDGE_CHANNEL_ID,
                    "ROXY Phone Bridge Service",
                    NotificationManager.IMPORTANCE_LOW
            );
            channel.setDescription("Keeps Samsung S26 Ultra paired with ROXY for hands-free calls.");
            NotificationManager manager = getSystemService(NotificationManager.class);
            if (manager != null) {
                manager.createNotificationChannel(channel);
            }
        }
    }
}
