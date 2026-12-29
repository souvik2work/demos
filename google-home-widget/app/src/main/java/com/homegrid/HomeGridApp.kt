package com.homegrid

import android.app.Application
import android.content.Context
import com.homegrid.data.DemoHome
import com.homegrid.data.HomeSource
import com.homegrid.data.LayoutStore

class HomeGridApp : Application() {
    val home: HomeSource by lazy { DemoHome(this) }
    val layouts: LayoutStore by lazy { LayoutStore(this) }
}

val Context.homeGrid: HomeGridApp get() = applicationContext as HomeGridApp
