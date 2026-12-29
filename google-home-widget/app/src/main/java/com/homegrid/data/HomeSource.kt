package com.homegrid.data

import android.content.Context
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.update
import kotlinx.serialization.builtins.ListSerializer
import kotlinx.serialization.json.Json

/** Where devices come from. Step 2 adds an implementation on top of the Google Home APIs. */
interface HomeSource {
    val devices: StateFlow<List<Device>>
    suspend fun setOn(id: String, on: Boolean)
    suspend fun setLevel(id: String, level: Int)
    suspend fun run(automationId: String)
}

/** Made-up home. Nothing here talks to a real device. */
class DemoHome(context: Context, private val now: () -> Long = System::currentTimeMillis) : HomeSource {
    private val prefs = context.getSharedPreferences("demo_home", Context.MODE_PRIVATE)
    private val json = Json { ignoreUnknownKeys = true }
    private val serializer = ListSerializer(Device.serializer())
    private val state = MutableStateFlow(
        prefs.getString("devices", null)?.let { runCatching { json.decodeFromString(serializer, it) }.getOrNull() } ?: DEMO_DEVICES
    )
    override val devices: StateFlow<List<Device>> = state

    override suspend fun setOn(id: String, on: Boolean) = edit(id) { it.copy(on = on) }

    override suspend fun setLevel(id: String, level: Int) = edit(id) {
        val l = level.coerceIn(0, 100)
        // Keep the last brightness when the light goes off, so it comes back the same.
        if (l == 0) it.copy(on = false) else it.copy(on = true, level = l)
    }

    override suspend fun run(automationId: String) = change { all ->
        all.map { d ->
            when {
                d.id == automationId -> d.copy(lastRun = now())
                automationId == "good_night" && d.kind != Kind.AUTOMATION -> d.copy(on = false)
                automationId == "movie_time" && d.id == "tv_strip" -> d.copy(on = true, level = 30)
                automationId == "movie_time" && d.id == "ceiling" -> d.copy(on = false)
                automationId == "good_morning" && d.id in setOf("ceiling", "coffee") -> d.copy(on = true)
                else -> d
            }
        }
    }

    private fun edit(id: String, f: (Device) -> Device) = change { all -> all.map { if (it.id == id) f(it) else it } }

    private fun change(f: (List<Device>) -> List<Device>) {
        state.update(f)
        prefs.edit().putString("devices", json.encodeToString(serializer, state.value)).apply()
    }
}

val DEMO_DEVICES = listOf(
    Device("ceiling", "Ceiling light", Kind.LIGHT, "ceiling", on = true, level = 80),
    Device("desk", "Desk lamp", Kind.LIGHT, "bulb", on = true, level = 45),
    Device("tv_strip", "TV strip", Kind.LIGHT, "strip", level = 60),
    Device("bedside", "Bedside lamp", Kind.LIGHT, "bulb", level = 25),
    Device("porch", "Porch light", Kind.LIGHT, "bulb"),
    Device("coffee", "Coffee maker", Kind.PLUG, "coffee"),
    Device("tv", "TV plug", Kind.PLUG, "tv", on = true),
    Device("fan", "Fan", Kind.PLUG, "fan"),
    Device("good_morning", "Good morning", Kind.AUTOMATION, "sun"),
    Device("movie_time", "Movie time", Kind.AUTOMATION, "movie"),
    Device("good_night", "Good night", Kind.AUTOMATION, "moon"),
)

/** The first layout of a new widget. It shows each tile style once. */
fun demoLayout() = Layout(
    listOf(
        Group("g_quick", "Quick", tiles = listOf(
            Tile("t_night", "good_night", tap = TapAction.RUN),
            Tile("t_movie", "movie_time", tap = TapAction.RUN),
        )),
        Group("g_evening", "Evening", tiles = listOf(
            Tile("t_ceiling", "ceiling", size = TileSize.FULL, style = TileStyle.BAR),
            Tile("t_desk", "desk", style = TileStyle.VALUE, tap = TapAction.STEP),
            Tile("t_strip", "tv_strip", accent = Accent.CORAL),
        )),
        Group("g_plugs", "Plugs", tiles = listOf(
            Tile("t_tv", "tv", size = TileSize.SMALL),
            Tile("t_coffee", "coffee", size = TileSize.SMALL),
            Tile("t_fan", "fan", size = TileSize.SMALL),
            Tile("t_porch", "porch", size = TileSize.SMALL),
        )),
    )
)
