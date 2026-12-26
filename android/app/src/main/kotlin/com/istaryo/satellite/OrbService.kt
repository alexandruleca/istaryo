package com.istaryo.satellite

import android.animation.Animator
import android.animation.AnimatorListenerAdapter
import android.animation.ValueAnimator
import android.annotation.SuppressLint
import android.app.AppOpsManager
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.BroadcastReceiver
import android.content.ComponentCallbacks
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.res.Configuration
import android.graphics.PixelFormat
import android.graphics.drawable.Icon
import android.hardware.display.DisplayManager
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.util.Log
import android.view.Display
import android.view.Gravity
import android.view.View
import android.view.WindowInsets
import android.view.WindowManager
import android.view.WindowManager.LayoutParams
import android.widget.Toast

/** The floating button: over other apps while nothing of Ranyar is on screen, with the desktop orb's four actions
 * (docs/android.md#floating-button). It keeps nothing private on screen: a count, and whether a meeting is recorded.
 * It runs as a foreground service because Android ends an app without one soon after the person leaves it. */
class OrbService : Service() {
    private lateinit var windows: WindowManager
    // Its windows' own context: Android measures the screen and picks the theme for it.
    private lateinit var screen: Context
    private var orb: OrbView? = null
    private var at = LayoutParams()
    // Where a drag took hold of it.
    private var held = 0 to 0
    private var dragging = false
    private var ring: OrbRing? = null
    private var slide: ValueAnimator? = null

    // The person allows it in Android's settings, or takes that back. Without this service Android would have
    // frozen the app by then, and it would hear of neither.
    private val permission = AppOpsManager.OnOpChangedListener { _, _ ->
        main.post { if (running === this) follow((application as IstaryoApp).screen.visible) }
    }

    private val receiver = object : BroadcastReceiver() {
        // The home button and the screen going off leave the app under the ring, so they close it as well.
        override fun onReceive(context: Context, intent: Intent) = if (intent.action == RECOUNT) recount() else closeRing()
    }

    private val hands = object : OrbView.Hands {
        override fun tapped() = openRing()

        override fun dragged(dx: Float, dy: Float) {
            slide?.cancel()
            val area = area()
            val size = size()
            if (!dragging) held = at.x to at.y
            dragging = true
            move(Math.round(held.first + dx).coerceIn(area.left, maxOf(area.left, area.right - size)),
                Math.round(held.second + dy).coerceIn(area.top, maxOf(area.top, area.bottom - size)))
        }

        override fun dropped() {
            dragging = false
            val place = OrbPlace.dropped(at.x, at.y, area(), size())
            Orb.keep(this@OrbService, place)
            settle(place)
        }
    }

    // Asked of the windows' context, not of the button: Android tells a window it hides, as under its own settings, nothing.
    private val turning = object : ComponentCallbacks {
        override fun onConfigurationChanged(config: Configuration) {
            closeRing()
            slide?.cancel()
            val (x, y) = Orb.place(this@OrbService).corner(area(), size())
            move(x, y)
        }
        @Deprecated("Android's own", ReplaceWith("")) override fun onLowMemory() {}
    }

    override fun onBind(intent: Intent?) = null

