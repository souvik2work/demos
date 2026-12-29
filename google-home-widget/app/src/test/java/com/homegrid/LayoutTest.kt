package com.homegrid

import com.homegrid.data.*
import org.junit.Assert.*
import org.junit.Test

class LayoutTest {
    private val s = TileSize.SMALL; private val m = TileSize.MEDIUM; private val f = TileSize.FULL
    private fun rows(columns: Int, vararg sizes: TileSize) =
        packRows(sizes.mapIndexed { i, z -> Tile("$i", "d", size = z) }, columns).map { r -> r.map { it.id }.joinToString("") }

    @Test fun packsInOrder() {
        assertEquals(listOf("01", "2", "345"), rows(4, m, m, f, s, s, m))
        assertEquals(listOf("0", "1"), rows(4, f, s))
        assertEquals(listOf("0", "12"), rows(2, m, s, s))
        assertEquals(emptyList<String>(), rows(4))
    }

    @Test fun columnsStayEvenAndBounded() {
        assertEquals(listOf(2, 2, 4, 6, 8, 8), listOf(100f, 200f, 330f, 500f, 640f, 1200f).map(::columnsFor))
    }

    @Test fun movesTilesAndGroups() {
        val l = demoLayout()
        assertEquals(listOf("t_movie", "t_night"), l.moveTile("t_night", 1).groups[0].tiles.map { it.id })
        assertEquals(l, l.moveTile("t_night", -1))
        assertEquals("g_plugs", l.moveTileToGroup("t_night", "g_plugs").groupOf("t_night")?.id)
        assertEquals(l, l.moveTileToGroup("t_night", "gone"))
        assertEquals(listOf("g_evening", "g_quick", "g_plugs"), l.moveGroup("g_quick", 1).groups.map { it.id })
        assertNull(l.removeTile("t_tv").findTile("t_tv"))
    }

    @Test fun brightnessSteps() {
        val d = Device("x", "X", Kind.LIGHT, "bulb", level = 45)
        assertEquals(25, nextStep(d))
        assertEquals(50, nextStep(d.copy(on = true)))
        assertEquals(0, nextStep(d.copy(on = true, level = 100)))
    }

    @Test fun lookFollowsStyleAndState() {
        val light = Device("x", "X", Kind.LIGHT, "bulb", on = true, level = 45)
        val look = tileLook(Tile(deviceId = "x", label = " "), light) { "18:30" }
        assertEquals("X" to "45%", look.name to look.value)
        assertEquals("Off", tileLook(Tile(deviceId = "x"), light.copy(on = false)) { "" }.value)
        val auto = Device("a", "A", Kind.AUTOMATION, "moon")
        assertEquals("Not run yet", tileLook(Tile(deviceId = "a"), auto) { "18:30" }.state)
        assertEquals("Ran 18:30", tileLook(Tile(deviceId = "a"), auto.copy(lastRun = 1)) { "18:30" }.state)
    }

    @Test fun textIsReadableOnEveryTile() {
        fun lum(c: Long) = listOf(16 to .2126, 8 to .7152, 0 to .0722).sumOf { (sh, w) ->
            val v = ((c shr sh) and 0xFF) / 255.0
            w * if (v <= .03928) v / 12.92 else Math.pow((v + .055) / 1.055, 2.4)
        }
        fun ratio(a: Long, b: Long): Double { val (x, y) = listOf(lum(a), lum(b)).sortedDescending(); return (x + .05) / (y + .05) }
        val d = Device("x", "X", Kind.LIGHT, "bulb")
        for (a in Accent.entries) {
            val t = tileLook(Tile(deviceId = "x", accent = a), d) { "" }.tones
            for (tone in listOf(t.day, t.night)) for (bg in listOf(tone.fill, tone.pale)) assertTrue("$a", ratio(tone.ink, bg) >= 4.5)
        }
        for (bg in listOf(Neutral.tile, Neutral.ground)) for (ink in listOf(Neutral.ink, Neutral.soft)) {
            assertTrue(ratio(ink.first, bg.first) >= 4.5); assertTrue(ratio(ink.second, bg.second) >= 4.5)
        }
    }
}
