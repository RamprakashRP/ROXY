package dev.ramprakashraja.roxy.phone;

import android.Manifest;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.pm.PackageManager;
import android.content.pm.ServiceInfo;
import android.os.BatteryManager;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.util.Log;

import androidx.annotation.Nullable;
import androidx.core.app.NotificationCompat;
import androidx.core.content.ContextCompat;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.concurrent.TimeUnit;

import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.Response;
import okhttp3.WebSocket;
import okhttp3.WebSocketListener;

/**
 * Persistent foreground WebSocket bridge connecting Samsung S26 Ultra & Tab S12 Ultra
 * to ROXY Gateway, executing OS actions and hosting optional "Hey ROXY" wake-word detection.
 */
public class RoxyPhoneService extends Service {

    private static final String TAG = "RoxyPhoneService";
    private static final String BRIDGE_CHANNEL_ID = "roxy_phone_bridge";
    private static final int FOREGROUND_NOTIF_ID = 2601;

    public static final String ACTION_RECONNECT = "dev.ramprakashraja.roxy.phone.RECONNECT";
    public static final String ACTION_ENABLE_WAKE = "dev.ramprakashraja.roxy.phone.ENABLE_WAKE";
    public static final String ACTION_DISABLE_WAKE = "dev.ramprakashraja.roxy.phone.DISABLE_WAKE";
    public static final String ACTION_REPORT_BT = "dev.ramprakashraja.roxy.phone.REPORT_BT";

    private final Handler mainHandler = new Handler(Looper.getMainLooper());
    private OkHttpClient client;
    private volatile WebSocket activeSocket;
    private RoxyWakeWordMonitor wakeMonitor;
    private int reconnectDelayMs = 2000;
    private boolean destroyed = false;

    private final BroadcastReceiver screenReceiver = new BroadcastReceiver() {
        @Override
        public void onReceive(Context context, Intent intent) {
            if (intent == null || wakeMonitor == null || !RoxyConfig.isWakeWordEnabled(context)) {
                return;
            }
            String act = intent.getAction();
            if (Intent.ACTION_SCREEN_OFF.equals(act)) {
                if (!isDeviceCharging()) {
                    wakeMonitor.setPaused(true);
                }
            } else if (Intent.ACTION_SCREEN_ON.equals(act) || Intent.ACTION_POWER_CONNECTED.equals(act)) {
                wakeMonitor.setPaused(false);
            }
        }
    };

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
        promoteForeground("Initializing ROXY Bridge...", false);

        wakeMonitor = new RoxyWakeWordMonitor(this, transcript -> {
            Intent assist = new Intent(this, RoxyAssistActivity.class);
            assist.addFlags(
                    Intent.FLAG_ACTIVITY_NEW_TASK
                            | Intent.FLAG_ACTIVITY_CLEAR_TOP
                            | Intent.FLAG_ACTIVITY_SINGLE_TOP
            );
            assist.putExtra(RoxyAssistActivity.EXTRA_AUTO_LISTEN, true);
            assist.putExtra(RoxyAssistActivity.EXTRA_SOURCE, "wake_word");
            try {
                startActivity(assist);
            } catch (Exception e) {
                Log.w(TAG, "Wake-triggered Assist launch blocked: " + e.getMessage());
                if (wakeMonitor != null) {
                    wakeMonitor.setPaused(false);
                }
            }
        });

