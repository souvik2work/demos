package com.homegrid

import com.homegrid.data.Accent
import com.homegrid.data.Device
import com.homegrid.data.Kind
import com.homegrid.data.TapAction
import com.homegrid.data.Tile
import com.homegrid.data.TileSize

val ICONS: Map<String, Int> = linkedMapOf(
    "bulb" to R.drawable.ic_bulb, "ceiling" to R.drawable.ic_ceiling, "strip" to R.drawable.ic_strip,
    "plug" to R.drawable.ic_plug, "tv" to R.drawable.ic_tv, "coffee" to R.drawable.ic_coffee,
    "fan" to R.drawable.ic_fan, "heater" to R.drawable.ic_heater, "bolt" to R.drawable.ic_bolt,
    "moon" to R.drawable.ic_moon, "sun" to R.drawable.ic_sun, "movie" to R.drawable.ic_movie,
    "home" to R.drawable.ic_home,
)

/** fill: tile that is on. pale: the empty part of a level bar. ink: text on both. */
data class Tone(val fill: Long, val pale: Long, val ink: Long)
data class Tones(val day: Tone, val night: Tone)

private val TONES = mapOf(
    Accent.AMBER to Tones(Tone(0xFFFFD46B, 0xFFFFF0CC, 0xFF3D2C00), Tone(0xFF735814, 0xFF3B3118, 0xFFFFEDC2)),
    Accent.GREEN to Tones(Tone(0xFFA8DDB8, 0xFFDAF1E0, 0xFF0C3319), Tone(0xFF27633B, 0xFF1B3826, 0xFFD2F2DC)),
    Accent.BLUE to Tones(Tone(0xFFA9CDF5, 0xFFDCEAFB, 0xFF0B2A4A), Tone(0xFF245684, 0xFF1B3348, 0xFFD6E8FC)),
    Accent.CORAL to Tones(Tone(0xFFFFB8A3, 0xFFFFE3DA, 0xFF4A1607), Tone(0xFF84402C, 0xFF43271F, 0xFFFFDDD2)),
    Accent.SLATE to Tones(Tone(0xFFC6CED6, 0xFFE4E9ED, 0xFF1E2932), Tone(0xFF4A5865, 0xFF2C353D, 0xFFE3EAF0)),
)

/** Neutral colours, as day to night. */
object Neutral {
    val ground = 0xFFEEF1F0 to 0xFF141819
    val tile = 0xFFFFFFFF to 0xFF262C2E
    val ink = 0xFF1B2022 to 0xFFE6EAEB
    val soft = 0xFF566064 to 0xFFA9B3B7
}

/** Everything a tile shows, worked out once for the widget and the editor. */
data class TileLook(
    val name: String,
    val state: String,
    val value: String,
    val icon: Int,
    val on: Boolean,
    val level: Int?,
    val tones: Tones,
)

fun tileLook(tile: Tile, device: Device, time: (Long) -> String): TileLook {
    val accent = if (tile.accent != Accent.AUTO) tile.accent else when (device.kind) {
        Kind.LIGHT -> Accent.AMBER
        Kind.PLUG -> Accent.GREEN
        Kind.AUTOMATION -> Accent.BLUE
    }
    val automation = device.kind == Kind.AUTOMATION
    val level = device.level?.let { if (device.on) it else 0 }
    val value = when {
        automation -> device.lastRun?.let(time) ?: "Run"
        device.on && level != null -> "$level%"
        else -> if (device.on) "On" else "Off"
    }
    val state = when {
        !automation -> value
        device.lastRun != null -> "Ran ${time(device.lastRun)}"
        else -> "Not run yet"
    }
    return TileLook(
        name = tile.label?.takeIf { it.isNotBlank() } ?: device.name,
        state = state, value = value,
        icon = ICONS[tile.icon] ?: ICONS[device.icon] ?: R.drawable.ic_home,
        on = device.on, level = level, tones = TONES.getValue(accent),
    )
}

/** Tiles in their order, broken into rows of [columns]. A tile never spans more than the row. */
fun packRows(tiles: List<Tile>, columns: Int): List<List<Tile>> {
    val rows = mutableListOf<MutableList<Tile>>()
    var free = 0
    for (t in tiles) {
        val span = t.size.spanIn(columns)
        if (span > free) { rows += mutableListOf<Tile>(); free = columns }
        rows.last() += t
        free -= span
    }
    return rows
}

fun TileSize.spanIn(columns: Int) = span.coerceAtMost(columns)

/** Even column counts, so medium tiles always pair up. */
fun columnsFor(widthDp: Float): Int = ((widthDp / 78f).toInt() / 2 * 2).coerceIn(2, 8)

val LEVEL_STEPS = listOf(25, 50, 75, 100)

/** Off, then up through the steps, then off again. */
fun nextStep(d: Device): Int = if (!d.on) LEVEL_STEPS.first() else LEVEL_STEPS.firstOrNull { it > (d.level ?: 100) } ?: 0

suspend fun com.homegrid.data.HomeSource.tap(tile: Tile) {
    val d = devices.value.find { it.id == tile.deviceId } ?: return
    when (tile.tap) {
        TapAction.TOGGLE -> setOn(d.id, !d.on)
        TapAction.STEP -> setLevel(d.id, nextStep(d))
        TapAction.RUN -> run(d.id)
        TapAction.NONE -> Unit
    }
}
