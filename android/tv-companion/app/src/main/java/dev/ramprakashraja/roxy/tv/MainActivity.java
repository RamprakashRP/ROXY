package dev.ramprakashraja.roxy.tv;

import android.app.Activity;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.os.Build;
import android.os.Bundle;
import android.provider.Settings;
import android.widget.Button;
import android.widget.EditText;
import android.widget.TextView;
import android.widget.Toast;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import okhttp3.MediaType;
import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.RequestBody;
import okhttp3.Response;
import org.json.JSONObject;

public class MainActivity extends Activity {
    private static final MediaType JSON_MT = MediaType.get("application/json; charset=utf-8");

    private final ExecutorService executor = Executors.newSingleThreadExecutor();
    private final OkHttpClient http = new OkHttpClient();

    private TextView statusText;
    private TextView accessibilityText;
    private EditText gatewayUrlInput;
    private EditText adminKeyInput;
    private EditText tokenInput;

    private final BroadcastReceiver statusReceiver = new BroadcastReceiver() {
        @Override
        public void onReceive(Context context, Intent intent) {
            refreshStatusLabels();
        }
    };

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_main);

        statusText = findViewById(R.id.statusText);
        accessibilityText = findViewById(R.id.accessibilityText);
        gatewayUrlInput = findViewById(R.id.gatewayUrlInput);
        adminKeyInput = findViewById(R.id.adminKeyInput);
        tokenInput = findViewById(R.id.tokenInput);

        gatewayUrlInput.setText(RoxyConfig.getGatewayUrl(this));
        tokenInput.setText(RoxyConfig.getDeviceToken(this));

        Button pairAdminBtn = findViewById(R.id.pairAdminBtn);
        Button saveConnectBtn = findViewById(R.id.saveConnectBtn);
        Button accessibilityBtn = findViewById(R.id.accessibilityBtn);
        Button testVolUpBtn = findViewById(R.id.testVolUpBtn);
        Button testMuteBtn = findViewById(R.id.testMuteBtn);
        Button testHomeBtn = findViewById(R.id.testHomeBtn);

        pairAdminBtn.setOnClickListener(v -> pairWithAdminKey());
        saveConnectBtn.setOnClickListener(v -> saveTokenAndStartService());
        accessibilityBtn.setOnClickListener(v -> startActivity(new Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS)));
        testVolUpBtn.setOnClickListener(v -> TvCommandExecutor.execute(this, "volume_up"));
        testMuteBtn.setOnClickListener(v -> TvCommandExecutor.execute(this, "mute_toggle"));
        testHomeBtn.setOnClickListener(v -> TvCommandExecutor.execute(this, "home"));

        if (!RoxyConfig.getDeviceToken(this).isEmpty()) {
            startBridgeService();
        }
        refreshStatusLabels();
    }

    @Override
    protected void onResume() {
        super.onResume();
        IntentFilter filter = new IntentFilter(RoxyTvService.ACTION_STATUS_CHANGED);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            registerReceiver(statusReceiver, filter, Context.RECEIVER_NOT_EXPORTED);
        } else {
            registerReceiver(statusReceiver, filter);
        }
        refreshStatusLabels();
    }

    @Override
    protected void onPause() {
        super.onPause();
        unregisterReceiver(statusReceiver);
    }

    @Override
    protected void onDestroy() {
        executor.shutdownNow();
        super.onDestroy();
    }

    private void pairWithAdminKey() {
        String url = gatewayUrlInput.getText().toString().trim();
        String adminKey = adminKeyInput.getText().toString().trim();
        if (adminKey.isEmpty()) {
            Toast.makeText(this, "Enter ROXY_GATEWAY_ADMIN_KEY first", Toast.LENGTH_SHORT).show();
            return;
        }
        RoxyConfig.setGatewayUrl(this, url);
        RoxyConfig.setLastStatus(this, "Pairing Google TV Streamer...");
        refreshStatusLabels();

        executor.execute(() -> {
            try {
                JSONObject body = new JSONObject();
                body.put("device_id", RoxyConfig.getDeviceId(this));
                body.put("device_name", "Google TV Streamer 4K");
                body.put("device_type", "google-android-tv");
                body.put("room", "bedroom");

                Request req = new Request.Builder()
                        .url(RoxyConfig.getGatewayUrl(this) + "/v1/devices/register")
                        .header("X-Admin-Key", adminKey)
                        .post(RequestBody.create(body.toString(), JSON_MT))
                        .build();

                try (Response resp = http.newCall(req).execute()) {
                    String raw = resp.body() != null ? resp.body().string() : "";
                    if (!resp.isSuccessful()) {
                        runOnUiThread(() -> {
                            RoxyConfig.setLastStatus(this, "Pairing failed (HTTP " + resp.code() + ")");
                            refreshStatusLabels();
                        });
                        return;
                    }
                    JSONObject parsed = new JSONObject(raw);
                    String token = parsed.optString("bearer_token", "");
                    runOnUiThread(() -> {
                        adminKeyInput.setText("");
                        RoxyConfig.setDeviceToken(this, token);
                        tokenInput.setText(token);
                        startBridgeService();
                        Toast.makeText(this, "Paired & connected to ROXY!", Toast.LENGTH_SHORT).show();
                    });
                }
            } catch (Exception ex) {
                runOnUiThread(() -> {
                    RoxyConfig.setLastStatus(this, "Pairing error: " + ex.getMessage());
                    refreshStatusLabels();
                });
            }
        });
    }

    private void saveTokenAndStartService() {
        RoxyConfig.setGatewayUrl(this, gatewayUrlInput.getText().toString());
        String token = tokenInput.getText().toString().trim();
        if (token.isEmpty()) {
            Toast.makeText(this, "Paste a device token or pair using Admin Key", Toast.LENGTH_SHORT).show();
            return;
        }
        RoxyConfig.setDeviceToken(this, token);
        startBridgeService();
        Toast.makeText(this, "Saved! Connecting to ROXY...", Toast.LENGTH_SHORT).show();
    }

    private void startBridgeService() {
        Intent svc = new Intent(this, RoxyTvService.class);
        startForegroundService(svc);
    }

    private void refreshStatusLabels() {
        statusText.setText("Status: " + RoxyConfig.getLastStatus(this));
        boolean acc = RoxyAccessibilityService.isConnected();
        accessibilityText.setText("Accessibility Service (Back / Sleep): " + (acc ? "ENABLED" : "OFF (optional — tap Enable Accessibility)"));
    }
}
