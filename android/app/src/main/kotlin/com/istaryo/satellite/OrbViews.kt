package com.istaryo.satellite

import android.animation.ValueAnimator
import android.annotation.SuppressLint
import android.content.Context
import android.content.res.ColorStateList
import android.content.res.Configuration
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.RadialGradient
import android.graphics.Rect
import android.graphics.Shader
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.RippleDrawable
import android.os.Build
import android.os.SystemClock
import android.text.TextUtils
import android.text.format.DateUtils
import android.util.TypedValue
import android.view.Gravity
import android.view.KeyEvent
import android.view.MotionEvent
import android.view.View
import android.view.ViewConfiguration
import android.widget.FrameLayout
import android.widget.ImageButton
import android.widget.TextView
import android.window.OnBackInvokedCallback
import android.window.OnBackInvokedDispatcher
import kotlin.math.hypot
import kotlin.math.min

/** The desktop orb's colours (launcher.css): navy on any wallpaper, a red rim while recording, an amber count. */
private const val ICE = 0xFFBDE9FA.toInt()
private const val RECORDING = 0xFFFF5F57.toInt()
private const val AMBER = 0xFFFFB547.toInt()

/** The floating button itself: Istaryo's mark on a disc. */
@SuppressLint("ViewConstructor")
internal class OrbView(context: Context, private val hands: Hands? = null) : View(context) {
    interface Hands {
        fun tapped()
        /** Dragged by this much since the finger went down. */
        fun dragged(dx: Float, dy: Float)
        fun dropped()
        /** The screen was turned or resized. */
        fun turned()
    }

    private val dp = resources.displayMetrics.density
    private val slop = ViewConfiguration.get(context).scaledTouchSlop
    private val mark = context.getDrawable(R.drawable.mark)!!.mutate().apply { setTint(ICE) }
    private val paint = Paint(Paint.ANTI_ALIAS_FLAG)
    private val digits = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = 0xFF1B1200.toInt()
        textAlign = Paint.Align.CENTER
        textSize = 11 * dp
        typeface = Typeface.create(Typeface.DEFAULT, 700, false)
    }
    private var downX = 0f
    private var downY = 0f
    private var dragging = false
    private var recording = false
    private var waiting = 0

    init {
        isClickable = hands != null
        contentDescription = describe()
    }

    fun show(recording: Boolean, waiting: Int) {
        this.recording = recording
        this.waiting = waiting
        contentDescription = describe()
        invalidate()
    }

    private fun describe() = listOfNotNull(context.getString(R.string.orb),
        context.getString(R.string.orb_recording).takeIf { recording },
        if (waiting > 0) resources.getQuantityString(R.plurals.orb_waiting, waiting, waiting) else null).joinToString(", ")

    override fun onDraw(canvas: Canvas) {
        val x = width / 2f
        val y = height / 2f
        val r = DISC / 2 * dp
        paint.style = Paint.Style.FILL
        paint.shader = RadialGradient(x - r * 0.32f, y - r * 0.44f, r * 1.7f,
            intArrayOf(0xFF21445A.toInt(), 0xFF102330.toInt(), 0xFF0A1A24.toInt()), floatArrayOf(0f, 0.6f, 1f), Shader.TileMode.CLAMP)
        canvas.drawCircle(x, y, r, paint)
        paint.shader = null
        paint.style = Paint.Style.STROKE
        paint.strokeWidth = (if (recording) 2.5f else 1f) * dp
        paint.color = if (recording) RECORDING else ICE and 0xFFFFFF or 0x59000000
        canvas.drawCircle(x, y, r - paint.strokeWidth / 2, paint)
        val half = Math.round(15 * dp)
        mark.setBounds(Math.round(x) - half, Math.round(y) - half, Math.round(x) + half, Math.round(y) + half)
        mark.draw(canvas)
        if (waiting == 0) return
        paint.style = Paint.Style.FILL
        paint.color = AMBER
        val bx = x + r * 0.68f
        val by = y - r * 0.68f
        canvas.drawCircle(bx, by, 9 * dp, paint)
        canvas.drawText(if (waiting > 9) "9+" else waiting.toString(), bx, by - (digits.ascent() + digits.descent()) / 2, digits)
    }

    @SuppressLint("ClickableViewAccessibility") // A tap ends in performClick, which TalkBack calls too.
    override fun onTouchEvent(event: MotionEvent): Boolean {
        val hands = hands ?: return false
        when (event.actionMasked) {
            MotionEvent.ACTION_DOWN -> {
                downX = event.rawX
                downY = event.rawY
                dragging = false
                scaleX = 0.94f
                scaleY = 0.94f
            }
            MotionEvent.ACTION_MOVE -> {
                val dx = event.rawX - downX
                val dy = event.rawY - downY
                if (!dragging && hypot(dx, dy) > slop) dragging = true
                if (dragging) hands.dragged(dx, dy)
            }
            MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> {
                scaleX = 1f
                scaleY = 1f
                if (dragging) hands.dropped() else if (event.actionMasked == MotionEvent.ACTION_UP) performClick()
                dragging = false
            }
        }
        return true
    }

    override fun performClick(): Boolean {
        super.performClick()
        hands?.tapped()
        return true
    }

    /** At the screen's edge a drag would otherwise be Android's Back gesture. */
    override fun onLayout(changed: Boolean, left: Int, top: Int, right: Int, bottom: Int) {
        super.onLayout(changed, left, top, right, bottom)
        if (hands != null) systemGestureExclusionRects = listOf(Rect(0, 0, width, height))
    }

    override fun onConfigurationChanged(config: Configuration) {
        super.onConfigurationChanged(config)
        post { hands?.turned() }
    }

    companion object {
        /** The disc, and the window around it with room for the count; the finger's target is the whole window. */
        const val DISC = 48f
        const val SIZE = 56f
    }
}

