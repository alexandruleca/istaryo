package com.istaryo.satellite

import android.animation.ValueAnimator
import android.annotation.SuppressLint
import android.content.Context
import android.content.res.ColorStateList
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.RippleDrawable
import android.os.SystemClock
import android.util.TypedValue
import android.view.Gravity
import android.view.KeyEvent
import android.view.MotionEvent
import android.view.View
import android.view.ViewGroup
import android.view.WindowInsets
import android.view.accessibility.AccessibilityNodeInfo
import android.widget.Button
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView

/** What Ranyar shows while it is locked: the gate, its name and state, and the keypad for its PIN or one
 * button. Nothing here is private, and it covers the page's place, so whatever is behind it never shows. */
@SuppressLint("ViewConstructor")
internal class LockScreen(context: Context, private val taps: Taps) : ViewGroup(context) {
    interface Taps {
        fun button()
        fun digits(pin: String)
        fun forgot()
        fun cancel()
    }

    /** The states without the keypad, and the button each one has. */
    enum class State(val text: Int, val button: Int?) {
        LOCKED(R.string.locked, null),
        CHOOSE(R.string.choose_pin_why, R.string.choose_pin),
        OPENING(R.string.opening, R.string.opening),
        FAILED(R.string.could_not_start, R.string.try_again),
    }

    private val dp = resources.displayMetrics.density
    private val dark = SystemBars.night(resources.configuration.uiMode)
    private val ink = if (dark) 0xFFF2F2F2.toInt() else 0xFF0A0A0A.toInt()
    private val soft = if (dark) 0xFFA3A3A3.toInt() else 0xFF5F5F5F.toInt()
    private val bad = if (dark) 0xFFFF8589.toInt() else 0xFFC10007.toInt()
    private val onButton = if (dark) 0xFF111111.toInt() else 0xFFFAFAFA.toInt()

    private val paint = Paint(Paint.ANTI_ALIAS_FLAG)
    private val mark = context.getDrawable(R.drawable.mark)!!.mutate().apply { setTint(ink) }
    private var gate = Gate(0f, 0f, dp)

    private val name = text(32f, ink, 650).apply { setText(R.string.app_name); letterSpacing = -0.03f; isAccessibilityHeading = true }
    private val status = text(15f, soft).apply { accessibilityLiveRegion = ACCESSIBILITY_LIVE_REGION_POLITE }
    private val icon = ImageView(context).apply { imageTintList = ColorStateList.valueOf(onButton) }
    private val label = text(16f, onButton, 600)
    private val button = LinearLayout(context).apply {
        gravity = Gravity.CENTER
        minimumHeight = px(56)
        setPadding(px(28), px(8), px(28), px(8))
        val shape = GradientDrawable().apply { cornerRadius = 28 * dp; setColor(if (dark) 0xFFE8E8E8.toInt() else 0xFF0A0A0A.toInt()) }
        background = RippleDrawable(ColorStateList.valueOf(onButton and 0xFFFFFF or 0x33000000), shape, null)
        addView(icon, LinearLayout.LayoutParams(px(22), px(22)).apply { marginEnd = px(10) })
        addView(label)
        isFocusable = true
        setOnClickListener { taps.button() }
        accessibilityDelegate = object : AccessibilityDelegate() {
            override fun onInitializeAccessibilityNodeInfo(host: View, info: AccessibilityNodeInfo) {
                super.onInitializeAccessibilityNodeInfo(host, info)
                info.className = Button::class.java.name
            }
        }
    }

    private val pad = PinPad(context, ink, onButton, if (dark) 0xFF1C1C1C.toInt() else 0xFFE9E9E9.toInt(), taps::digits)
    private val forgot = link(R.string.forgot_pin) { taps.forgot() }
    private val cancel = link(android.R.string.cancel) { taps.cancel() }
    /** In a low, wide window the keypad stands beside the gate instead of under it. */
    private var beside = false
    /** No room for the mark and the name above the keypad. */
    private var tight = false

    // The arches move only while Ranyar opens, and not when the person turned Android's animations off.
    private var began = 0L
    private val clock = ValueAnimator.ofFloat(0f, 1f).apply {
        duration = 1000
        repeatCount = ValueAnimator.INFINITE
        addUpdateListener { invalidate() }
    }

