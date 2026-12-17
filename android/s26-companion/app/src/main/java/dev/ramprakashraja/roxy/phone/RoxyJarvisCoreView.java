package dev.ramprakashraja.roxy.phone;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.DashPathEffect;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.RadialGradient;
import android.graphics.RectF;
import android.graphics.Shader;
import android.os.SystemClock;
import android.util.AttributeSet;
import android.view.View;

/**
 * Movie-inspired crimson holographic waveform core for ROXY (wavy multi-harmonic plasma
 * ribbons + counter-rotating Stark-style telemetry rings responding to voice & brain state).
 */
public class RoxyJarvisCoreView extends View {

    public static final int MODE_IDLE = 0;
    public static final int MODE_LISTENING = 1;
    public static final int MODE_THINKING = 2;
    public static final int MODE_SPEAKING = 3;

    private int mode = MODE_IDLE;
    private float targetAmplitude = 0.0f;
    private float smoothedAmplitude = 0.0f;
    private float phase = 0.0f;
    private long lastFrameMs = 0L;

    private final Paint haloPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint outerRingPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint innerRingPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint wavePrimaryPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint waveSecondaryPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint coreGlowPaint = new Paint(Paint.ANTI_ALIAS_FLAG);

    private final Path wavePath1 = new Path();
    private final Path wavePath2 = new Path();
    private final RectF arcRect = new RectF();
    private float cachedRadius = -1f;

    public RoxyJarvisCoreView(Context context) {
        super(context);
        init();
    }

    public RoxyJarvisCoreView(Context context, AttributeSet attrs) {
        super(context, attrs);
        init();
    }

    public RoxyJarvisCoreView(Context context, AttributeSet attrs, int defStyleAttr) {
        super(context, attrs, defStyleAttr);
        init();
    }

    private void init() {
        outerRingPaint.setStyle(Paint.Style.STROKE);
        outerRingPaint.setColor(Color.argb(175, 255, 25, 25));
        outerRingPaint.setStrokeCap(Paint.Cap.ROUND);

        innerRingPaint.setStyle(Paint.Style.STROKE);
        innerRingPaint.setColor(Color.argb(200, 255, 190, 190));
        innerRingPaint.setStrokeCap(Paint.Cap.ROUND);

        wavePrimaryPaint.setStyle(Paint.Style.STROKE);
        wavePrimaryPaint.setColor(Color.rgb(255, 20, 20));
        wavePrimaryPaint.setStrokeJoin(Paint.Join.ROUND);

        waveSecondaryPaint.setStyle(Paint.Style.STROKE);
        waveSecondaryPaint.setColor(Color.argb(185, 255, 150, 150));
        waveSecondaryPaint.setStrokeJoin(Paint.Join.ROUND);

        haloPaint.setStyle(Paint.Style.FILL);
        coreGlowPaint.setStyle(Paint.Style.FILL);
    }

    public void setMode(int newMode) {
        this.mode = newMode;
        if (newMode == MODE_IDLE) {
            this.targetAmplitude = 0.1f;
        } else if (newMode == MODE_THINKING) {
            this.targetAmplitude = 0.65f;
        } else if (newMode == MODE_SPEAKING) {
            this.targetAmplitude = 0.72f;
        }
        invalidate();
    }

    public void setAmplitude(float amplitude01) {
        this.targetAmplitude = Math.max(0.05f, Math.min(1.0f, amplitude01));
    }

