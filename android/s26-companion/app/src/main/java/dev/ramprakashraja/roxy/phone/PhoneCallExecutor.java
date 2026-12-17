package dev.ramprakashraja.roxy.phone;

import android.Manifest;
import android.annotation.SuppressLint;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.database.Cursor;
import android.media.AudioAttributes;
import android.media.RingtoneManager;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.provider.ContactsContract;
import android.telecom.TelecomManager;
import android.util.Log;

import androidx.core.app.NotificationCompat;
import androidx.core.content.ContextCompat;

import org.json.JSONObject;

import java.util.Locale;

/**
 * Executes phone calls and proactive alert notifications received from ROXY Gateway.
 */
public final class PhoneCallExecutor {

    private static final String TAG = "PhoneCallExecutor";
    public static final String ALERT_CHANNEL_ID = "roxy_alerts";

    private PhoneCallExecutor() {
    }

    public static void ensureAlertChannel(Context context) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            NotificationManager manager = context.getSystemService(NotificationManager.class);
            if (manager == null || manager.getNotificationChannel(ALERT_CHANNEL_ID) != null) {
                return;
            }
            NotificationChannel channel = new NotificationChannel(
                    ALERT_CHANNEL_ID,
                    "ROXY Alerts & Calls",
                    NotificationManager.IMPORTANCE_HIGH
            );
            channel.setDescription("Proactive reminders, alarms, and fallback call prompts from ROXY.");
            AudioAttributes audioAttrs = new AudioAttributes.Builder()
                    .setUsage(AudioAttributes.USAGE_NOTIFICATION_EVENT)
                    .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION)
                    .build();
            channel.setSound(RingtoneManager.getDefaultUri(RingtoneManager.TYPE_NOTIFICATION), audioAttrs);
            channel.enableVibration(true);
            manager.createNotificationChannel(channel);
        }
    }

    public static String executePhoneCall(Context context, JSONObject payload) {
        String contactName = payload.optString("contact_name", "").trim();
        String relationship = payload.optString("relationship", "").trim();
        String phoneNumber = sanitizePhoneNumber(payload.optString("phone_number", ""));

        if (phoneNumber.isEmpty() && !contactName.isEmpty()) {
            phoneNumber = lookupPhoneNumberFromContacts(context, contactName);
        }
        if (phoneNumber.isEmpty() && !relationship.isEmpty()) {
            phoneNumber = lookupPhoneNumberFromContacts(context, relationship);
        }

        String displayTarget = contactName.isEmpty() ? (phoneNumber.isEmpty() ? "Unknown Contact" : phoneNumber) : contactName;
        if (phoneNumber.isEmpty()) {
            String msg = "Could not find phone number for " + displayTarget + " in memory or S26 contacts.";
            postFallbackNotification(
                    context,
                    "ROXY Call Needs Contact Number",
                    msg,
                    new Intent(Intent.ACTION_DIAL)
            );
            return msg;
        }

        boolean hasCallPermission = ContextCompat.checkSelfPermission(
                context, Manifest.permission.CALL_PHONE) == PackageManager.PERMISSION_GRANTED;

        if (hasCallPermission && placeDirectCall(context, phoneNumber)) {
            return "Calling " + displayTarget + " (" + phoneNumber + ")";
        }

        // Fallback: surface high-priority tap-to-dial notification instead of silently dropping
        Intent dialIntent = new Intent(Intent.ACTION_DIAL, Uri.parse("tel:" + Uri.encode(phoneNumber)));
        dialIntent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        postFallbackNotification(
                context,
                "ROXY Ready to Call " + displayTarget,
                "Tap to dial " + phoneNumber + (hasCallPermission ? "" : " (grant CALL_PHONE permission for hands-free calling)"),
                dialIntent
        );
        return "Posted tap-to-dial prompt for " + displayTarget + " (" + phoneNumber + ")";
    }

    @SuppressLint("MissingPermission")
    private static boolean placeDirectCall(Context context, String phoneNumber) {
        Uri telUri = Uri.fromParts("tel", phoneNumber, null);
        // Prefer TelecomManager.placeCall so background ForegroundService can dial without BAL restrictions
        try {
            TelecomManager telecom = (TelecomManager) context.getSystemService(Context.TELECOM_SERVICE);
            if (telecom != null) {
                telecom.placeCall(telUri, new Bundle());
                return true;
            }
        } catch (Exception e) {
            Log.w(TAG, "TelecomManager.placeCall failed, trying ACTION_CALL fallback: " + e.getMessage());
        }

        try {
            Intent callIntent = new Intent(Intent.ACTION_CALL, Uri.parse("tel:" + Uri.encode(phoneNumber)));
            callIntent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            context.startActivity(callIntent);
            return true;
        } catch (Exception e) {
            Log.e(TAG, "ACTION_CALL fallback failed: " + e.getMessage());
            return false;
        }
    }

    public static String lookupPhoneNumberFromContacts(Context context, String queryName) {
        if (ContextCompat.checkSelfPermission(context, Manifest.permission.READ_CONTACTS)
                != PackageManager.PERMISSION_GRANTED) {
            return "";
        }
        String needle = queryName.toLowerCase(Locale.ROOT).trim();
        if (needle.isEmpty()) {
            return "";
        }

        String bestPartial = "";
        String[] projection = new String[]{
                ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME,
                ContactsContract.CommonDataKinds.Phone.NUMBER
        };
        try (Cursor cursor = context.getContentResolver().query(
                ContactsContract.CommonDataKinds.Phone.CONTENT_URI,
                projection,
                null,
                null,
                null
        )) {
            if (cursor == null) {
                return "";
            }
            int nameIdx = cursor.getColumnIndex(ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME);
            int numIdx = cursor.getColumnIndex(ContactsContract.CommonDataKinds.Phone.NUMBER);
            while (cursor.moveToNext()) {
                String display = nameIdx >= 0 ? cursor.getString(nameIdx) : null;
                String rawNum = numIdx >= 0 ? cursor.getString(numIdx) : null;
                if (display == null || rawNum == null) {
                    continue;
                }
                String cleaned = sanitizePhoneNumber(rawNum);
                if (cleaned.isEmpty()) {
                    continue;
                }
                String lowerDisplay = display.toLowerCase(Locale.ROOT).trim();
                if (lowerDisplay.equals(needle)) {
                    return cleaned;
                }
                if (bestPartial.isEmpty() && (lowerDisplay.contains(needle) || needle.contains(lowerDisplay))) {
                    bestPartial = cleaned;
                }
            }
        } catch (Exception e) {
            Log.e(TAG, "Contacts lookup failed: " + e.getMessage());
        }
        return bestPartial;
    }

    public static void postProactiveNotification(Context context, String title, String message) {
        Intent openIntent = new Intent(context, MainActivity.class);
        openIntent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        postFallbackNotification(context, title, message, openIntent);
    }

    private static void postFallbackNotification(Context context, String title, String message, Intent tapIntent) {
        ensureAlertChannel(context);
        tapIntent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        int flags = PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE;
        PendingIntent pendingIntent = PendingIntent.getActivity(
                context,
                (int) (System.currentTimeMillis() & 0xFFFF),
                tapIntent,
                flags
        );

        NotificationCompat.Builder builder = new NotificationCompat.Builder(context, ALERT_CHANNEL_ID)
                .setSmallIcon(R.drawable.ic_launcher)
                .setContentTitle(title)
                .setContentText(message)
                .setStyle(new NotificationCompat.BigTextStyle().bigText(message))
                .setPriority(NotificationCompat.PRIORITY_HIGH)
                .setAutoCancel(true)
                .setContentIntent(pendingIntent);

        NotificationManager manager = context.getSystemService(NotificationManager.class);
        if (manager != null) {
            manager.notify((int) (System.currentTimeMillis() & 0x7FFFFFFF), builder.build());
        }
    }

    private static String sanitizePhoneNumber(String raw) {
        if (raw == null) {
            return "";
        }
        String trimmed = raw.trim();
        if (trimmed.isEmpty() || "null".equalsIgnoreCase(trimmed)) {
            return "";
        }
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < trimmed.length(); i++) {
            char ch = trimmed.charAt(i);
            if (Character.isDigit(ch) || (ch == '+' && sb.length() == 0)) {
                sb.append(ch);
            }
        }
        return sb.toString();
    }
}