    init {
        setWillNotDraw(false)
        setBackgroundColor(SystemBars.background(dark))
        isClickable = true  // Touches stop here.
        isFocusableInTouchMode = true
        filterTouchesWhenObscured = true  // Another app's window over it takes no part in the PIN.
        for (view in listOf(name, status, button, pad, forgot, cancel)) addView(view)
        setOnApplyWindowInsetsListener { _, insets ->
            val area = insets.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout())
            setPadding(area.left, area.top, area.right, area.bottom)
            insets
        }
        show(State.LOCKED)
    }

    /** Also a touch the filter drops stops here: Android would offer it to the page behind. */
    override fun dispatchTouchEvent(event: MotionEvent) = super.dispatchTouchEvent(event) || visibility == VISIBLE

    private fun px(size: Int) = Math.round(size * dp)

    private fun text(size: Float, color: Int, weight: Int = 400) = TextView(context).apply {
        setTextSize(TypedValue.COMPLEX_UNIT_SP, size)
        setTextColor(color)
        typeface = Typeface.create(Typeface.DEFAULT, weight, false)
        gravity = Gravity.CENTER
    }

    private fun link(text: Int, tap: () -> Unit) = text(15f, soft, 500).apply {
        setText(text)
        minimumHeight = px(48)
        setPadding(px(16), 0, px(16), 0)
        background = RippleDrawable(ColorStateList.valueOf(ink and 0xFFFFFF or 0x22000000), null,
            GradientDrawable().apply { cornerRadius = 24 * dp; setColor(ink) })
        isFocusable = true
        setOnClickListener { tap() }
    }

    fun show(state: State, cancel: Boolean = false) {
        say(context.getString(state.text), state == State.FAILED)
        pad.visibility = GONE
        forgot.visibility = GONE
        this.cancel.visibility = if (cancel) VISIBLE else GONE
        button.visibility = if (state.button == null) GONE else VISIBLE
        state.button?.let(label::setText)
        icon.setImageResource(if (state == State.FAILED) R.drawable.ic_retry else R.drawable.ic_lock)
        button.isEnabled = state != State.OPENING
        button.alpha = if (state == State.OPENING) 0.55f else 1f
        val moves = state == State.OPENING && ValueAnimator.areAnimatorsEnabled()
        if (moves && !clock.isStarted) {
            began = SystemClock.uptimeMillis()
            clock.start()
        } else if (!moves) clock.cancel()
        invalidate()
    }

    /** The keypad under [text]; without [keys] it waits, as after too many wrong PINs. */
    fun ask(text: String, bad: Boolean, keys: Boolean, forgot: Boolean, cancel: Boolean) {
        clock.cancel()
        say(text, bad)
        button.visibility = GONE
        pad.visibility = VISIBLE
        pad.isEnabled = keys
        this.forgot.visibility = if (forgot) VISIBLE else GONE
        this.cancel.visibility = if (cancel) VISIBLE else GONE
        invalidate()
    }

    private fun say(text: String, wrong: Boolean) {
        visibility = VISIBLE
        if (status.text.toString() != text) status.text = text
        status.setTextColor(if (wrong) bad else soft)
    }

    /** Forgets the digits entered. */
    fun clear() = pad.clear()

    // Enter on a key reached with the arrows presses that key.
    override fun dispatchKeyEvent(event: KeyEvent): Boolean =
        (isFocused && pad.visibility == VISIBLE && event.action == KeyEvent.ACTION_DOWN && pad.press(event)) ||
            super.dispatchKeyEvent(event)

    fun hide() {
        clock.cancel()
        visibility = GONE
    }

    override fun onDetachedFromWindow() {
        clock.cancel()
        super.onDetachedFromWindow()
    }

    override fun onMeasure(widthSpec: Int, heightSpec: Int) {
        val width = MeasureSpec.getSize(widthSpec)
        val height = MeasureSpec.getSize(heightSpec)
        setMeasuredDimension(width, height)
        val any = MeasureSpec.makeMeasureSpec(0, MeasureSpec.UNSPECIFIED)
        fun exactly(size: Int) = MeasureSpec.makeMeasureSpec(size.coerceAtLeast(0), MeasureSpec.EXACTLY)
        val room = width - paddingLeft - paddingRight
        val bottom = height - paddingBottom - px(16)
        val links = px(56)
        name.measure(any, any)
        // The window alone decides, so the gate stays where it is from one state to the next.
        val under = PinPad.keyIn(bottom - links - Math.round(Gate(width.toFloat(), height.toFloat(), dp).name) - name.measuredHeight * 7 / 4 - px(16), dp)
        beside = under < px(44) && room >= px(560)
        tight = under < px(44) && !beside
        val inside = (if (beside) room / 2 else room) - 2 * px(28)
        for (view in listOf(name, status)) view.measure(exactly(inside), any)
        // As wide as a phone held upright, and a button's width beside that on anything wider.
        button.measure(exactly(if (width >= px(600)) inside.coerceAtMost(px(320)) else inside), any)
        for (view in listOf(forgot, cancel)) view.measure(any, any)
        val above = if (beside) paddingTop + px(16) else if (tight) paddingTop + px(12) + status.measuredHeight + px(12)
            else Math.round(Gate(width.toFloat(), height.toFloat(), dp).name) + name.measuredHeight + px(4) + status.measuredHeight + px(16)
        pad.key = PinPad.keyIn(bottom - links - above, dp).coerceIn(px(36), px(72))
        pad.measure(any, any)
    }

    override fun onLayout(changed: Boolean, l: Int, t: Int, r: Int, b: Int) {
        val room = width - paddingLeft - paddingRight
        val middle = paddingLeft + if (beside) room * 3 / 10 else room / 2
        fun place(view: View, top: Int, at: Int = middle) {
            val left = at - view.measuredWidth / 2
            view.layout(left, top, left + view.measuredWidth, top + view.measuredHeight)
        }
        if (gate.width != width.toFloat() || gate.height != height.toFloat() || gate.x != middle.toFloat())
            gate = Gate(width.toFloat(), height.toFloat(), dp, middle.toFloat())
        val keys = pad.visibility == VISIBLE
        val bottom = height - paddingBottom - px(16)

        val side = if (beside) paddingLeft + room * 3 / 4 else middle
        val shown = listOf(forgot, cancel).filter { it.visibility == VISIBLE }
        var left = (if (keys) side else middle) - shown.sumOf { it.measuredWidth } / 2
        for (view in shown) {
            view.layout(left, bottom - view.measuredHeight, left + view.measuredWidth, bottom)
            left += view.measuredWidth
        }
        val links = bottom - px(56)
        place(button, links + px(16) - button.measuredHeight)

        // Large text in a low window moves the name up over the arches, never under what follows it.
        val words = name.measuredHeight + px(4) + status.measuredHeight
        val end = if (keys && !beside) links - pad.measuredHeight - px(12) else button.top - px(12)
        name.visibility = if (keys && tight) INVISIBLE else VISIBLE
        val from = Math.round(gate.name).coerceAtMost(end - words).coerceAtLeast(paddingTop)
        place(name, from)
        place(status, if (keys && tight) paddingTop + px(12) else from + name.measuredHeight + px(4))

        // On a tall phone the keys follow the words, rather than leaving a hole between them.
        val lowest = links - pad.measuredHeight
        place(pad, if (beside) paddingTop + (links - paddingTop - pad.measuredHeight).coerceAtLeast(0) / 2
            else ((status.bottom + px(28) + lowest) / 2).coerceIn(minOf(status.bottom + px(12), lowest), maxOf(lowest, 0)), side)
    }

    override fun onDraw(canvas: Canvas) {
        if (tight && pad.visibility == VISIBLE) return
        gate.draw(canvas, paint, ink, dark, if (clock.isStarted) (SystemClock.uptimeMillis() - began) / 1000f else null)
        val side = Math.round(gate.side)
        mark.setBounds(Math.round(gate.left), Math.round(gate.top), Math.round(gate.left) + side, Math.round(gate.top) + side)
        mark.draw(canvas)
    }
}
