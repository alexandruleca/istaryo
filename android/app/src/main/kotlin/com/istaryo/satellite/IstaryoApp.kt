package com.istaryo.satellite

import android.app.Application
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter

/** Firebase must be ready before FCM wakes the app for a message (ADR 0513). */
class IstaryoApp : Application() {
    /** The only one: what an entry covers ends for the whole app when the person leaves it (ADR 0623). */
    internal val pin by lazy { AppPin.of(this) }

    /** The lights of the Google home the person connected, if any (ADR 0645). */
    internal val lights by lazy { Lights.of(this) }

    /** Notifications whose text stays off the lock screen: what needs the person, and reminders (ADR 0694). */
    internal val needs by lazy { Notices(ChannelShade(this, Push.NEEDS, "Needs you")) }
    internal val reminders by lazy { Notices(ChannelShade(this, Alarms.CHANNEL, "Reminders")) }

    /** What Echo's windows over other apps were about, while the PIN counts (ADR 0668). */
    internal val echoTalk by lazy { EchoTalk(shows = { pin.openForEcho() }, pause = { pin.minutes * 60_000L }) }

    /** Whether Ranyar's page shows with no lock over it. The PIN may count for nothing by then (ADR 0693). */
    internal var pageOpen = false

    /** The model that answers Chat here while no laptop is reachable, if the person downloaded it (ADR 0646). */
    internal val model by lazy { LocalModel(this) }

    /** Echo's own voices, if the person downloaded them (ADR 0653). */
    internal val voices by lazy { Voices(this) }

    /** The optional part of this name, for the worker that fetches it. */
    internal fun download(name: String?): OptionalDownload? = when (name) {
        "model" -> model.files
        "voices" -> voices.files
        else -> null
    }

    /** Android asks for memory back: the model and the voices hold the most of it. */
    override fun onTrimMemory(level: Int) {
        super.onTrimMemory(level)
        @Suppress("DEPRECATION") // Android 14 and later send only the levels from UI_HIDDEN on.
        if (level >= TRIM_MEMORY_RUNNING_LOW) Satellite.background.execute { model.close(); voices.close() }
    }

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
        // Android says so when the person comes back past the lock screen; behind it nothing asks the PIN's cover.
        registerReceiver(object : BroadcastReceiver() {
            override fun onReceive(context: Context, intent: Intent) {
                pin.locked()
                echoTalk.clear()
            }
        }, IntentFilter(Intent.ACTION_USER_PRESENT))
    }
}

internal val Context.app get() = applicationContext as IstaryoApp
