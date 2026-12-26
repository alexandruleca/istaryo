package com.istaryo.satellite

import android.annotation.SuppressLint
import android.app.AppOpsManager
import android.content.Context
import android.content.Intent
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.util.Log
import java.util.UUID
import kotlin.math.cos
import kotlin.math.sin

/** What the floating button opens in Ranyar, after its PIN. [target] is the page's name for it (device.tsx). */
internal enum class QuickAction(val target: String?) {
    OPEN(null), ASK("page:ask"), TALK("page:talk"), RECORD("page:record"), AGENTS("page:agents"), NEEDS("page:needs");

    companion object {
        private const val ACTION = "quick"
        private const val KEY = "quick-key"

        // Any app can start MainActivity. Only this process knows the key, so none but the button can have Echo listen.
        private val key = UUID.randomUUID().toString()

        fun intent(context: Context, action: QuickAction) = Intent(context, MainActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK).putExtra(ACTION, action.name).putExtra(KEY, key)

        /** What the button asked for with [intent], which then asks no more. */
        fun take(intent: Intent): String? {
            val target = asked(intent.getStringExtra(ACTION), intent.getStringExtra(KEY))
            intent.removeExtra(ACTION)
            intent.removeExtra(KEY)
            return target
        }

        fun asked(action: String?, given: String?, expected: String = key): String? =
            if (given == expected) entries.find { it.name == action }?.target else null

        /** A quick action is for the visit it opened: it does not wait for the next one, as a notification's item does. */
        fun ends(target: String?) = target?.startsWith("page:") == true
    }
}

/** The part of the screen inside the bars and the cutout, in pixels. */
internal data class Area(val left: Int, val top: Int, val right: Int, val bottom: Int)

/** Where the button rests: at the [right] or the left edge, [down] of the way from the top (0) to the bottom (1).
 * A share of the height, so it stays on screen when the device is turned. */
internal data class OrbPlace(val right: Boolean = true, val down: Float = 0.6f) {
    /** The top left corner of a button of [size] pixels. */
    fun corner(area: Area, size: Int): Pair<Int, Int> =
        (if (right) area.right - size else area.left) to
            area.top + Math.round(down.coerceIn(0f, 1f) * (area.bottom - area.top - size).coerceAtLeast(0))

    companion object {
        /** The place nearest to where it was let go with its corner at [x], [y]. */
        fun dropped(x: Int, y: Int, area: Area, size: Int): OrbPlace {
            val room = area.bottom - area.top - size
            return OrbPlace(x + size / 2 >= (area.left + area.right) / 2,
                if (room <= 0) 0f else ((y - area.top).toFloat() / room).coerceIn(0f, 1f))
        }
    }
}

/** The ring around the button, as on the desktop (ADR 0135): its middle, and its four actions' middles from top to bottom,
 * fanned toward the free side. Near the top or the bottom the ring opens a little further in, where all of it fits. */
internal data class RingLayout(val x: Float, val y: Float, val actions: List<Pair<Float, Float>>) {
    companion object {
        const val RADIUS = 96f
        const val ACTION = 48f
        private val ANGLES = listOf(-54.0, -18.0, 18.0, 54.0)

        fun of(x: Float, y: Float, right: Boolean, area: Area, dp: Float): RingLayout {
            val reach = (RADIUS * sin(Math.toRadians(ANGLES.last())).toFloat() + ACTION / 2) * dp
            val low = area.top + reach
            val high = area.bottom - reach
            val middle = if (low > high) (low + high) / 2 else y.coerceIn(low, high)
            return RingLayout(x, middle, ANGLES.map {
                val angle = Math.toRadians(it)
                x + (if (right) -1 else 1) * RADIUS * dp * cos(angle).toFloat() to middle + RADIUS * dp * sin(angle).toFloat()
            })
        }
    }
}

/** Whether the person wants the floating button, where it rests, and what they have already looked at. */
@SuppressLint("UseKtx") // The app does not depend on core-ktx for its edit { } helper.
internal object Orb {
    private var watching = false

    private fun prefs(context: Context) = context.getSharedPreferences("orb", Context.MODE_PRIVATE)

    /** Off until the person turns it on, as on the desktop (ADR 0174). */
    fun on(context: Context) = prefs(context).getBoolean("on", false)

    /** Android's "Display over other apps", which only the person gives, in its settings. */
    fun allowed(context: Context) = Settings.canDrawOverlays(context)

    fun turn(context: Context, on: Boolean) {
        prefs(context).edit().putBoolean("on", on).apply()
        if (on) start(context) else context.stopService(Intent(context, OrbService::class.java))
    }

    fun place(context: Context) = prefs(context).run { OrbPlace(getBoolean("right", true), getFloat("down", OrbPlace().down)) }

    fun keep(context: Context, place: OrbPlace) =
        prefs(context).edit().putBoolean("right", place.right).putFloat("down", place.down).apply()

    /** The person had Ranyar open until now: what came before counts as looked at. */
    fun looked(context: Context) = prefs(context).edit().putLong("looked", System.currentTimeMillis()).apply()

    fun lastLook(context: Context) = prefs(context).getLong("looked", 0)

    /** Starts the button's service if it is wanted and allowed. [boot]: from a broadcast, where Android lets only a
     * foreground service start. Elsewhere Ranyar is or was just on screen, and a plain start cannot end the app when
     * the service is stopped before it is up. */
    fun start(context: Context, boot: Boolean = false) {
        if (!on(context) || !allowed(context)) return
        val service = Intent(context, OrbService::class.java)
        try {
            if (boot) context.startForegroundService(service) else context.startService(service)
        } catch (error: IllegalStateException) {
            // Ranyar's next opening starts it.
            Log.w("Istaryo", "The floating button could not start (${error.javaClass.simpleName})")
        }
    }

    /** Shows the button once the person allows it in Android's settings, also when they do not come back to Ranyar. */
    fun awaitAllowed(context: Context) {
        if (watching) return
        watching = true
        val app = context.applicationContext
        val main = Handler(Looper.getMainLooper())
        val ops = app.getSystemService(AppOpsManager::class.java)
        ops.startWatchingMode(AppOpsManager.OPSTR_SYSTEM_ALERT_WINDOW, app.packageName, object : AppOpsManager.OnOpChangedListener {
            override fun onOpChanged(op: String?, name: String?) {
                main.post {
                    if (!watching || !allowed(app)) return@post
                    watching = false
                    ops.stopWatchingMode(this)
                    start(app)
                }
            }
        })
    }
}
