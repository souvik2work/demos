@file:OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)

package com.homegrid.ui

import android.text.format.DateFormat
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.homegrid.*
import com.homegrid.R
import com.homegrid.data.*
import java.util.Date

@Composable
fun EditorTheme(content: @Composable () -> Unit) {
    val dark = isSystemInDarkTheme()
    val scheme = if (dark) darkColorScheme(
        primary = Color(0xFF8FD5B5), onPrimary = Color(0xFF00382A), secondaryContainer = Color(0xFF27483C), onSecondaryContainer = Color(0xFFCDEBDD),
        background = Color(Neutral.ground.second), surface = Color(Neutral.ground.second), onBackground = Color(Neutral.ink.second), onSurface = Color(Neutral.ink.second),
        onSurfaceVariant = Color(Neutral.soft.second), surfaceContainerLow = Color(0xFF1B2022), surfaceContainerHigh = Color(0xFF262C2E),
    ) else lightColorScheme(
        primary = Color(0xFF17614A), onPrimary = Color.White, secondaryContainer = Color(0xFFCDE8DB), onSecondaryContainer = Color(0xFF0B3325),
        background = Color(Neutral.ground.first), surface = Color(Neutral.ground.first), onBackground = Color(Neutral.ink.first), onSurface = Color(Neutral.ink.first),
        onSurfaceVariant = Color(Neutral.soft.first), surfaceContainerLow = Color(0xFFF8FAF9), surfaceContainerHigh = Color(0xFFFFFFFF),
    )
    MaterialTheme(scheme) { Surface(color = scheme.background, content = content) }
}

@Composable
fun EditorScreen(
    targets: List<Pair<String, String>>,
    selected: String,
    onSelect: (String) -> Unit,
    layout: Layout,
    devices: List<Device>,
    onEdit: ((Layout) -> Layout) -> Unit,
    onDone: () -> Unit,
) {
    var tileId by rememberSaveable { mutableStateOf<String?>(null) }
    var addTo by rememberSaveable { mutableStateOf<String?>(null) }
    var groupId by rememberSaveable { mutableStateOf<String?>(null) }
    var naming by rememberSaveable { mutableStateOf(false) }
    val byId = devices.associateBy { it.id }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        topBar = {
            TopAppBar(
                title = { Text("Edit widget", fontWeight = FontWeight.Bold) },
                actions = { TextButton(onDone) { Text("Done") } },
            )
        },
    ) { pad ->
        LazyColumn(
            Modifier.fillMaxSize().padding(pad),
            contentPadding = PaddingValues(start = 16.dp, end = 16.dp, bottom = 32.dp),
        ) {
            item {
                Text("Demo devices. Not connected to your home yet.", color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = 14.sp)
                if (targets.size > 1) Row(Modifier.horizontalScroll(rememberScrollState()).padding(top = 8.dp), Arrangement.spacedBy(8.dp)) {
                    targets.forEach { (key, name) -> FilterChip(key == selected, { onSelect(key) }, { Text(name) }) }
                }
            }
            items(layout.groups, key = { it.id }) { group ->
                Column(Modifier.padding(top = 16.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(group.name, Modifier.weight(1f), fontSize = 18.sp, fontWeight = FontWeight.Bold, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        IconButton({ groupId = group.id }) { Glyph(R.drawable.ic_edit, "Edit group ${group.name}") }
                        IconButton({ addTo = group.id }) { Glyph(R.drawable.ic_add, "Add tiles to ${group.name}") }
                    }
                    val tiles = group.tiles.filter { it.deviceId in byId }
                    if (tiles.isEmpty()) TextButton({ addTo = group.id }) { Text("Add tiles") }
                    packRows(tiles, 4).forEach { row ->
                        Row(Modifier.fillMaxWidth()) {
                            row.forEach { t ->
                                TileFace(t, byId.getValue(t.deviceId), Modifier.weight(t.size.spanIn(4).toFloat())) { tileId = t.id }
                            }
                            val free = 4 - row.sumOf { it.size.spanIn(4) }
                            if (free > 0) Spacer(Modifier.weight(free.toFloat()))
                        }
                    }
                }
            }
            item {
                OutlinedButton({ naming = true }, Modifier.fillMaxWidth().padding(top = 24.dp)) { Text("Add group") }
            }
        }
    }

    if (naming) GroupDialog(
        null, first = true, last = true, onMove = {}, onDelete = {},
        onSave = { name -> onEdit { it.addGroup(name) } }, onClose = { naming = false },
    )
    layout.groups.find { it.id == groupId }?.let { g ->
        GroupDialog(
            g, first = layout.groups.first().id == g.id, last = layout.groups.last().id == g.id,
            onMove = { by -> onEdit { it.moveGroup(g.id, by) } },
            onDelete = { onEdit { it.removeGroup(g.id) } },
            onSave = { name -> onEdit { l -> l.editGroup(g.id) { it.copy(name = name) } } },
            onClose = { groupId = null },
        )
    }
    layout.groups.find { it.id == addTo }?.let { g ->
        ModalBottomSheet({ addTo = null }, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
            AddTiles(g, devices, onEdit)
        }
    }
    val tile = tileId?.let(layout::findTile)
    val device = tile?.let { byId[it.deviceId] }
    if (tile != null && device != null) {
        ModalBottomSheet({ tileId = null }, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
            TileEditor(tile, device, layout, onEdit) { tileId = null }
        }
    }
}

