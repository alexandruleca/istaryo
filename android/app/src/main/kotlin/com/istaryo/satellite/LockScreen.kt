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
import android.view.View
import android.view.ViewGroup
import android.view.WindowInsets
import android.view.accessibility.AccessibilityNodeInfo
import android.widget.Button
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView

/** What Ranyar shows while it is locked: the gate, its name and state, and one button. Nothing here is
 * private, and it covers the page's place, so whatever is behind it never shows. */
@SuppressLint("ViewConstructor")
internal class LockScreen(context: Context, private val unlock: () -> Unit) : ViewGroup(context) {
    enum class State(val text: Int, val button: Int) {
        LOCKED(R.string.locked, R.string.unlock_button),
        OPENING(R.string.opening, R.string.opening),
        FAILED(R.string.could_not_start, R.string.try_again),
    }

    /** What the person proves themselves with here: the button's icon and the line under it. */
    enum class Reader(val icon: Int, val hint: Int) {
        FINGERPRINT(R.drawable.ic_fingerprint, R.string.hint_fingerprint),
        FACE(R.drawable.ic_face, R.string.hint_face),
        EITHER(R.drawable.ic_fingerprint, R.string.hint_either),
        NONE(R.drawable.ic_lock, R.string.hint_none);

        companion object {
            fun of(fingerprint: Boolean, face: Boolean) = when {
                fingerprint && face -> EITHER
                fingerprint -> FINGERPRINT
                face -> FACE
                else -> NONE
            }
        }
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
    private val hint = text(13f, soft)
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
        setOnClickListener { unlock() }
        accessibilityDelegate = object : AccessibilityDelegate() {
            override fun onInitializeAccessibilityNodeInfo(host: View, info: AccessibilityNodeInfo) {
                super.onInitializeAccessibilityNodeInfo(host, info)
                info.className = Button::class.java.name
            }
        }
    }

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
        for (view in listOf(name, status, button, hint)) addView(view)
        setOnApplyWindowInsetsListener { _, insets ->
            val area = insets.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout())
            setPadding(area.left, area.top, area.right, area.bottom)
            insets
        }
        show(State.LOCKED)
    }

    private fun px(size: Int) = Math.round(size * dp)

    private fun text(size: Float, color: Int, weight: Int = 400) = TextView(context).apply {
        setTextSize(TypedValue.COMPLEX_UNIT_SP, size)
        setTextColor(color)
        typeface = Typeface.create(Typeface.DEFAULT, weight, false)
        gravity = Gravity.CENTER
    }

    fun show(state: State) {
        val reader = Reader.of(Faces.fingerprint(context), Faces.usable(context))
        visibility = VISIBLE
        status.setText(state.text)
        status.setTextColor(if (state == State.FAILED) bad else soft)
        icon.setImageResource(if (state == State.FAILED) R.drawable.ic_retry else reader.icon)
        label.setText(state.button)
        button.contentDescription = context.getString(if (state == State.LOCKED) R.string.unlock else state.button)
        button.isEnabled = state != State.OPENING
        button.alpha = if (state == State.OPENING) 0.55f else 1f
        hint.setText(reader.hint)
        // Kept in place, so the button does not move as the line comes and goes.
        hint.visibility = if (state == State.LOCKED) VISIBLE else INVISIBLE
        val moves = state == State.OPENING && ValueAnimator.areAnimatorsEnabled()
        if (moves && !clock.isStarted) {
            began = SystemClock.uptimeMillis()
            clock.start()
        } else if (!moves) clock.cancel()
        invalidate()
    }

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
        setMeasuredDimension(width, MeasureSpec.getSize(heightSpec))
        val inside = (width - paddingLeft - paddingRight - 2 * px(28)).coerceAtLeast(0)
        val any = MeasureSpec.makeMeasureSpec(0, MeasureSpec.UNSPECIFIED)
        for (view in listOf(name, status, hint)) view.measure(MeasureSpec.makeMeasureSpec(inside, MeasureSpec.EXACTLY), any)
        // As wide as a phone held upright, and a button's width beside that on anything wider.
        val wide = if (width >= px(600)) inside.coerceAtMost(px(320)) else inside
        button.measure(MeasureSpec.makeMeasureSpec(wide, MeasureSpec.EXACTLY), any)
    }

    override fun onLayout(changed: Boolean, l: Int, t: Int, r: Int, b: Int) {
        val inside = (paddingLeft + width - paddingRight) / 2
        fun place(view: View, top: Int) {
            val left = inside - view.measuredWidth / 2
            view.layout(left, top, left + view.measuredWidth, top + view.measuredHeight)
        }
        if (gate.width != width.toFloat() || gate.height != height.toFloat()) gate = Gate(width.toFloat(), height.toFloat(), dp)
        val bottom = height - paddingBottom - px(40)
        place(hint, bottom - hint.measuredHeight)
        place(button, bottom - hint.measuredHeight - px(14) - button.measuredHeight)
        // Large text in a low window moves the name up over the arches, never under the button.
        val words = name.measuredHeight + px(4) + status.measuredHeight
        val from = Math.round(gate.name).coerceAtMost(button.top - px(12) - words).coerceAtLeast(paddingTop)
        place(name, from)
        place(status, from + name.measuredHeight + px(4))
    }

    override fun onDraw(canvas: Canvas) {
        gate.draw(canvas, paint, ink, dark, if (clock.isStarted) (SystemClock.uptimeMillis() - began) / 1000f else null)
        val side = Math.round(gate.side)
        mark.setBounds(Math.round(gate.left), Math.round(gate.top), Math.round(gate.left) + side, Math.round(gate.top) + side)
        mark.draw(canvas)
    }
}
