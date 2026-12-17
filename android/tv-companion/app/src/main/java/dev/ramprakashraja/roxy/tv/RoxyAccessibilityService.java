package dev.ramprakashraja.roxy.tv;

import android.accessibilityservice.AccessibilityService;
import android.view.accessibility.AccessibilityEvent;
import java.lang.ref.WeakReference;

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
        // Passive listener: no UI event capture needed.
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