@Composable
private fun Glyph(icon: Int, label: String?, tint: Color = LocalContentColor.current, size: Int = 24) =
    Icon(painterResource(icon), label, Modifier.size(size.dp), tint)

/** The widget's tile, drawn with the same look. */
@Composable
fun TileFace(tile: Tile, device: Device, modifier: Modifier = Modifier, onClick: (() -> Unit)? = null) {
    val context = LocalContext.current
    val dark = isSystemInDarkTheme()
    val look = tileLook(tile, device) { DateFormat.getTimeFormat(context).format(Date(it)) }
    val tone = if (dark) look.tones.night else look.tones.day
    fun pick(p: Pair<Long, Long>) = Color(if (dark) p.second else p.first)
    val ink = if (look.on) Color(tone.ink) else pick(Neutral.ink)
    val soft = if (look.on) Color(tone.ink) else pick(Neutral.soft)
    val bar = tile.style == TileStyle.BAR && look.level != null
    val ground = if (!look.on) pick(Neutral.tile) else Color(if (bar) tone.pale else tone.fill)
    Box(
        modifier.height(80.dp).padding(3.dp).clip(RoundedCornerShape(18.dp)).background(ground)
            .let { if (onClick != null) it.clickable(onClickLabel = "Edit", role = Role.Button, onClick = onClick) else it }
            .semantics(mergeDescendants = true) { if (tile.style == TileStyle.ICON) contentDescription = look.name },
        Alignment.CenterStart,
    ) {
        if (bar && look.on) Box(Modifier.fillMaxHeight().fillMaxWidth(look.level!! / 100f).background(Color(tone.fill)))
        @Composable fun line(text: String, color: Color, size: Int, weight: FontWeight = FontWeight.Normal) =
            Text(text, color = color, fontSize = size.sp, lineHeight = (size * 1.2f).sp, fontWeight = weight, maxLines = 1, overflow = TextOverflow.Ellipsis)
        if (tile.style == TileStyle.ICON) {
            Box(Modifier.fillMaxSize(), Alignment.Center) { Glyph(look.icon, null, ink, 32) }
        } else if (tile.size == TileSize.SMALL) {
            Column(Modifier.fillMaxSize().padding(horizontal = 4.dp), Arrangement.Center, Alignment.CenterHorizontally) {
                if (tile.style == TileStyle.VALUE) {
                    line(look.value, ink, if (look.value.length > 4) 15 else 20, FontWeight.Bold); line(look.name, soft, 11)
                } else {
                    Glyph(look.icon, null, ink, 22); line(look.name, ink, 11, FontWeight.Medium); line(look.value, soft, 11)
                }
            }
        } else Row(Modifier.fillMaxSize().padding(horizontal = 12.dp), Arrangement.spacedBy(10.dp), Alignment.CenterVertically) {
            Glyph(look.icon, null, ink, 24)
            Column(Modifier.weight(1f)) {
                if (tile.style == TileStyle.VALUE) {
                    line(look.value, ink, 22, FontWeight.Bold); line(look.name, soft, 12)
                } else {
                    line(look.name, ink, 14, FontWeight.Bold); line(look.state, soft, 12)
                }
            }
            if (tile.size == TileSize.FULL && look.level != null) {
                Glyph(R.drawable.ic_remove, null, ink, 22); Spacer(Modifier.width(4.dp)); Glyph(R.drawable.ic_add, null, ink, 22)
            }
        }
    }
}

