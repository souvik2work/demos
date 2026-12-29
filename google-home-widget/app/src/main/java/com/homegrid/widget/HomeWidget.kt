package com.homegrid.widget

import android.content.Context
import android.content.Intent
import android.appwidget.AppWidgetManager
import android.text.format.DateFormat
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.glance.ColorFilter
import androidx.glance.GlanceId
import androidx.glance.GlanceModifier
import androidx.glance.Image
import androidx.glance.ImageProvider
import androidx.glance.LocalContext
import androidx.glance.LocalSize
import androidx.glance.action.ActionParameters
import androidx.glance.action.actionParametersOf
import androidx.glance.action.clickable
import androidx.glance.appwidget.GlanceAppWidget
import androidx.glance.appwidget.GlanceAppWidgetManager
import androidx.glance.appwidget.GlanceAppWidgetReceiver
import androidx.glance.appwidget.SizeMode
import androidx.glance.appwidget.action.ActionCallback
import androidx.glance.appwidget.action.actionRunCallback
import androidx.glance.appwidget.action.actionStartActivity
import androidx.glance.appwidget.appWidgetBackground
import androidx.glance.appwidget.cornerRadius
import androidx.glance.appwidget.lazy.LazyColumn
import androidx.glance.appwidget.lazy.items
import androidx.glance.appwidget.provideContent
import androidx.glance.appwidget.updateAll
import androidx.glance.background
import androidx.glance.color.ColorProvider
import androidx.glance.layout.Alignment
import androidx.glance.layout.Box
import androidx.glance.layout.Column
import androidx.glance.layout.Row
import androidx.glance.layout.Spacer
import androidx.glance.layout.fillMaxHeight
import androidx.glance.layout.fillMaxSize
import androidx.glance.layout.fillMaxWidth
import androidx.glance.layout.height
import androidx.glance.layout.padding
import androidx.glance.layout.size
import androidx.glance.layout.width
import androidx.glance.semantics.contentDescription
import androidx.glance.semantics.semantics
import androidx.glance.text.FontWeight
import androidx.glance.text.Text
import androidx.glance.text.TextStyle
import androidx.glance.unit.ColorProvider
import com.homegrid.Neutral
import com.homegrid.R
import com.homegrid.TileLook
import com.homegrid.columnsFor
import com.homegrid.data.Device
import com.homegrid.data.Group
import com.homegrid.data.HomeSource
import com.homegrid.data.Kind
import com.homegrid.data.Layout
import com.homegrid.data.LayoutStore
import com.homegrid.data.TapAction
import com.homegrid.data.Tile
import com.homegrid.data.TileSize
import com.homegrid.data.TileStyle
import com.homegrid.data.editGroup
import com.homegrid.data.findTile
import com.homegrid.data.layoutFor
import com.homegrid.homeGrid
import com.homegrid.packRows
import com.homegrid.spanIn
import com.homegrid.tap
import com.homegrid.tileLook
import com.homegrid.ui.EditorActivity
import java.util.Date

class HomeWidgetReceiver : GlanceAppWidgetReceiver() {
    override val glanceAppWidget: GlanceAppWidget = HomeWidget()

    override fun onDeleted(context: Context, appWidgetIds: IntArray) {
        super.onDeleted(context, appWidgetIds)
        appWidgetIds.forEach { context.homeGrid.layouts.remove(LayoutStore.keyFor(it)) }
    }
}

class HomeWidget : GlanceAppWidget() {
    override val sizeMode = SizeMode.Exact

    override suspend fun provideGlance(context: Context, id: GlanceId) {
        val app = context.homeGrid
        val widgetId = GlanceAppWidgetManager(context).getAppWidgetId(id)
        provideContent {
            // Collected, not read once: a running session is only recomposed, never started again.
            val layouts by app.layouts.layouts.collectAsState()
            val devices by app.home.devices.collectAsState()
            WidgetContent(widgetId, layouts.layoutFor(LayoutStore.keyFor(widgetId)), devices)
        }
    }
}

private fun both(c: Pair<Long, Long>): ColorProvider = ColorProvider(Color(c.first), Color(c.second))

private val EDGE = 10.dp
private val TILE_HEIGHT = 80.dp

private sealed interface Item {
    data class Header(val group: Group) : Item
    data class Tiles(val tiles: List<Tile>) : Item
    data class Empty(val text: String) : Item
    data object Edit : Item
}

