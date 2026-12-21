package dev.ramprakashraja.roxy.watch;

import android.app.PendingIntent;
import android.content.Intent;
import android.os.RemoteException;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.wear.watchface.complications.data.ComplicationData;
import androidx.wear.watchface.complications.data.ComplicationType;
import androidx.wear.watchface.complications.data.PlainComplicationText;
import androidx.wear.watchface.complications.data.ShortTextComplicationData;
import androidx.wear.watchface.complications.datasource.ComplicationDataSourceService;
import androidx.wear.watchface.complications.datasource.ComplicationRequest;

/**
 * Watch-face complication launching ROXY voice listening in a single tap from any watch face.
 */
public class RoxyComplicationService extends ComplicationDataSourceService {

    @Nullable
    @Override
    public ComplicationData getPreviewData(@NonNull ComplicationType type) {
        if (type != ComplicationType.SHORT_TEXT) {
            return null;
        }
        return new ShortTextComplicationData.Builder(
                new PlainComplicationText.Builder("ROXY").build(),
                new PlainComplicationText.Builder("Tap to speak to ROXY").build()
        ).build();
    }

    @Override
    public void onComplicationRequest(
            @NonNull ComplicationRequest request,
            @NonNull ComplicationRequestListener listener
    ) {
        try {
            if (request.getComplicationType() != ComplicationType.SHORT_TEXT) {
                listener.onComplicationData(null);
                return;
            }
            Intent launch = new Intent(this, MainActivity.class);
            launch.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
            launch.putExtra(MainActivity.EXTRA_QUICK_CMD, "listen");
            PendingIntent tapAction = PendingIntent.getActivity(
                    this,
                    1701,
                    launch,
                    PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
            );
            ComplicationData data = new ShortTextComplicationData.Builder(
                    new PlainComplicationText.Builder("ROXY").build(),
                    new PlainComplicationText.Builder("Ask ROXY").build()
            ).setTapAction(tapAction).build();
            listener.onComplicationData(data);
        } catch (RemoteException ignored) {
            // Watch face disconnected while waiting for complication data.
        }
    }
}
