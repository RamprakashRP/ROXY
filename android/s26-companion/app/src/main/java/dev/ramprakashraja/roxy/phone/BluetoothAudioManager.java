package dev.ramprakashraja.roxy.phone;

import android.Manifest;
import android.annotation.SuppressLint;
import android.bluetooth.BluetoothA2dp;
import android.bluetooth.BluetoothAdapter;
import android.bluetooth.BluetoothDevice;
import android.bluetooth.BluetoothHeadset;
import android.bluetooth.BluetoothProfile;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.provider.Settings;
import android.util.Log;

import androidx.core.content.ContextCompat;

import org.json.JSONArray;
import org.json.JSONObject;

import java.lang.reflect.Method;
import java.util.List;
import java.util.Locale;
import java.util.Set;

/**
 * Controls Bluetooth Audio A2DP/HFP connections and reports bonded device inventory cleanly.
 */
public final class BluetoothAudioManager {

    private static final String TAG = "BluetoothAudioManager";

    private BluetoothAudioManager() {
    }

    public static boolean hasPermission(Context context) {
        if (android.os.Build.VERSION.SDK_INT >= android.os.Build.VERSION_CODES.S) {
            return ContextCompat.checkSelfPermission(context, Manifest.permission.BLUETOOTH_CONNECT)
                    == PackageManager.PERMISSION_GRANTED;
        }
        return true;
    }

    @SuppressLint("MissingPermission")
    public static JSONArray getBondedInventoryJson(Context context) {
        JSONArray arr = new JSONArray();
        if (!hasPermission(context)) {
            return arr;
        }
        BluetoothAdapter adapter = BluetoothAdapter.getDefaultAdapter();
        if (adapter == null || !adapter.isEnabled()) {
            return arr;
        }
        Set<BluetoothDevice> bonded = adapter.getBondedDevices();
        if (bonded == null) {
            return arr;
        }
        for (BluetoothDevice dev : bonded) {
            try {
                String name = dev.getName();
                if (name == null || name.trim().isEmpty()) {
                    continue;
                }
                boolean connected = false;
                try {
                    Method isConn = dev.getClass().getMethod("isConnected");
                    Object res = isConn.invoke(dev);
                    connected = res instanceof Boolean && (Boolean) res;
                } catch (Exception ignored) {
                }
                JSONObject obj = new JSONObject();
                obj.put("name", name.trim());
                obj.put("address", dev.getAddress() == null ? "" : dev.getAddress());
                obj.put("connected", connected);
                arr.put(obj);
            } catch (Exception ignored) {
            }
        }
        return arr;
    }

    @SuppressLint("MissingPermission")
    public static String connectAudioDevice(Context context, String queryName) {
        if (!hasPermission(context)) {
            return "BLUETOOTH_CONNECT permission missing";
        }
        BluetoothAdapter adapter = BluetoothAdapter.getDefaultAdapter();
        if (adapter == null || !adapter.isEnabled()) {
            openBluetoothSettings(context);
            return "Bluetooth is off — opened Bluetooth settings";
        }
        BluetoothDevice target = findBondedDevice(adapter, queryName);
        if (target == null) {
            openBluetoothSettings(context);
            return "No paired device matching '" + queryName + "' — opened settings";
        }
        String resolvedName = target.getName() != null ? target.getName() : queryName;

        routeProfile(context, adapter, BluetoothProfile.A2DP, target, true);
        routeProfile(context, adapter, BluetoothProfile.HEADSET, target, true);
        return "Connecting " + resolvedName;
    }

    @SuppressLint("MissingPermission")
    public static String disconnectAudioDevice(Context context, String queryName) {
        if (!hasPermission(context)) {
            return "BLUETOOTH_CONNECT permission missing";
        }
        BluetoothAdapter adapter = BluetoothAdapter.getDefaultAdapter();
        if (adapter == null || !adapter.isEnabled()) {
            return "Bluetooth is already off";
        }
        BluetoothDevice specific = (queryName == null || queryName.trim().isEmpty())
                ? null
                : findBondedDevice(adapter, queryName);

        routeProfile(context, adapter, BluetoothProfile.A2DP, specific, false);
        routeProfile(context, adapter, BluetoothProfile.HEADSET, specific, false);
        return specific != null
                ? "Disconnecting " + specific.getName()
                : "Disconnecting active Bluetooth audio";
    }

    @SuppressLint("MissingPermission")
    private static BluetoothDevice findBondedDevice(BluetoothAdapter adapter, String queryName) {
        Set<BluetoothDevice> bonded = adapter.getBondedDevices();
        if (bonded == null || queryName == null) {
            return null;
        }
        String needle = queryName.toLowerCase(Locale.ROOT).trim();
        if (needle.isEmpty()) {
            return null;
        }
        BluetoothDevice partial = null;
        for (BluetoothDevice dev : bonded) {
            String name = dev.getName();
            if (name == null) {
                continue;
            }
            String lower = name.toLowerCase(Locale.ROOT).trim();
            if (lower.equals(needle)) {
                return dev;
            }
            if (partial == null && (lower.contains(needle) || needle.contains(lower))) {
                partial = dev;
            }
        }
        if (partial != null) {
            return partial;
        }
        // Fallback token overlap (e.g. "Sony XM5" -> "WH-1000XM5")
        String[] tokens = needle.split("\\s+");
        for (BluetoothDevice dev : bonded) {
            String name = dev.getName();
            if (name == null) {
                continue;
            }
            String lower = name.toLowerCase(Locale.ROOT);
            for (String tok : tokens) {
                if (tok.length() >= 3 && lower.contains(tok)) {
                    return dev;
                }
            }
        }
        return null;
    }

    @SuppressLint("MissingPermission")
    private static void routeProfile(
            Context context,
            BluetoothAdapter adapter,
            int profileId,
            BluetoothDevice targetOrNull,
            boolean connect
    ) {
        adapter.getProfileProxy(context.getApplicationContext(), new BluetoothProfile.ServiceListener() {
            @Override
            public void onServiceConnected(int profile, BluetoothProfile proxy) {
                try {
                    String methodName = connect ? "connect" : "disconnect";
                    Method m = proxy.getClass().getMethod(methodName, BluetoothDevice.class);
                    m.setAccessible(true);
                    if (connect) {
                        if (targetOrNull != null) {
                            m.invoke(proxy, targetOrNull);
                        }
                    } else if (targetOrNull != null) {
                        m.invoke(proxy, targetOrNull);
                    } else {
                        List<BluetoothDevice> active = proxy.getConnectedDevices();
                        for (BluetoothDevice dev : active) {
                            m.invoke(proxy, dev);
                        }
                    }
                } catch (Exception e) {
                    Log.w(TAG, "Profile " + profileId + " routing fallback needed: " + e.getMessage());
                    if (profileId == BluetoothProfile.A2DP) {
                        openBluetoothSettings(context);
                    }
                } finally {
                    adapter.closeProfileProxy(profile, proxy);
                }
            }

            @Override
            public void onServiceDisconnected(int profile) {
            }
        }, profileId);
    }

    private static void openBluetoothSettings(Context context) {
        try {
            Intent i = new Intent(Settings.ACTION_BLUETOOTH_SETTINGS);
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            context.startActivity(i);
        } catch (Exception ignored) {
        }
    }
}
