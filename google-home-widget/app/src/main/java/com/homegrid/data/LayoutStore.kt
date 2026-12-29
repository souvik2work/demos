package com.homegrid.data

import android.content.Context
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.update
import kotlinx.serialization.builtins.MapSerializer
import kotlinx.serialization.builtins.serializer
import kotlinx.serialization.json.Json

/** One layout per placed widget, plus [DEFAULT], which a new widget shows until it is edited. */
class LayoutStore(context: Context) {
    private val prefs = context.getSharedPreferences("layouts", Context.MODE_PRIVATE)
    private val json = Json { ignoreUnknownKeys = true }
    private val serializer = MapSerializer(String.serializer(), Layout.serializer())
    private val state = MutableStateFlow(
        prefs.getString("all", null)?.let { runCatching { json.decodeFromString(serializer, it) }.getOrNull() }
            ?: mapOf(DEFAULT to demoLayout())
    )
    val layouts: StateFlow<Map<String, Layout>> = state

    fun edit(key: String, f: (Layout) -> Layout) = change { it + (key to f(it.layoutFor(key))) }

    fun remove(key: String) = change { it - key }

    private fun change(f: (Map<String, Layout>) -> Map<String, Layout>) {
        state.update(f)
        prefs.edit().putString("all", json.encodeToString(serializer, state.value)).apply()
    }

    companion object {
        const val DEFAULT = "default"
        fun keyFor(appWidgetId: Int) = "w$appWidgetId"
    }
}

fun Map<String, Layout>.layoutFor(key: String): Layout = this[key] ?: this[LayoutStore.DEFAULT] ?: Layout()
