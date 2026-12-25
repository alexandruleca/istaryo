package com.istaryo.satellite

import android.app.Application

/** Firebase must be ready before FCM wakes the app for a message (ADR 0513). */
class IstaryoApp : Application() {
    /** The only one: what an entry covers ends for the whole app when the person leaves it (ADR 0623). */
    internal val pin by lazy { AppPin.of(this) }

    override fun onCreate() {
        super.onCreate()
        Push.startFirebase(this)
        OnScreen { pin.leave() }.watch(this)
    }
}
