package dev.ramprakashraja.roxy.phone;

import android.Manifest;
import android.app.Activity;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.pm.PackageManager;
import android.os.Build;
import android.os.Bundle;
import android.provider.Settings;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import androidx.core.app.ActivityCompat;
import androidx.core.content.ContextCompat;

import org.json.JSONObject;

import java.io.IOException;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.TimeUnit;

import okhttp3.Call;
import okhttp3.Callback;
import okhttp3.MediaType;
import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.RequestBody;
import okhttp3.Response;

/**
 * Pairing and live diagnostics dashboard for the Samsung S26 Ultra Phone Bridge.
 */
public class MainActivity extends Activity {

    private static final int REQ_PERMISSIONS = 1001;
    private static final MediaType JSON_MEDIA = MediaType.get("application/json; charset=utf-8");

    private TextView tvStatus;
    private TextView tvPermissions;
    private TextView tvPairedInfo;
    private LinearLayout layoutPaired;
    private LinearLayout layoutSetup;
    private EditText etGatewayUrl;
    private EditText etAdminKey;
    private EditText etDeviceToken;

    private final OkHttpClient httpClient = new OkHttpClient.Builder()
            .connectTimeout(15, TimeUnit.SECONDS)
            .readTimeout(15, TimeUnit.SECONDS)
            .build();

