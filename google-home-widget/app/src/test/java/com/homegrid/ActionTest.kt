package com.homegrid

import android.app.Application
import androidx.test.core.app.ApplicationProvider
import com.homegrid.data.*
import com.homegrid.widget.Op
import com.homegrid.widget.perform
import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner

@RunWith(RobolectricTestRunner::class)
class ActionTest {
    private val context = ApplicationProvider.getApplicationContext<Application>()
    private val home = DemoHome(context) { 1000L }
    private val store = LayoutStore(context)
    private fun device(id: String) = home.devices.value.first { it.id == id }
    private fun op(op: Op, target: String, widget: Int = 7) = runBlocking { perform(home, store, widget, op, target) }

    @Test fun tapFollowsTheTile() {
        op(Op.TAP, "t_tv"); assertFalse(device("tv").on)
        op(Op.TAP, "t_desk"); assertEquals(50, device("desk").level)
        op(Op.TAP, "gone")
    }

    @Test fun automationRuns() {
        op(Op.TAP, "t_night")
        assertEquals(1000L, device("good_night").lastRun)
        assertTrue(home.devices.value.none { it.on })
    }

    @Test fun dimmerStopsAtBothEnds() {
        repeat(5) { op(Op.BRIGHTER, "t_ceiling") }; assertEquals(100, device("ceiling").level)
        repeat(12) { op(Op.DIMMER, "t_ceiling") }; assertFalse(device("ceiling").on)
        op(Op.BRIGHTER, "t_ceiling"); assertEquals(true to 10, device("ceiling").let { it.on to it.level })
    }

    @Test fun groupOffLeavesOtherGroups() {
        op(Op.GROUP_OFF, "g_evening")
        assertFalse(device("ceiling").on); assertFalse(device("desk").on); assertTrue(device("tv").on)
    }

    @Test fun widgetsKeepTheirOwnLayoutAndBothSurviveARestart() {
        op(Op.COLLAPSE, "g_plugs", widget = 7); op(Op.TAP, "t_tv")
        val again = LayoutStore(context).layouts.value
        assertTrue(again.layoutFor("w7").groups.last().collapsed)
        assertFalse(again.layoutFor("w8").groups.last().collapsed)
        assertFalse(DemoHome(context).devices.value.first { it.id == "tv" }.on)
    }
}
