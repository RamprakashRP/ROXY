package dev.ramprakashraja.roxy.phone;

import android.accessibilityservice.AccessibilityService;
import android.view.accessibility.AccessibilityEvent;
import java.lang.ref.WeakReference;

/**
 * Optional accessibility service allowing ROXY's Remote Laptop Keyboard to type directly into
 * focused Phone or Tablet input boxes without manually tapping Paste.
 */
public class RoxyAccessibilityService extends AccessibilityService {
    private static volatile WeakReference<RoxyAccessibilityService> instanceRef = new WeakReference<>(null);

    public static RoxyAccessibilityService getInstance() {
        return instanceRef.get();
    }

    public static boolean isConnected() {
        return instanceRef.get() != null;
    }

    @Override
    protected void onServiceConnected() {
        super.onServiceConnected();
        instanceRef = new WeakReference<>(this);
    }

    @Override
    public void onAccessibilityEvent(AccessibilityEvent event) {
        // Passive focus target only; no screen logging or capture.
    }

    @Override
    public void onInterrupt() {
        // Required override.
    }

    @Override
    public void onDestroy() {
        super.onDestroy();
        if (instanceRef.get() == this) {
            instanceRef.clear();
        }
    }
}
