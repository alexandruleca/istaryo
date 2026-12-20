package com.istaryo.satellite

import android.app.Application

/** Firebase must be ready before FCM wakes the app for a message (ADR 0513). */
class IstaryoApp : Application() {
    override fun onCreate() {
        super.onCreate()
        Push.startFirebase(this)
    }
}