    override fun onCreate() {
        super.onCreate()
        running = this
        screen = createDisplayContext(getSystemService(DisplayManager::class.java).getDisplay(Display.DEFAULT_DISPLAY))
            .createWindowContext(LayoutParams.TYPE_APPLICATION_OVERLAY, null)
        windows = screen.getSystemService(WindowManager::class.java)
        screen.registerComponentCallbacks(turning)
        val filter = IntentFilter(RECOUNT).apply {
            @Suppress("DEPRECATION") // Apps may no longer send it; Android still does when the person goes home.
            addAction(Intent.ACTION_CLOSE_SYSTEM_DIALOGS)
            addAction(Intent.ACTION_SCREEN_OFF)
        }
        if (Build.VERSION.SDK_INT >= 33) registerReceiver(receiver, filter, RECEIVER_NOT_EXPORTED) else registerReceiver(receiver, filter)
        getSystemService(AppOpsManager::class.java)
            .startWatchingMode(AppOpsManager.OPSTR_SYSTEM_ALERT_WINDOW, packageName, permission)
        // The button first: from Android 15 its window is what lets this service come to the foreground
        // when Android restarts it while Ranyar is away.
        if (!(application as IstaryoApp).screen.visible) show()
        try {
            startForeground(ID, notification())
        } catch (error: RuntimeException) {
            Log.w(TAG, "The floating button could not stay (${error.javaClass.simpleName})")
            stopSelf()
        }
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == OFF) Orb.turn(this, false)
        return START_STICKY
    }

    override fun onDestroy() {
        running = null
        hide()
        screen.unregisterComponentCallbacks(turning)
        getSystemService(AppOpsManager::class.java).stopWatchingMode(permission)
        unregisterReceiver(receiver)
        super.onDestroy()
    }

    private fun size() = Math.round(OrbView.SIZE * screen.resources.displayMetrics.density)

    private fun area(): Area {
        val metrics = windows.maximumWindowMetrics
        val bars = metrics.windowInsets.getInsetsIgnoringVisibility(WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout())
        return metrics.bounds.run { Area(left + bars.left, top + bars.top, right - bars.right, bottom - bars.bottom) }
    }

    /** A window placed by the screen's own corner, whatever bars and cutout it has. */
    @SuppressLint("RtlHardcoded")
    private fun window(size: Int, flags: Int) = LayoutParams(size, size, LayoutParams.TYPE_APPLICATION_OVERLAY,
        LayoutParams.FLAG_LAYOUT_IN_SCREEN or flags, PixelFormat.TRANSLUCENT).apply {
        gravity = Gravity.TOP or Gravity.LEFT
        fitInsetsTypes = 0
        layoutInDisplayCutoutMode = LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_ALWAYS
        title = "Ranyar's floating button"
    }

    private fun add(view: View, params: LayoutParams) = try {
        windows.addView(view, params)
        true
    } catch (error: RuntimeException) {
        // The person took the permission back.
        Log.w(TAG, "Android did not show the floating button (${error.javaClass.simpleName})")
        false
    }

    private fun show() {
        if (!Orb.allowed(this)) return hide()
        if (orb != null) return
        val view = OrbView(screen, hands)
        val (x, y) = Orb.place(this).corner(area(), size())
        at = window(size(), LayoutParams.FLAG_NOT_FOCUSABLE).apply { this.x = x; this.y = y }
        if (!add(view, at)) return
        orb = view
        recount()
    }

    private fun hide() {
        closeRing()
        slide?.cancel()
        dragging = false
        orb?.let(windows::removeView)
        orb = null
    }

    private fun move(x: Int, y: Int) {
        at.x = x
        at.y = y
        orb?.let { windows.updateViewLayout(it, at) }
    }

    private fun Animator.doOnEnd(end: () -> Unit) = addListener(object : AnimatorListenerAdapter() {
        override fun onAnimationEnd(animation: Animator) = end()
    })

    /** Slides to the edge it was let go nearest to. */
    private fun settle(place: OrbPlace) {
        val (x, y) = place.corner(area(), size())
        val from = at.x to at.y
        slide = ValueAnimator.ofFloat(0f, 1f).apply {
            duration = 180
            addUpdateListener {
                val part = it.animatedFraction
                move(Math.round(from.first + (x - from.first) * part), Math.round(from.second + (y - from.second) * part))
            }
            doOnEnd { slide = null }
            start()
        }
    }

    /** What came since the person last had Ranyar open and still waits in Android's notifications. */
    private fun waiting() = getSystemService(NotificationManager::class.java).activeNotifications
        .count { it.tag == Push.NOTICE && it.postTime > Orb.lastLook(this) }

    private fun recount() {
        orb?.show(RecorderService.since != null, waiting())
    }

    private fun openRing() {
        if (ring != null || slide != null) return
        val since = RecorderService.since
        val waiting = waiting()
        val right = Orb.place(this).right
        val area = area()
        val half = size() / 2f
        val layout = RingLayout.of(at.x + half, at.y + half, right, area, screen.resources.displayMetrics.density)
        val items = listOf(
            RingItem(R.drawable.ic_orb_open, getString(R.string.orb_open)) { go(QuickAction.OPEN) },
            // A recording holds the microphone: Echo opens without listening.
            if (since == null) RingItem(R.drawable.ic_orb_echo, getString(R.string.orb_echo)) { go(QuickAction.TALK) }
            else RingItem(R.drawable.ic_orb_echo, getString(R.string.orb_ask)) { go(QuickAction.ASK) },
            // The microphone may start only from an app on screen, after the page's question about consent (ADR 0523).
            if (since == null) RingItem(R.drawable.ic_orb_record, getString(R.string.orb_record), red = true) { go(QuickAction.RECORD) }
            else RingItem(R.drawable.ic_orb_stop, getString(R.string.orb_stop), stop = true, act = ::stopRecording),
            if (waiting == 0) RingItem(R.drawable.ic_orb_agents, getString(R.string.orb_agents)) { go(QuickAction.AGENTS) }
            else RingItem(R.drawable.ic_orb_agents, resources.getQuantityString(R.plurals.orb_waiting, waiting, waiting)) { go(QuickAction.NEEDS) },
        )
        val view = OrbRing(screen, layout, area, right, items, waiting, since, ::closeRing)
        if (!add(view, window(LayoutParams.MATCH_PARENT, 0))) return
        ring = view
        orb?.visibility = View.INVISIBLE  // The ring draws its own, where the ring fits.
    }

    private fun closeRing() {
        val view = ring ?: return
        ring = null
        windows.removeView(view)
        orb?.visibility = View.VISIBLE
    }

    private fun go(action: QuickAction) {
        startActivity(QuickAction.intent(this, action))
        closeRing()
    }

    private fun stopRecording() {
        startService(Intent(this, RecorderService::class.java).setAction(RecorderService.STOP))
        closeRing()
        Toast.makeText(this, R.string.orb_stopped, Toast.LENGTH_SHORT).show()
    }

    private fun notification(): Notification {
        val channel = NotificationChannel(CHANNEL, getString(R.string.orb_channel), NotificationManager.IMPORTANCE_LOW)
        getSystemService(NotificationManager::class.java).createNotificationChannel(channel)
        val off = PendingIntent.getService(this, 0, Intent(this, OrbService::class.java).setAction(OFF), PendingIntent.FLAG_IMMUTABLE)
        val open = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE)
        return Notification.Builder(this, CHANNEL)
            .setSmallIcon(R.drawable.ic_notification)
            .setContentTitle(getString(R.string.orb_on))
            .setContentText(getString(R.string.orb_on_text))
            .setShowWhen(false)
            .setOngoing(true)
            .setContentIntent(open)
            .addAction(Notification.Action.Builder(null as Icon?, getString(R.string.orb_turn_off), off).build())
            .build()
    }

    companion object {
        private const val TAG = "Istaryo"
        private const val ID = 4
        private const val CHANNEL = "floating-button"
        private const val OFF = "com.istaryo.satellite.ORB_OFF"
        private const val RECOUNT = "com.istaryo.satellite.ORB_RECOUNT"

        private val main = Handler(Looper.getMainLooper())
        private var running: OrbService? = null

        /** Ranyar came on screen or left it. */
        fun follow(ranyarShows: Boolean) {
            running?.run { if (ranyarShows) hide() else show() }
        }

        /** What the button shows may have changed; from any thread. */
        fun refresh() {
            main.post { running?.recount() }
        }

        /** For a notification the person swipes away. */
        fun dismissed(context: Context): PendingIntent = PendingIntent.getBroadcast(context, 0,
            Intent(RECOUNT).setPackage(context.packageName), PendingIntent.FLAG_IMMUTABLE)
    }
}
