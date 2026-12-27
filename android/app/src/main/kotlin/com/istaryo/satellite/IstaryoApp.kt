package com.istaryo.satellite

import android.app.Application

/** Firebase must be ready before FCM wakes the app for a message (ADR 0513). */
class IstaryoApp : Application() {
    /** The only one: what an entry covers ends for the whole app when the person leaves it (ADR 0623). */
    internal val pin by lazy { AppPin.of(this) }

    /** The lights of the Google home the person connected, if any (ADR 0633). */
    internal val lights by lazy { Lights.of(this) }

    /** The floating button shows only while nothing of Ranyar does. */
    internal val screen = OnScreen(came = {
        OrbService.follow(ranyarShows = true)
        Orb.start(this)
    }) {
        pin.leave()
        OrbService.follow(ranyarShows = false)
    }

    override fun onCreate() {
        super.onCreate()
        Push.startFirebase(this)
        screen.watch(this)
    }
}