/** One of the ring's four actions. */
internal class RingItem(val icon: Int, val label: String, val stop: Boolean = false, val red: Boolean = false, val act: () -> Unit)

/** The four actions around the button, over the whole screen: a tap beside them, or Back, closes it. */
@SuppressLint("ViewConstructor", "RtlHardcoded") // Its places are the screen's, whichever way the language runs.
internal class OrbRing(context: Context, layout: RingLayout, area: Area, right: Boolean, items: List<RingItem>, waiting: Int,
                       private val since: Long?, private val close: () -> Unit) : FrameLayout(context) {
    private val dp = resources.displayMetrics.density
    private val dark = SystemBars.night(resources.configuration.uiMode)
    private val ink = if (dark) 0xFFDCEAF1.toInt() else 0xFF0A0A0A.toInt()
    private var clock: TextView? = null
    private val tick = Runnable(::time)
    // Android 13 and newer say Back here; below that it is a key.
    private val back: Any? = if (Build.VERSION.SDK_INT >= 33) OnBackInvokedCallback { close() } else null

    init {
        setBackgroundColor(0x66000000)
        contentDescription = context.getString(R.string.orb_close)
        isFocusableInTouchMode = true
        setOnClickListener { close() }
        val calm = !ValueAnimator.areAnimatorsEnabled()
        items.zip(layout.actions).forEachIndexed { i, (item, at) ->
            val button = action(item)
            place(button, at.first, at.second, RingLayout.ACTION)
            val label = label(item.label)
            if (item.stop) clock = label
            val gap = (RingLayout.ACTION / 2 + 8) * dp
            addView(label, LayoutParams(LayoutParams.WRAP_CONTENT, px(32f), Gravity.TOP or Gravity.LEFT))
            label.setOnClickListener { item.act() }
            label.maxWidth = Math.round((if (right) at.first - gap - area.left else area.right - at.first - gap) - 8 * dp)
            label.translationY = at.second - px(32f) / 2f
            // On the right its end stays beside the action when a recording's time grows.
            label.addOnLayoutChangeListener { _, l, _, r, _, _, _, _, _ ->
                label.translationX = if (right) at.first - gap - (r - l) else at.first + gap
            }
            if (calm) return@forEachIndexed
            for (view in listOf(button, label)) {
                view.alpha = 0f
                view.animate().alpha(1f).setDuration(160).setStartDelay(i * 30L)
            }
            val home = button.translationX to button.translationY
            button.translationX += (layout.x - at.first) * 0.6f
            button.translationY += (layout.y - at.second) * 0.6f
            button.animate().translationX(home.first).translationY(home.second)
        }
        val orb = OrbView(context).apply { show(since != null, waiting) }
        orb.importantForAccessibility = IMPORTANT_FOR_ACCESSIBILITY_NO
        place(orb, layout.x, layout.y, OrbView.SIZE)
        time()
    }

    private fun px(size: Float) = Math.round(size * dp)

    private fun place(view: View, x: Float, y: Float, size: Float) {
        addView(view, LayoutParams(px(size), px(size), Gravity.TOP or Gravity.LEFT))
        view.translationX = x - px(size) / 2f
        view.translationY = y - px(size) / 2f
    }

    private fun action(item: RingItem) = ImageButton(context).apply {
        contentDescription = item.label
        setImageResource(item.icon)
        val red = if (dark) RECORDING else 0xFFE7000B.toInt()
        val paper = when {
            item.stop -> red
            dark -> 0xFF0B1A24.toInt()
            else -> Color.WHITE
        }
        val on = if (item.stop) Color.WHITE else if (item.red) red else ink
        imageTintList = ColorStateList.valueOf(on)
        elevation = 6 * dp
        background = RippleDrawable(ColorStateList.valueOf(on and 0xFFFFFF or 0x33000000), GradientDrawable().apply {
            shape = GradientDrawable.OVAL
            setColor(paper)
            setStroke(px(1f), if (item.stop) paper else if (dark) 0xFF2C414F.toInt() else 0xFFD4D4D4.toInt())
        }, null)
        setOnClickListener { item.act() }
    }

    private fun label(text: String) = TextView(context).apply {
        this.text = text
        importantForAccessibility = IMPORTANT_FOR_ACCESSIBILITY_NO  // Its action says it.
        setTextSize(TypedValue.COMPLEX_UNIT_SP, 14f)
        setTextColor(0xFFFAFAFA.toInt())
        typeface = Typeface.create(Typeface.DEFAULT, 500, false)
        gravity = Gravity.CENTER
        maxLines = 1
        ellipsize = TextUtils.TruncateAt.END
        setPadding(px(12f), 0, px(12f), 0)
        background = GradientDrawable().apply { cornerRadius = 16 * dp; setColor(if (dark) 0xF707141D.toInt() else 0xF20A0A0A.toInt()) }
    }

    /** The recording's time, each second while the ring is open. */
    private fun time() {
        val label = clock ?: return
        val began = since ?: return
        label.text = context.getString(R.string.orb_stop_time, DateUtils.formatElapsedTime((SystemClock.elapsedRealtime() - began) / 1000))
        postDelayed(tick, 1000)
    }

    override fun onAttachedToWindow() {
        super.onAttachedToWindow()
        if (Build.VERSION.SDK_INT >= 33)
            findOnBackInvokedDispatcher()?.registerOnBackInvokedCallback(OnBackInvokedDispatcher.PRIORITY_DEFAULT, back as OnBackInvokedCallback)
        requestFocus()
    }

    override fun onDetachedFromWindow() {
        removeCallbacks(tick)
        if (Build.VERSION.SDK_INT >= 33)
            findOnBackInvokedDispatcher()?.unregisterOnBackInvokedCallback(back as OnBackInvokedCallback)
        super.onDetachedFromWindow()
    }

    override fun dispatchKeyEvent(event: KeyEvent): Boolean {
        if (event.keyCode != KeyEvent.KEYCODE_BACK && event.keyCode != KeyEvent.KEYCODE_ESCAPE) return super.dispatchKeyEvent(event)
        if (event.action == KeyEvent.ACTION_UP) close()
        return true
    }
}