    private final BroadcastReceiver statusReceiver = new BroadcastReceiver() {
        @Override
        public void onReceive(Context context, Intent intent) {
            if (intent != null && RoxyConfig.ACTION_STATUS_CHANGED.equals(intent.getAction())) {
                String status = intent.getStringExtra(RoxyConfig.EXTRA_STATUS);
                if (status != null) {
                    tvStatus.setText("Status: " + status);
                }
            }
        }
    };

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_main);

        tvStatus = findViewById(R.id.tvStatus);
        tvPermissions = findViewById(R.id.tvPermissions);
        tvPairedInfo = findViewById(R.id.tvPairedInfo);
        layoutPaired = findViewById(R.id.layoutPaired);
        layoutSetup = findViewById(R.id.layoutSetup);
        etGatewayUrl = findViewById(R.id.etGatewayUrl);
        etAdminKey = findViewById(R.id.etAdminKey);
        etDeviceToken = findViewById(R.id.etDeviceToken);

        etGatewayUrl.setText(RoxyConfig.getGatewayUrl(this));

        Button btnQuickPair = findViewById(R.id.btnQuickPair);
        Button btnSaveToken = findViewById(R.id.btnSaveToken);
        Button btnReconnect = findViewById(R.id.btnReconnect);
        Button btnGrantPerms = findViewById(R.id.btnGrantPerms);
        Button btnShowRepair = findViewById(R.id.btnShowRepair);

        btnQuickPair.setOnClickListener(v -> performQuickPair());
        btnSaveToken.setOnClickListener(v -> saveManualToken());
        btnReconnect.setOnClickListener(v -> startBridgeService(true));
        btnGrantPerms.setOnClickListener(v -> requestMissingPermissions());
        btnShowRepair.setOnClickListener(v -> showSetupView());

        requestMissingPermissions();
        refreshUi();

        if (RoxyConfig.hasCredentials(this)) {
            startBridgeService(false);
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        IntentFilter filter = new IntentFilter(RoxyConfig.ACTION_STATUS_CHANGED);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            registerReceiver(statusReceiver, filter, Context.RECEIVER_NOT_EXPORTED);
        } else {
            registerReceiver(statusReceiver, filter);
        }
        refreshUi();
    }

    @Override
    protected void onPause() {
        super.onPause();
        try {
            unregisterReceiver(statusReceiver);
        } catch (IllegalArgumentException ignored) {
        }
    }

    private void refreshUi() {
        tvStatus.setText("Status: " + RoxyConfig.getStatusText(this));
        updatePermissionsBanner();

        if (RoxyConfig.hasCredentials(this)) {
            layoutPaired.setVisibility(View.VISIBLE);
            layoutSetup.setVisibility(View.GONE);
            tvPairedInfo.setText(
                    "Device ID: " + RoxyConfig.DEVICE_ID + "\n"
                            + "Type: " + RoxyConfig.DEVICE_TYPE + "\n"
                            + "Gateway: " + RoxyConfig.getGatewayUrl(this)
            );
        } else {
            showSetupView();
        }
    }

    private void showSetupView() {
        layoutPaired.setVisibility(View.GONE);
        layoutSetup.setVisibility(View.VISIBLE);
    }

    private void updatePermissionsBanner() {
        boolean canCall = ContextCompat.checkSelfPermission(this, Manifest.permission.CALL_PHONE)
                == PackageManager.PERMISSION_GRANTED;
        boolean canContacts = ContextCompat.checkSelfPermission(this, Manifest.permission.READ_CONTACTS)
                == PackageManager.PERMISSION_GRANTED;
        boolean canNotify = Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU
                || ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS)
                == PackageManager.PERMISSION_GRANTED;
        boolean canOverlay = Settings.canDrawOverlays(this);

        tvPermissions.setText(
                "CALL_PHONE: " + (canCall ? "OK" : "MISSING")
                        + "  |  CONTACTS: " + (canContacts ? "OK" : "MISSING")
                        + "\nNOTIF: " + (canNotify ? "OK" : "MISSING")
                        + "  |  OVERLAY: " + (canOverlay ? "OK" : "OPTIONAL")
        );
    }

    private void requestMissingPermissions() {
        List<String> needed = new ArrayList<>();
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.CALL_PHONE)
                != PackageManager.PERMISSION_GRANTED) {
            needed.add(Manifest.permission.CALL_PHONE);
        }
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.READ_CONTACTS)
                != PackageManager.PERMISSION_GRANTED) {
            needed.add(Manifest.permission.READ_CONTACTS);
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU
                && ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS)
                != PackageManager.PERMISSION_GRANTED) {
            needed.add(Manifest.permission.POST_NOTIFICATIONS);
        }
        if (!needed.isEmpty()) {
            ActivityCompat.requestPermissions(this, needed.toArray(new String[0]), REQ_PERMISSIONS);
        }
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        updatePermissionsBanner();
    }

    private void performQuickPair() {
        String url = etGatewayUrl.getText().toString().trim();
        String adminKey = etAdminKey.getText().toString().trim();
        if (adminKey.isEmpty()) {
            Toast.makeText(this, "Enter ROXY_GATEWAY_ADMIN_KEY first", Toast.LENGTH_SHORT).show();
            return;
        }
        RoxyConfig.setGatewayUrl(this, url);
        String resolvedUrl = RoxyConfig.getGatewayUrl(this);
        tvStatus.setText("Status: Registering s26-ultra-bridge...");

        try {
            JSONObject payload = new JSONObject();
            payload.put("device_id", RoxyConfig.DEVICE_ID);
            payload.put("device_name", RoxyConfig.DEVICE_NAME);
            payload.put("device_type", RoxyConfig.DEVICE_TYPE);
            payload.put("room", RoxyConfig.DEVICE_ROOM);

            Request request = new Request.Builder()
                    .url(resolvedUrl + "/v1/devices/register")
                    .addHeader("X-Admin-Key", adminKey)
                    .post(RequestBody.create(payload.toString(), JSON_MEDIA))
                    .build();

            httpClient.newCall(request).enqueue(new Callback() {
                @Override
                public void onFailure(Call call, IOException e) {
                    runOnUiThread(() -> {
                        tvStatus.setText("Status: Pair failed — " + e.getMessage());
                        Toast.makeText(MainActivity.this, "Pair request failed", Toast.LENGTH_LONG).show();
                    });
                }

                @Override
                public void onResponse(Call call, Response response) throws IOException {
                    String bodyStr = response.body() != null ? response.body().string() : "";
                    if (!response.isSuccessful()) {
                        runOnUiThread(() -> tvStatus.setText("Status: Pair error HTTP " + response.code()));
                        return;
                    }
                    try {
                        JSONObject json = new JSONObject(bodyStr);
                        String bearer = json.optString("bearer_token", "").trim();
                        if (bearer.isEmpty()) {
                            runOnUiThread(() -> tvStatus.setText("Status: No bearer_token returned"));
                            return;
                        }
                        RoxyConfig.setDeviceToken(MainActivity.this, bearer);
                        runOnUiThread(() -> {
                            etAdminKey.setText("");
                            refreshUi();
                            startBridgeService(true);
                            Toast.makeText(MainActivity.this, "S26 Bridge Paired!", Toast.LENGTH_SHORT).show();
                        });
                    } catch (Exception ex) {
                        runOnUiThread(() -> tvStatus.setText("Status: Invalid pair JSON"));
                    }
                }
            });
        } catch (Exception e) {
            tvStatus.setText("Status: Pair build error");
        }
    }

    private void saveManualToken() {
        String url = etGatewayUrl.getText().toString().trim();
        String token = etDeviceToken.getText().toString().trim();
        if (token.isEmpty()) {
            Toast.makeText(this, "Paste device token first", Toast.LENGTH_SHORT).show();
            return;
        }
        RoxyConfig.setGatewayUrl(this, url);
        RoxyConfig.setDeviceToken(this, token);
        etDeviceToken.setText("");
        refreshUi();
        startBridgeService(true);
    }

    private void startBridgeService(boolean forceReconnect) {
        Intent serviceIntent = new Intent(this, RoxyPhoneService.class);
        if (forceReconnect) {
            serviceIntent.setAction(RoxyPhoneService.ACTION_RECONNECT);
        }
        ContextCompat.startForegroundService(this, serviceIntent);
    }
}
