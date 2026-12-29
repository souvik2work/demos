package com.homegrid.ui

import android.app.Activity
import android.appwidget.AppWidgetManager
import android.content.ComponentName
import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.glance.appwidget.updateAll
import com.homegrid.data.LayoutStore
import com.homegrid.data.layoutFor
import com.homegrid.homeGrid
import com.homegrid.widget.HomeWidget
import com.homegrid.widget.HomeWidgetReceiver

/** Opened from the launcher, from "Edit" in a widget, and as the widget's settings. */
class EditorActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        val opened = intent.getIntExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, AppWidgetManager.INVALID_APPWIDGET_ID)
        val isWidget = opened != AppWidgetManager.INVALID_APPWIDGET_ID
        // Android keeps a new widget only if its settings screen ends with OK.
        if (isWidget) setResult(Activity.RESULT_OK, Intent().putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, opened))
        val placed = AppWidgetManager.getInstance(this)
            .getAppWidgetIds(ComponentName(this, HomeWidgetReceiver::class.java)).toList()
        val ids = (placed + listOfNotNull(opened.takeIf { isWidget })).distinct().sorted()

        setContent {
            val layouts by homeGrid.layouts.layouts.collectAsState()
            val devices by homeGrid.home.devices.collectAsState()
            var key by rememberSaveable {
                mutableStateOf(if (isWidget) LayoutStore.keyFor(opened) else ids.firstOrNull()?.let(LayoutStore::keyFor) ?: LayoutStore.DEFAULT)
            }
            LaunchedEffect(layouts) { HomeWidget().updateAll(applicationContext) }
            val targets = remember {
                ids.mapIndexed { i, id -> LayoutStore.keyFor(id) to "Widget ${i + 1}" } + (LayoutStore.DEFAULT to "New widgets")
            }
            EditorTheme {
                EditorScreen(
                    targets = targets, selected = key, onSelect = { key = it },
                    layout = layouts.layoutFor(key), devices = devices,
                    onEdit = { f -> homeGrid.layouts.edit(key, f) },
                    onDone = ::finish,
                )
            }
        }
    }
}