        mainHandler.postDelayed(heartbeatRunnable, 25000);
        IntentFilter screenFilter = new IntentFilter();
        screenFilter.addAction(Intent.ACTION_SCREEN_OFF);
        screenFilter.addAction(Intent.ACTION_SCREEN_ON);
        screenFilter.addAction(Intent.ACTION_POWER_CONNECTED);
        registerReceiver(screenReceiver, screenFilter);
    }

    private boolean isDeviceCharging() {
        BatteryManager bm = (BatteryManager) getSystemService(BATTERY_SERVICE);
        return bm != null && bm.isCharging();
    }

    private void promoteForeground(String statusText, boolean withMicrophone) {
        Notification notif = buildNotification(statusText);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            boolean micGranted = ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO)
                    == PackageManager.PERMISSION_GRANTED;
            int types = ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC;
            if (withMicrophone && micGranted && Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                types |= ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE;
            }
            try {
                startForeground(FOREGROUND_NOTIF_ID, notif, types);
            } catch (Exception e) {
                Log.w(TAG, "Fallback to DATA_SYNC FGS: " + e.getMessage());
                startForeground(FOREGROUND_NOTIF_ID, notif, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC);
            }
        } else {
            startForeground(FOREGROUND_NOTIF_ID, notif);
        }
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        String action = intent != null ? intent.getAction() : null;
        if (ACTION_RECONNECT.equals(action)) {
            reconnectDelayMs = 2000;
            connectWebSocket();
            return START_STICKY;
        }
        if (ACTION_ENABLE_WAKE.equals(action)) {
            RoxyConfig.setWakeWordEnabled(this, true);
            promoteForeground(RoxyConfig.getStatusText(this), true);
            wakeMonitor.start();
        } else if (ACTION_DISABLE_WAKE.equals(action)) {
            RoxyConfig.setWakeWordEnabled(this, false);
            wakeMonitor.stop();
            promoteForeground(RoxyConfig.getStatusText(this), false);
        } else if (RoxyAssistActivity.ACTION_PAUSE_WAKE.equals(action)) {
            wakeMonitor.setPaused(true);
            return START_STICKY;
        } else if (RoxyAssistActivity.ACTION_RESUME_WAKE.equals(action)) {
            if (RoxyConfig.isWakeWordEnabled(this)) {
                wakeMonitor.setPaused(false);
            }
            return START_STICKY;
        } else if (ACTION_REPORT_BT.equals(action)) {
            reportBluetoothInventory();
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
        try {
            unregisterReceiver(screenReceiver);
        } catch (IllegalArgumentException ignored) {
        }
        mainHandler.removeCallbacksAndMessages(null);
        if (wakeMonitor != null) {
            wakeMonitor.stop();
        }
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
        String deviceId = RoxyConfig.getDeviceId(this);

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
                String suffix = RoxyConfig.isWakeWordEnabled(RoxyPhoneService.this) ? " + Hey ROXY" : "";
                updateStatus("Connected (WSS Live • " + deviceId + suffix + ")");
                catchUpPendingActions();
                reportBluetoothInventory();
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

    private void reportBluetoothInventory() {
        String gatewayUrl = RoxyConfig.getGatewayUrl(this);
        String token = RoxyConfig.getDeviceToken(this);
        if (token.isEmpty()) {
            return;
        }
        try {
            JSONArray bonded = BluetoothAudioManager.getBondedInventoryJson(this);
            JSONObject body = new JSONObject();
            body.put("bonded", bonded);
            okhttp3.MediaType jsonMedia = okhttp3.MediaType.get("application/json; charset=utf-8");
            Request req = new Request.Builder()
                    .url(gatewayUrl + "/v1/devices/bluetooth/inventory")
                    .addHeader("Authorization", "Bearer " + token)
                    .post(okhttp3.RequestBody.create(body.toString(), jsonMedia))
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

    private void catchUpPendingActions() {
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
                        String actionType = actionObj.optString("action_type", "phone_call");
                        JSONObject actionPayload = actionObj.optJSONObject("payload");
                        if (actionPayload == null) {
                            actionPayload = actionObj;
                        }
                        if (RoxyConfig.markActionIfNew(RoxyPhoneService.this, actionId)) {
                            String result = OsActionExecutor.executeAction(
                                    RoxyPhoneService.this, actionType, actionPayload
                            );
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
                JSONObject actionPayload = actionWrapper.optJSONObject("payload");
                if (actionPayload == null) {
                    actionPayload = new JSONObject();
                }
                String outcome = OsActionExecutor.executeAction(this, actionType, actionPayload);
                updateStatus("Connected • " + outcome);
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
        PendingIntent openPending = PendingIntent.getActivity(
                this,
                0,
                openIntent,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
        );

        Intent askIntent = new Intent(this, RoxyAssistActivity.class);
        askIntent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        askIntent.putExtra(RoxyAssistActivity.EXTRA_AUTO_LISTEN, true);
        PendingIntent askPending = PendingIntent.getActivity(
                this,
                1501,
                askIntent,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
        );

        return new NotificationCompat.Builder(this, BRIDGE_CHANNEL_ID)
                .setSmallIcon(R.drawable.ic_launcher)
                .setContentTitle("ROXY Assistant Bridge")
                .setContentText(statusText)
                .setOngoing(true)
                .setOnlyAlertOnce(true)
                .setContentIntent(openPending)
                .addAction(R.drawable.ic_launcher, "Ask ROXY", askPending)
                .build();
    }

    private void createNotificationChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            NotificationChannel channel = new NotificationChannel(
                    BRIDGE_CHANNEL_ID,
                    "ROXY Assistant Bridge Service",
                    NotificationManager.IMPORTANCE_LOW
            );
            channel.setDescription("Keeps Android device paired with ROXY for instant voice, calls, and alarms.");
            NotificationManager manager = getSystemService(NotificationManager.class);
            if (manager != null) {
                manager.createNotificationChannel(channel);
            }
        }
    }
}