    @Override
    protected void onDraw(Canvas canvas) {
        super.onDraw(canvas);
        int w = getWidth();
        int h = getHeight();
        if (w <= 0 || h <= 0) {
            return;
        }

        long now = SystemClock.uptimeMillis();
        float dt = lastFrameMs == 0L ? 0.016f : Math.min(0.05f, (now - lastFrameMs) / 1000.0f);
        lastFrameMs = now;

        float speed;
        switch (mode) {
            case MODE_LISTENING:
                speed = 5.4f;
                break;
            case MODE_THINKING:
                speed = 7.8f;
                break;
            case MODE_SPEAKING:
                speed = 6.2f + 1.5f * (float) Math.sin(phase * 1.4f);
                targetAmplitude = 0.45f + 0.40f * Math.abs((float) Math.sin(phase * 1.9f));
                break;
            default:
                speed = 2.0f;
                targetAmplitude = 0.15f;
                break;
        }
        phase += dt * speed;
        smoothedAmplitude += (targetAmplitude - smoothedAmplitude) * 0.24f;

        float cx = w * 0.5f;
        float cy = h * 0.5f;
        float maxR = Math.min(w, h) * 0.46f;

        if (Math.abs(maxR - cachedRadius) > 1.0f) {
            cachedRadius = maxR;
            haloPaint.setShader(new RadialGradient(
                    cx, cy, maxR,
                    new int[]{Color.argb(120, 255, 0, 0), Color.argb(40, 255, 0, 0), Color.TRANSPARENT},
                    new float[]{0.0f, 0.55f, 1.0f},
                    Shader.TileMode.CLAMP
            ));
            coreGlowPaint.setShader(new RadialGradient(
                    cx, cy, maxR * 0.42f,
                    new int[]{Color.argb(230, 255, 180, 180), Color.argb(190, 255, 0, 0), Color.TRANSPARENT},
                    new float[]{0.0f, 0.55f, 1.0f},
                    Shader.TileMode.CLAMP
            ));
            float strokeBase = Math.max(2.0f, maxR * 0.045f);
            outerRingPaint.setStrokeWidth(strokeBase * 0.85f);
            outerRingPaint.setPathEffect(new DashPathEffect(new float[]{maxR * 0.18f, maxR * 0.10f}, 0));
            innerRingPaint.setStrokeWidth(strokeBase * 0.65f);
            wavePrimaryPaint.setStrokeWidth(strokeBase * 1.15f);
            waveSecondaryPaint.setStrokeWidth(strokeBase * 0.72f);
        }

        // 1. Ambient plasma halo
        canvas.drawCircle(cx, cy, maxR, haloPaint);

        // 2. Outer rotating dashed Stark HUD telemetry ring (clockwise)
        float outerAngle = (phase * 28f) % 360f;
        float rOuter = maxR * 0.92f;
        arcRect.set(cx - rOuter, cy - rOuter, cx + rOuter, cy + rOuter);
        canvas.drawArc(arcRect, outerAngle, 360f, false, outerRingPaint);

        // 3. Counter-rotating broken orbital segments
        float innerAngle = (-phase * 46f) % 360f;
        float rSeg = maxR * 0.78f;
        arcRect.set(cx - rSeg, cy - rSeg, cx + rSeg, cy + rSeg);
        canvas.drawArc(arcRect, innerAngle, 68f, false, innerRingPaint);
        canvas.drawArc(arcRect, innerAngle + 120f, 52f, false, innerRingPaint);
        canvas.drawArc(arcRect, innerAngle + 240f, 68f, false, innerRingPaint);

        // 4. Dual Fourier multi-harmonic wavy plasma ribbons
        float waveBaseR = maxR * (0.50f + 0.05f * smoothedAmplitude);
        float waveAmp = maxR * (0.06f + 0.14f * smoothedAmplitude);
        buildWavePath(wavePath1, cx, cy, waveBaseR, waveAmp, phase, 5, 9, 1.0f);
        buildWavePath(wavePath2, cx, cy, waveBaseR * 0.86f, waveAmp * 0.85f, -phase * 1.35f, 4, 7, -1.0f);

        canvas.drawPath(wavePath1, wavePrimaryPaint);
        canvas.drawPath(wavePath2, waveSecondaryPaint);

        // 5. Breathing inner plasma nucleus
        float corePulse = 0.88f + 0.24f * smoothedAmplitude + 0.06f * (float) Math.sin(phase * 2.2f);
        canvas.drawCircle(cx, cy, maxR * 0.30f * corePulse, coreGlowPaint);

        if (isAttachedToWindow() && getVisibility() == VISIBLE) {
            postInvalidateOnAnimation();
        }
    }

    private static void buildWavePath(
            Path path,
            float cx,
            float cy,
            float baseR,
            float amp,
            float ph,
            int freq1,
            int freq2,
            float dir
    ) {
        path.reset();
        final int steps = 72;
        for (int i = 0; i <= steps; i++) {
            double theta = (2.0 * Math.PI * i) / steps;
            double harmonic = 0.62 * Math.sin(freq1 * theta + ph * dir)
                    + 0.38 * Math.cos(freq2 * theta - 1.45 * ph * dir);
            float r = baseR + amp * (float) harmonic;
            float x = cx + r * (float) Math.cos(theta);
            float y = cy + r * (float) Math.sin(theta);
            if (i == 0) {
                path.moveTo(x, y);
            } else {
                path.lineTo(x, y);
            }
        }
        path.close();
    }
}
