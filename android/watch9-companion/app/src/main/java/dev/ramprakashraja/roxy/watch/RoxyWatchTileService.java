package dev.ramprakashraja.roxy.watch;

import android.content.Context;

import androidx.annotation.NonNull;
import androidx.wear.protolayout.ActionBuilders;
import androidx.wear.protolayout.ColorBuilders;
import androidx.wear.protolayout.DimensionBuilders;
import androidx.wear.protolayout.LayoutElementBuilders;
import androidx.wear.protolayout.ModifiersBuilders;
import androidx.wear.protolayout.ResourceBuilders;
import androidx.wear.protolayout.TimelineBuilders;
import androidx.wear.tiles.RequestBuilders;
import androidx.wear.tiles.TileBuilders;
import androidx.wear.tiles.TileService;

import com.google.common.util.concurrent.Futures;
import com.google.common.util.concurrent.ListenableFuture;

/**
 * Wear OS Tile putting 1-tap Ask ROXY, TV Off, TV Mute, and Buds routing one swipe away.
 */
public class RoxyWatchTileService extends TileService {

    private static final String RESOURCES_VERSION = "1";

    @NonNull
    @Override
    protected ListenableFuture<TileBuilders.Tile> onTileRequest(@NonNull RequestBuilders.TileRequest requestParams) {
        Context ctx = getApplicationContext();
        String pkg = ctx.getPackageName();
        String cls = MainActivity.class.getName();

        LayoutElementBuilders.Column root = new LayoutElementBuilders.Column.Builder()
                .setWidth(DimensionBuilders.expand())
                .setHorizontalAlignment(LayoutElementBuilders.HORIZONTAL_ALIGN_CENTER)
                .addContent(
                        new LayoutElementBuilders.Text.Builder()
                                .setText("ROXY")
                                .setFontStyle(
                                        new LayoutElementBuilders.FontStyle.Builder()
                                                .setSize(DimensionBuilders.sp(15))
                                                .setColor(ColorBuilders.argb(0xFFFF0000))
                                                .setWeight(LayoutElementBuilders.FONT_WEIGHT_BOLD)
                                                .build()
                                )
                                .build()
                )
                .addContent(new LayoutElementBuilders.Spacer.Builder().setHeight(DimensionBuilders.dp(8)).build())
                .addContent(buildActionPill("Ask ROXY", pkg, cls, "listen", 0xFFFF0000, 0xFFFFFFFF))
                .addContent(new LayoutElementBuilders.Spacer.Builder().setHeight(DimensionBuilders.dp(6)).build())
                .addContent(
                        new LayoutElementBuilders.Row.Builder()
                                .addContent(buildCompactPill("TV Off", pkg, cls, "turn off tv"))
                                .addContent(new LayoutElementBuilders.Spacer.Builder().setWidth(DimensionBuilders.dp(6)).build())
                                .addContent(buildCompactPill("Mute", pkg, cls, "mute tv"))
                                .build()
                )
                .addContent(new LayoutElementBuilders.Spacer.Builder().setHeight(DimensionBuilders.dp(6)).build())
                .addContent(buildCompactPill("XM5 → S26", pkg, cls, "connect Sony WH-1000XM5 to phone"))
                .build();

        TimelineBuilders.Timeline timeline = new TimelineBuilders.Timeline.Builder()
                .addTimelineEntry(
                        new TimelineBuilders.TimelineEntry.Builder()
                                .setLayout(new LayoutElementBuilders.Layout.Builder().setRoot(root).build())
                                .build()
                )
                .build();

        return Futures.immediateFuture(
                new TileBuilders.Tile.Builder()
                        .setResourcesVersion(RESOURCES_VERSION)
                        .setTileTimeline(timeline)
                        .build()
        );
    }

    @NonNull
    @Override
    protected ListenableFuture<ResourceBuilders.Resources> onTileResourcesRequest(
            @NonNull RequestBuilders.ResourcesRequest requestParams
    ) {
        return Futures.immediateFuture(
                new ResourceBuilders.Resources.Builder()
                        .setVersion(RESOURCES_VERSION)
                        .build()
        );
    }

    private static LayoutElementBuilders.Box buildActionPill(
            String label,
            String pkg,
            String cls,
            String cmd,
            int bgArgb,
            int textArgb
    ) {
        ActionBuilders.LaunchAction launch = new ActionBuilders.LaunchAction.Builder()
                .setAndroidActivity(
                        new ActionBuilders.AndroidActivity.Builder()
                                .setPackageName(pkg)
                                .setClassName(cls)
                                .addKeyToExtraMapping(
                                        MainActivity.EXTRA_QUICK_CMD,
                                        new ActionBuilders.AndroidStringExtra.Builder().setValue(cmd).build()
                                )
                                .build()
                )
                .build();

        ModifiersBuilders.Modifiers mods = new ModifiersBuilders.Modifiers.Builder()
                .setClickable(new ModifiersBuilders.Clickable.Builder().setOnClick(launch).build())
                .setBackground(
                        new ModifiersBuilders.Background.Builder()
                                .setColor(ColorBuilders.argb(bgArgb))
                                .setCorner(new ModifiersBuilders.Corner.Builder().setRadius(DimensionBuilders.dp(20)).build())
                                .build()
                )
                .setPadding(
                        new ModifiersBuilders.Padding.Builder()
                                .setStart(DimensionBuilders.dp(18))
                                .setEnd(DimensionBuilders.dp(18))
                                .setTop(DimensionBuilders.dp(9))
                                .setBottom(DimensionBuilders.dp(9))
                                .build()
                )
                .build();

        return new LayoutElementBuilders.Box.Builder()
                .setModifiers(mods)
                .addContent(
                        new LayoutElementBuilders.Text.Builder()
                                .setText(label)
                                .setFontStyle(
                                        new LayoutElementBuilders.FontStyle.Builder()
                                                .setSize(DimensionBuilders.sp(13))
                                                .setColor(ColorBuilders.argb(textArgb))
                                                .setWeight(LayoutElementBuilders.FONT_WEIGHT_BOLD)
                                                .build()
                                )
                                .build()
                )
                .build();
    }

    private static LayoutElementBuilders.Box buildCompactPill(String label, String pkg, String cls, String cmd) {
        return buildActionPill(label, pkg, cls, cmd, 0xFF1A1A20, 0xFFEAEAF2);
    }
}