@Composable
fun WidgetContent(widgetId: Int, layout: Layout, devices: List<Device>) {
    val byId = devices.associateBy { it.id }
    val inner = LocalSize.current.width - EDGE * 2
    val columns = columnsFor(inner.value)
    val items = buildList {
        for (g in layout.groups) {
            add(Item.Header(g))
            val tiles = g.tiles.filter { it.deviceId in byId }
            if (g.collapsed) continue
            if (tiles.isEmpty()) add(Item.Empty("No tiles in this group")) else packRows(tiles, columns).forEach { add(Item.Tiles(it)) }
        }
        if (layout.groups.isEmpty()) add(Item.Empty("No groups yet"))
        add(Item.Edit)
    }
    Box(GlanceModifier.fillMaxSize().appWidgetBackground().cornerRadius(24.dp).background(both(Neutral.ground)).padding(horizontal = EDGE, vertical = 6.dp)) {
        LazyColumn(GlanceModifier.fillMaxSize()) {
            items(items) { item ->
                when (item) {
                    is Item.Header -> Header(widgetId, item.group, byId)
                    is Item.Tiles -> Row(GlanceModifier.fillMaxWidth()) {
                        item.tiles.forEach { TileCell(widgetId, it, byId.getValue(it.deviceId), inner / columns * it.size.spanIn(columns)) }
                    }
                    is Item.Empty -> Text(item.text, GlanceModifier.padding(horizontal = 8.dp, vertical = 12.dp), TextStyle(both(Neutral.soft), 13.sp))
                    Item.Edit -> EditRow(widgetId)
                }
            }
        }
    }
}

@Composable
private fun Header(widgetId: Int, group: Group, byId: Map<String, Device>) {
    val controllable = group.tiles.mapNotNull { byId[it.deviceId] }.distinctBy { it.id }.filter { it.kind != Kind.AUTOMATION }
    val on = controllable.count { it.on }
    Row(GlanceModifier.fillMaxWidth().height(44.dp), verticalAlignment = Alignment.CenterVertically) {
        Row(
            GlanceModifier.defaultWeight().fillMaxHeight().padding(start = 6.dp)
                .clickable(widgetAction(widgetId, Op.COLLAPSE, group.id))
                .semantics { contentDescription = "${group.name}, ${if (group.collapsed) "show" else "hide"} tiles" },
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(group.name, style = TextStyle(both(Neutral.ink), 15.sp, FontWeight.Bold), maxLines = 1)
            if (on > 0) Text("  $on on", style = TextStyle(both(Neutral.soft), 13.sp), maxLines = 1)
            Glyph(if (group.collapsed) R.drawable.ic_more else R.drawable.ic_less, 20.dp, both(Neutral.soft))
        }
        if (on > 0) Box(
            GlanceModifier.size(44.dp).clickable(widgetAction(widgetId, Op.GROUP_OFF, group.id))
                .semantics { contentDescription = "Turn off all in ${group.name}" },
            Alignment.Center,
        ) { Glyph(R.drawable.ic_off, 20.dp, both(Neutral.ink)) }
    }
}

@Composable
private fun EditRow(widgetId: Int) {
    val open = Intent(LocalContext.current, EditorActivity::class.java)
        .putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, widgetId)
        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK)
    Row(
        GlanceModifier.fillMaxWidth().height(44.dp).clickable(actionStartActivity(open)),
        horizontalAlignment = Alignment.CenterHorizontally, verticalAlignment = Alignment.CenterVertically,
    ) {
        Glyph(R.drawable.ic_edit, 16.dp, both(Neutral.soft))
        Text("  Edit", style = TextStyle(both(Neutral.soft), 13.sp))
    }
}

@Composable
private fun Glyph(icon: Int, size: Dp, tint: ColorProvider) =
    Image(ImageProvider(icon), null, GlanceModifier.size(size), colorFilter = ColorFilter.tint(tint))

@Composable
private fun TileCell(widgetId: Int, tile: Tile, device: Device, width: Dp) {
    val context = LocalContext.current
    val look = tileLook(tile, device) { DateFormat.getTimeFormat(context).format(Date(it)) }
    val (day, night) = look.tones
    val fill = both(day.fill to night.fill)
    val pale = both(day.pale to night.pale)
    val ink = if (look.on) both(day.ink to night.ink) else both(Neutral.ink)
    val soft = if (look.on) ink else both(Neutral.soft)
    val bar = tile.style == TileStyle.BAR && look.level != null
    val ground = when {
        !look.on -> both(Neutral.tile)
        bar -> pale
        else -> fill
    }
    val face = width - 6.dp
    // Dimmer buttons need room beside the name, so a narrow widget has none.
    // Padding stands in for gaps: a Glance row takes 10 children at most, spacers included.
    Box(GlanceModifier.width(width).height(TILE_HEIGHT).padding(3.dp)) {
        Box(
            GlanceModifier.fillMaxSize().cornerRadius(18.dp).background(ground)
                .let { if (tile.tap == TapAction.NONE) it else it.clickable(widgetAction(widgetId, Op.TAP, tile.id)) }
                .semantics { contentDescription = "${look.name}, ${look.state}" },
            Alignment.CenterStart,
        ) {
            if (bar && look.on) Box(GlanceModifier.width(face * (look.level!! / 100f)).fillMaxHeight().background(fill)) {}
            if (tile.size == TileSize.SMALL) SmallFace(tile, look, ink, soft)
            else WideFace(widgetId, tile, look, ink, soft, dimmer = tile.size == TileSize.FULL && look.level != null && face >= 240.dp)
        }
    }
}

