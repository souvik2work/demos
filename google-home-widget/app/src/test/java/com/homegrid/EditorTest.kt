package com.homegrid

import android.graphics.Bitmap
import android.graphics.Canvas
import androidx.activity.ComponentActivity
import androidx.compose.runtime.*
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import com.homegrid.data.*
import com.homegrid.ui.EditorScreen
import com.homegrid.ui.EditorTheme
import com.homegrid.ui.GroupForm
import com.homegrid.ui.TileEditor
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.io.File

@RunWith(RobolectricTestRunner::class)
@Config(qualifiers = "w411dp-h891dp-xhdpi")
class EditorTest {
    @get:Rule val rule = createAndroidComposeRule<ComponentActivity>()
    private var layout by mutableStateOf(demoLayout())

    private fun screen() = rule.setContent {
        EditorTheme { EditorScreen(listOf("w1" to "Widget 1", "default" to "New widgets"), "w1", {}, layout, DEMO_DEVICES, { layout = it(layout) }, {}) }
    }

    private fun save(name: String) {
        rule.waitForIdle()
        val view = rule.activity.window.decorView
        val bitmap = Bitmap.createBitmap(view.width, view.height, Bitmap.Config.ARGB_8888)
        rule.runOnUiThread { view.draw(Canvas(bitmap)) }
        File("build/shots").mkdirs()
        File("build/shots/$name.png").outputStream().use { bitmap.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }

    @Test fun light() { screen(); save("editor-light") }

    @Test @Config(qualifiers = "w411dp-h891dp-night-xhdpi") fun dark() { screen(); save("editor-dark") }

    // Without its dialog: under Robolectric a text field inside any dialog never settles.
    @Test fun addsGroup() {
        var closed = false
        rule.setContent { EditorTheme { GroupForm(null, true, true, {}, {}, { layout = layout.addGroup(it) }, { closed = true }) } }
        rule.onNodeWithText("Add").assertIsNotEnabled()
        rule.onNode(hasSetTextAction()).performTextInput(" Bedroom ")
        rule.onNodeWithText("Add").performClick()
        assertEquals("Bedroom", layout.groups.last().name)
        assertTrue(closed)
    }

    @Test fun addsTilesToGroup() {
        layout = layout.addGroup("Bedroom")
        screen()
        rule.onNodeWithContentDescription("Add tiles to Bedroom").performScrollTo().performClick()
        rule.onNode(hasText("Bedside lamp") and isToggleable()).performClick()
        assertEquals("bedside", layout.groups.last().tiles.single().deviceId)
    }

    @Test fun tileSheetOpensFromTile() {
        screen()
        rule.onNodeWithText("Desk lamp").performClick()
        rule.onNodeWithText("Remove tile").performScrollTo().performClick()
        assertNull(layout.findTile("t_desk"))
    }

    @Test fun changesHowATileLooks() {
        rule.setContent { EditorTheme { layout.findTile("t_desk")?.let { TileEditor(it, DEMO_DEVICES[1], layout, { f -> layout = f(layout) }) {} } } }
        rule.onNodeWithText("Level bar").performClick()
        rule.onNodeWithText("Full row").performClick()
        rule.onNodeWithContentDescription("Coral").performScrollTo().performClick()
        rule.onNode(hasSetTextAction()).performScrollTo().performTextInput("Work light")
        val t = layout.findTile("t_desk")!!
        assertEquals(listOf(TileStyle.BAR, TileSize.FULL, Accent.CORAL, "Work light"), listOf(t.style, t.size, t.accent, t.label))
        save("editor-tile")
    }
}
