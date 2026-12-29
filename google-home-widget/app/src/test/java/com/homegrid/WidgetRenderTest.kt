@file:OptIn(androidx.glance.appwidget.ExperimentalGlanceRemoteViewsApi::class)

package com.homegrid

import android.app.Activity
import android.appwidget.AppWidgetHostView
import android.graphics.Bitmap
import android.graphics.Canvas
import android.view.View
import android.view.ViewGroup
import android.widget.TextView
import androidx.compose.ui.unit.DpSize
import androidx.compose.ui.unit.dp
import androidx.glance.appwidget.GlanceRemoteViews
import com.homegrid.data.*
import com.homegrid.widget.WidgetContent
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import java.io.File

/** Draws the real RemoteViews, as a launcher would. Pictures go to app/build/shots. */
@RunWith(RobolectricTestRunner::class)
class WidgetRenderTest {
    private fun shot(name: String, w: Int, h: Int, layout: Layout = demoLayout(), devices: List<Device> = DEMO_DEVICES): List<String> {
        val activity = Robolectric.buildActivity(Activity::class.java).setup().get()
        val d = activity.resources.displayMetrics.density
        val views = runBlocking {
            GlanceRemoteViews().compose(activity, DpSize(w.dp, h.dp)) { WidgetContent(7, layout, devices) }.remoteViews
        }
        // A list only fills inside the launcher's own host view.
        val host = AppWidgetHostView(activity)
        activity.setContentView(host, ViewGroup.LayoutParams((w * d).toInt(), (h * d).toInt()))
        host.addView(views.apply(activity, host))
        shadowOf(activity.mainLooper).idle()
        host.measure(View.MeasureSpec.makeMeasureSpec((w * d).toInt(), View.MeasureSpec.EXACTLY), View.MeasureSpec.makeMeasureSpec((h * d).toInt(), View.MeasureSpec.EXACTLY))
        host.layout(0, 0, (w * d).toInt(), (h * d).toInt())
        shadowOf(activity.mainLooper).idle()
        val bitmap = Bitmap.createBitmap(host.width, host.height, Bitmap.Config.ARGB_8888)
        host.draw(Canvas(bitmap))
        File("build/shots").mkdirs()
        File("build/shots/$name.png").outputStream().use { bitmap.compress(Bitmap.CompressFormat.PNG, 100, it) }
        val texts = mutableListOf<String>()
        fun walk(v: View) { if (v is TextView) texts += v.text.toString(); if (v is ViewGroup) for (i in 0 until v.childCount) walk(v.getChildAt(i)) }
        walk(host)
        return texts
    }

    @Test @Config(qualifiers = "w411dp-h891dp-xhdpi")
    fun light() {
        val texts = shot("widget-light", 360, 520)
        assertTrue("$texts", texts.containsAll(listOf("Quick", "Evening", "Plugs", "Ceiling light", "45%")))
    }

    @Test @Config(qualifiers = "w411dp-h891dp-night-xhdpi")
    fun dark() { shot("widget-dark", 360, 520) }

    @Test @Config(qualifiers = "w411dp-h891dp-xhdpi")
    fun narrow() { shot("widget-narrow", 180, 420) }

    @Test @Config(qualifiers = "w800dp-h1280dp-xhdpi")
    fun wideWithEveryStyle() {
        val tiles = TileSize.entries.flatMap { z -> TileStyle.entries.map { Tile("$z$it", "ceiling", size = z, style = it) } }
        shot("widget-styles", 520, 760, Layout(listOf(Group("a", "Every style", tiles = tiles), Group("b", "Shut", collapsed = true), Group("c", "Empty"))))
    }

    @Test @Config(qualifiers = "w411dp-h891dp-xhdpi")
    fun nothingYet() { assertTrue("No groups yet" in shot("widget-empty", 360, 200, Layout())) }
}