@Composable
private fun SmallFace(tile: Tile, look: TileLook, ink: ColorProvider, soft: ColorProvider) {
    Column(
        GlanceModifier.fillMaxSize().padding(horizontal = 4.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        when (tile.style) {
            TileStyle.ICON -> Glyph(look.icon, 30.dp, ink)
            TileStyle.VALUE -> {
                Text(look.value, style = TextStyle(ink, if (look.value.length > 4) 15.sp else 20.sp, FontWeight.Bold), maxLines = 1)
                Text(look.name, style = TextStyle(soft, 11.sp), maxLines = 1)
            }
            TileStyle.STATE, TileStyle.BAR -> {
                Glyph(look.icon, 22.dp, ink)
                Text(look.name, style = TextStyle(ink, 11.sp, FontWeight.Medium), maxLines = 1)
                Text(look.value, style = TextStyle(soft, 11.sp), maxLines = 1)
            }
        }
    }
}

@Composable
private fun WideFace(widgetId: Int, tile: Tile, look: TileLook, ink: ColorProvider, soft: ColorProvider, dimmer: Boolean) {
    if (tile.style == TileStyle.ICON) {
        Box(GlanceModifier.fillMaxSize(), Alignment.Center) { Glyph(look.icon, 34.dp, ink) }
        return
    }
    Row(GlanceModifier.fillMaxSize().padding(horizontal = 12.dp), verticalAlignment = Alignment.CenterVertically) {
        Glyph(look.icon, 24.dp, ink)
        Spacer(GlanceModifier.width(10.dp))
        Column(GlanceModifier.defaultWeight()) {
            if (tile.style == TileStyle.VALUE) {
                Text(look.value, style = TextStyle(ink, 22.sp, FontWeight.Bold), maxLines = 1)
                Text(look.name, style = TextStyle(soft, 12.sp), maxLines = 1)
            } else {
                Text(look.name, style = TextStyle(ink, 14.sp, FontWeight.Bold), maxLines = 1)
                Text(look.state, style = TextStyle(soft, 12.sp), maxLines = 1)
            }
        }
        if (dimmer) {
            StepButton(widgetId, tile, Op.DIMMER, R.drawable.ic_remove, "Dim ${look.name}", ink)
            StepButton(widgetId, tile, Op.BRIGHTER, R.drawable.ic_add, "Brighten ${look.name}", ink)
        }
    }
}

@Composable
private fun StepButton(widgetId: Int, tile: Tile, op: Op, icon: Int, label: String, ink: ColorProvider) =
    Box(GlanceModifier.size(44.dp).clickable(widgetAction(widgetId, op, tile.id)).semantics { contentDescription = label }, Alignment.Center) {
        Glyph(icon, 22.dp, ink)
    }

enum class Op { TAP, DIMMER, BRIGHTER, COLLAPSE, GROUP_OFF }

private val WIDGET = ActionParameters.Key<Int>("widget")
private val OP = ActionParameters.Key<String>("op")
private val TARGET = ActionParameters.Key<String>("target")

private fun widgetAction(widgetId: Int, op: Op, target: String) =
    actionRunCallback<WidgetAction>(actionParametersOf(WIDGET to widgetId, OP to op.name, TARGET to target))

class WidgetAction : ActionCallback {
    override suspend fun onAction(context: Context, glanceId: GlanceId, parameters: ActionParameters) {
        val app = context.homeGrid
        perform(app.home, app.layouts, parameters[WIDGET] ?: return, Op.valueOf(parameters[OP] ?: return), parameters[TARGET] ?: return)
        // The same device can stand in several widgets.
        HomeWidget().updateAll(context)
    }
}

suspend fun perform(home: HomeSource, store: LayoutStore, widgetId: Int, op: Op, target: String) {
    val key = LayoutStore.keyFor(widgetId)
    val layout = store.layouts.value.layoutFor(key)
    when (op) {
        Op.TAP -> layout.findTile(target)?.let { home.tap(it) }
        Op.DIMMER, Op.BRIGHTER -> {
            val d = home.devices.value.find { it.id == layout.findTile(target)?.deviceId } ?: return
            val level = if (d.on) d.level ?: return else 0
            home.setLevel(d.id, level + if (op == Op.BRIGHTER) 10 else -10)
        }
        Op.COLLAPSE -> store.edit(key) { l -> l.editGroup(target) { it.copy(collapsed = !it.collapsed) } }
        Op.GROUP_OFF -> {
            val ids = layout.groups.find { it.id == target }?.tiles.orEmpty().map { it.deviceId }.toSet()
            home.devices.value.filter { it.id in ids && it.on }.forEach { home.setOn(it.id, false) }
        }
    }
}