@Composable
private fun Section(title: String, content: @Composable () -> Unit) {
    Text(title, Modifier.padding(top = 16.dp, bottom = 4.dp), fontSize = 14.sp, fontWeight = FontWeight.Bold)
    content()
}

@Composable
private fun <T> Choices(options: List<T>, selected: T, label: (T) -> String, onPick: (T) -> Unit) =
    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        options.forEach { FilterChip(it == selected, { onPick(it) }, { Text(label(it)) }) }
    }

@Composable
fun TileEditor(tile: Tile, device: Device, layout: Layout, onEdit: ((Layout) -> Layout) -> Unit, onClose: () -> Unit) {
    val edit = { f: (Tile) -> Tile -> onEdit { it.editTile(tile.id, f) } }
    val group = layout.groupOf(tile.id) ?: return
    val at = group.tiles.indexOfFirst { it.id == tile.id }
    Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp).padding(bottom = 24.dp)) {
        TileFace(tile, device, Modifier.fillMaxWidth(when (tile.size) { TileSize.SMALL -> 0.25f; TileSize.MEDIUM -> 0.5f; TileSize.FULL -> 1f }))

        Section("Shows") { Choices(stylesFor(device), tile.style, { it.label }) { s -> edit { it.copy(style = s) } } }
        Section("Size") { Choices(TileSize.entries, tile.size, { it.label }) { s -> edit { it.copy(size = s) } } }
        Section("Tap does") { Choices(tapsFor(device), tile.tap, { it.label }) { a -> edit { it.copy(tap = a) } } }

        Section("Name") {
            var name by rememberSaveable(tile.id) { mutableStateOf(tile.label.orEmpty()) }
            OutlinedTextField(
                name, { name = it; edit { t -> t.copy(label = it.trim().ifEmpty { null }) } },
                Modifier.fillMaxWidth(), placeholder = { Text(device.name) }, singleLine = true,
            )
        }
        Section("Colour when on") {
            val dark = isSystemInDarkTheme()
            FlowRow(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                Accent.entries.forEach { a ->
                    val tones = tileLook(tile.copy(accent = a), device) { "" }.tones
                    val tone = if (dark) tones.night else tones.day
                    val on = tile.accent == a
                    Box(
                        Modifier.size(48.dp).selectable(on, role = Role.RadioButton) { edit { it.copy(accent = a) } }
                            .semantics { contentDescription = a.label },
                        Alignment.Center,
                    ) {
                        Box(
                            Modifier.size(36.dp).clip(CircleShape).background(Color(tone.fill))
                                .border(if (on) 2.dp else 0.dp, if (on) MaterialTheme.colorScheme.onSurface else Color.Transparent, CircleShape),
                            Alignment.Center,
                        ) { if (a == Accent.AUTO) Text("A", color = Color(tone.ink), fontWeight = FontWeight.Bold) }
                    }
                }
            }
        }
        Section("Icon") {
            FlowRow {
                ICONS.forEach { (key, icon) ->
                    val on = (tile.icon ?: device.icon) == key
                    Box(
                        Modifier.size(48.dp).clip(CircleShape)
                            .background(if (on) MaterialTheme.colorScheme.secondaryContainer else Color.Transparent)
                            .selectable(on, role = Role.RadioButton) { edit { it.copy(icon = key) } },
                        Alignment.Center,
                    ) { Glyph(icon, key) }
                }
            }
        }
        if (layout.groups.size > 1) Section("Group") {
            Choices(layout.groups, group, { it.name }) { g -> onEdit { it.moveTileToGroup(tile.id, g.id) } }
        }
        Row(Modifier.fillMaxWidth().padding(top = 16.dp), verticalAlignment = Alignment.CenterVertically) {
            IconButton({ onEdit { it.moveTile(tile.id, -1) } }, enabled = at > 0) { Glyph(R.drawable.ic_back, "Move earlier") }
            IconButton({ onEdit { it.moveTile(tile.id, 1) } }, enabled = at < group.tiles.lastIndex) { Glyph(R.drawable.ic_forward, "Move later") }
            Spacer(Modifier.weight(1f))
            TextButton({ onEdit { it.removeTile(tile.id) }; onClose() }) { Text("Remove tile", color = MaterialTheme.colorScheme.error) }
        }
    }
}

