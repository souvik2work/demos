package com.homegrid.data

import kotlinx.serialization.Serializable
import java.util.UUID

enum class Kind(val label: String) { LIGHT("Lights"), PLUG("Plugs"), AUTOMATION("Automations") }

/** One controllable thing in the home. [level] is brightness in percent, null when it cannot dim. */
@Serializable
data class Device(
    val id: String,
    val name: String,
    val kind: Kind,
    val icon: String,
    val on: Boolean = false,
    val level: Int? = null,
    val lastRun: Long? = null,
)

enum class TileStyle(val label: String) {
    ICON("Icon only"), STATE("Icon + state"), VALUE("Big value"), BAR("Level bar")
}

/** [span] is how many grid columns the tile takes. FULL takes the whole row. */
enum class TileSize(val label: String, val span: Int) { SMALL("Small", 1), MEDIUM("Medium", 2), FULL("Full row", 99) }

enum class TapAction(val label: String) { TOGGLE("On / off"), STEP("Step brightness"), RUN("Run"), NONE("Nothing") }

enum class Accent(val label: String) { AUTO("Auto"), AMBER("Amber"), GREEN("Green"), BLUE("Blue"), CORAL("Coral"), SLATE("Slate") }

fun newId(): String = UUID.randomUUID().toString().take(8)

/** How one device is presented. The same device can have several tiles that look different. */
@Serializable
data class Tile(
    val id: String = newId(),
    val deviceId: String,
    val label: String? = null,
    val icon: String? = null,
    val accent: Accent = Accent.AUTO,
    val size: TileSize = TileSize.MEDIUM,
    val style: TileStyle = TileStyle.STATE,
    val tap: TapAction = TapAction.TOGGLE,
)

@Serializable
data class Group(
    val id: String = newId(),
    val name: String,
    val collapsed: Boolean = false,
    val tiles: List<Tile> = emptyList(),
)

@Serializable
data class Layout(val groups: List<Group> = emptyList())

fun stylesFor(d: Device): List<TileStyle> =
    if (d.level != null) TileStyle.entries else TileStyle.entries - TileStyle.BAR

fun tapsFor(d: Device): List<TapAction> = when {
    d.kind == Kind.AUTOMATION -> listOf(TapAction.RUN, TapAction.NONE)
    d.level != null -> listOf(TapAction.TOGGLE, TapAction.STEP, TapAction.NONE)
    else -> listOf(TapAction.TOGGLE, TapAction.NONE)
}

fun newTile(d: Device) = Tile(deviceId = d.id, tap = tapsFor(d).first())

// ---- Layout edits. Pure, so the editor and the tests share them. ----

private fun <T> List<T>.moved(index: Int, by: Int): List<T> {
    val to = index + by
    if (index !in indices || to !in indices) return this
    return toMutableList().apply { add(to, removeAt(index)) }
}

fun Layout.editGroup(id: String, f: (Group) -> Group) = copy(groups = groups.map { if (it.id == id) f(it) else it })
fun Layout.addGroup(name: String) = copy(groups = groups + Group(name = name))
fun Layout.removeGroup(id: String) = copy(groups = groups.filter { it.id != id })
fun Layout.moveGroup(id: String, by: Int) = copy(groups = groups.moved(groups.indexOfFirst { it.id == id }, by))

fun Layout.findTile(id: String): Tile? = groups.firstNotNullOfOrNull { g -> g.tiles.find { it.id == id } }
fun Layout.groupOf(tileId: String): Group? = groups.find { g -> g.tiles.any { it.id == tileId } }
fun Layout.editTile(id: String, f: (Tile) -> Tile) =
    copy(groups = groups.map { g -> g.copy(tiles = g.tiles.map { if (it.id == id) f(it) else it }) })
fun Layout.removeTile(id: String) = copy(groups = groups.map { g -> g.copy(tiles = g.tiles.filter { it.id != id }) })
fun Layout.moveTile(id: String, by: Int) =
    copy(groups = groups.map { g -> g.copy(tiles = g.tiles.moved(g.tiles.indexOfFirst { it.id == id }, by)) })

fun Layout.moveTileToGroup(id: String, groupId: String): Layout {
    val tile = findTile(id) ?: return this
    if (groups.none { it.id == groupId } || groupOf(id)?.id == groupId) return this
    return removeTile(id).editGroup(groupId) { it.copy(tiles = it.tiles + tile) }
}