@Composable
private fun AddTiles(group: Group, devices: List<Device>, onEdit: ((Layout) -> Layout) -> Unit) {
    LazyColumn(Modifier.fillMaxWidth().padding(horizontal = 20.dp), contentPadding = PaddingValues(bottom = 24.dp)) {
        item { Text("Add to ${group.name}", fontSize = 18.sp, fontWeight = FontWeight.Bold) }
        Kind.entries.forEach { kind ->
            item { Text(kind.label, Modifier.padding(top = 16.dp), color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = 14.sp) }
            items(devices.filter { it.kind == kind }, key = { it.id }) { d ->
                val inGroup = group.tiles.any { it.deviceId == d.id }
                Row(
                    Modifier.fillMaxWidth().heightIn(min = 52.dp).toggleable(inGroup, role = Role.Checkbox) { add ->
                        onEdit { l -> l.editGroup(group.id) { g -> g.copy(tiles = if (add) g.tiles + newTile(d) else g.tiles.filter { it.deviceId != d.id }) } }
                    },
                    Arrangement.spacedBy(14.dp), Alignment.CenterVertically,
                ) {
                    Glyph(ICONS[d.icon] ?: R.drawable.ic_home, null)
                    Text(d.name, Modifier.weight(1f), fontSize = 16.sp)
                    Checkbox(inGroup, null)
                }
            }
        }
    }
}

@Composable
private fun GroupDialog(
    group: Group?, first: Boolean, last: Boolean,
    onMove: (Int) -> Unit, onDelete: () -> Unit, onSave: (String) -> Unit, onClose: () -> Unit,
) = BasicAlertDialog(onClose) {
    Surface(shape = RoundedCornerShape(28.dp), color = MaterialTheme.colorScheme.surfaceContainerHigh) {
        GroupForm(group, first, last, onMove, onDelete, onSave, onClose)
    }
}

@Composable
fun GroupForm(
    group: Group?, first: Boolean, last: Boolean,
    onMove: (Int) -> Unit, onDelete: () -> Unit, onSave: (String) -> Unit, onClose: () -> Unit,
) {
    var name by rememberSaveable { mutableStateOf(group?.name.orEmpty()) }
    Column(Modifier.padding(24.dp)) {
        Text(if (group == null) "Add group" else "Edit group", fontSize = 20.sp, fontWeight = FontWeight.Bold)
        OutlinedTextField(name, { name = it }, Modifier.fillMaxWidth().padding(top = 16.dp), label = { Text("Name") }, singleLine = true)
        if (group != null) Row(Modifier.fillMaxWidth().padding(top = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            IconButton({ onMove(-1) }, enabled = !first) { Glyph(R.drawable.ic_up, "Move group up") }
            IconButton({ onMove(1) }, enabled = !last) { Glyph(R.drawable.ic_down, "Move group down") }
            Spacer(Modifier.weight(1f))
            TextButton({ onDelete(); onClose() }) { Text("Delete group", color = MaterialTheme.colorScheme.error) }
        }
        Row(Modifier.fillMaxWidth().padding(top = 16.dp), Arrangement.End) {
            TextButton(onClose) { Text("Cancel") }
            TextButton({ onSave(name.trim()); onClose() }, enabled = name.isNotBlank()) { Text(if (group == null) "Add" else "Save") }
        }
    }
}
