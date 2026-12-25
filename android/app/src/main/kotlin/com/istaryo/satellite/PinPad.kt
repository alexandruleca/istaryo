package com.istaryo.satellite

import android.annotation.SuppressLint
import android.content.Context
import android.content.res.ColorStateList
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.RippleDrawable
import android.util.TypedValue
import android.view.Gravity
import android.view.KeyEvent
import android.view.View
import android.view.ViewGroup
import android.view.accessibility.AccessibilityNodeInfo
import android.widget.Button
import android.widget.TextView
import kotlin.math.max

/** The lock screen's keypad and, above it, a dot for each digit entered. OK takes the PIN, since its
 * length is the person's own and is not given away. The keys are [key] pixels high
 * and opaque in [face], so the arches do not show through them. */
@SuppressLint("ViewConstructor")
internal class PinPad(context: Context, private val ink: Int, private val onInk: Int, private val face: Int, private val done: (String) -> Unit) :
    ViewGroup(context) {
    private val dp = resources.displayMetrics.density
    private val gap = Math.round(8 * dp)
    private val paint = Paint(Paint.ANTI_ALIAS_FLAG)
    private val digits = StringBuilder()
    var key = Math.round(64 * dp)
        set(value) {
            if (field != value) requestLayout()
            field = value
        }

    private val keys = "123456789".map { digit(it) } + key("⌫", context.getString(R.string.delete_digit)) { delete() } +
        digit('0') + key(context.getString(android.R.string.ok), null, filled = true) { submit() }

    init {
        setWillNotDraw(false)
        accessibilityLiveRegion = ACCESSIBILITY_LIVE_REGION_POLITE
        keys.forEach(::addView)
        changed()
    }

    private fun digit(of: Char) = key("$of", null) { add(of) }

    private fun key(text: String, says: String?, filled: Boolean = false, tap: () -> Unit) = TextView(context).apply {
        this.text = text
        contentDescription = says
        gravity = Gravity.CENTER
        includeFontPadding = false
        setTextColor(if (filled) onInk else ink)
        typeface = Typeface.create(Typeface.DEFAULT, if (filled) 600 else 450, false)
        val shape = GradientDrawable().apply { cornerRadius = 100 * dp; setColor(if (filled) ink else face) }
        background = RippleDrawable(ColorStateList.valueOf((if (filled) onInk else ink) and 0xFFFFFF or 0x33000000), shape, null)
        isFocusable = true
        setOnClickListener { tap() }
        accessibilityDelegate = object : AccessibilityDelegate() {
            override fun onInitializeAccessibilityNodeInfo(host: View, info: AccessibilityNodeInfo) {
                super.onInitializeAccessibilityNodeInfo(host, info)
                info.className = Button::class.java.name
            }
        }
    }

    private fun add(digit: Char) {
        if (digits.length < AppPin.LONGEST) digits.append(digit)
        changed()
    }

    private fun delete() {
        if (digits.isNotEmpty()) digits.setLength(digits.length - 1)
        changed()
    }

    private fun submit() {
        val pin = digits.toString()
        if (!isEnabled || !AppPin.fits(pin)) return
        clear()
        done(pin)
    }

    fun clear() {
        digits.setLength(0)
        changed()
    }

    override fun setEnabled(enabled: Boolean) {
        super.setEnabled(enabled)
        changed()
    }

    private fun changed() {
        keys.forEachIndexed { i, view ->
            view.isEnabled = isEnabled && when (i) {
                DELETE -> digits.isNotEmpty()
                OK -> AppPin.fits(digits.toString())
                else -> digits.length < AppPin.LONGEST
            }
            view.alpha = if (view.isEnabled) 1f else 0.4f
        }
        contentDescription = resources.getQuantityString(R.plurals.digits_entered, digits.length, digits.length)
        invalidate()
    }

    /** A key of an attached keyboard. */
    fun press(event: KeyEvent): Boolean {
        val digit = event.number.takeIf { it in '0'..'9' }
        when {
            !isEnabled -> return false
            digit != null -> add(digit)
            event.keyCode == KeyEvent.KEYCODE_DEL -> delete()
            event.keyCode == KeyEvent.KEYCODE_ENTER || event.keyCode == KeyEvent.KEYCODE_NUMPAD_ENTER -> submit()
            else -> return false
        }
        return true
    }

    override fun onMeasure(widthSpec: Int, heightSpec: Int) {
        val wide = MeasureSpec.makeMeasureSpec(Math.round(key * WIDER), MeasureSpec.EXACTLY)
        val high = MeasureSpec.makeMeasureSpec(key, MeasureSpec.EXACTLY)
        keys.forEachIndexed { i, view ->
            view.setTextSize(TypedValue.COMPLEX_UNIT_PX, key * if (i == OK) 0.28f else 0.38f)
            view.measure(wide, high)
        }
        setMeasuredDimension(Math.round(key * WIDER) * 3 + gap * 2, height(key, dp))
    }

    override fun onLayout(changed: Boolean, l: Int, t: Int, r: Int, b: Int) = keys.forEachIndexed { i, view ->
        val left = (i % 3) * (view.measuredWidth + gap)
        val top = Math.round(DOTS * dp) + (i / 3) * (key + gap)
        view.layout(left, top, left + view.measuredWidth, top + key)
    }

    override fun onDraw(canvas: Canvas) {
        val shown = max(digits.length, AppPin.SHORTEST)
        val step = 20 * dp
        paint.color = ink
        paint.strokeWidth = 1.5f * dp
        for (i in 0 until shown) {
            val on = i < digits.length
            paint.style = if (on) Paint.Style.FILL else Paint.Style.STROKE
            paint.alpha = if (on) 255 else 90
            canvas.drawCircle(width / 2f + (i - (shown - 1) / 2f) * step, 7 * dp, if (on) 5 * dp else 4.5f * dp, paint)
        }
    }

    companion object {
        private const val DELETE = 9
        private const val OK = 11
        private const val WIDER = 1.3f
        /** The dots and the room under them, in dp. */
        private const val DOTS = 34f

        /** The whole pad's height with keys of [key] pixels, and the keys' height that fills [room]. */
        fun height(key: Int, dp: Float) = Math.round((DOTS + 3 * 8) * dp) + 4 * key
        fun keyIn(room: Int, dp: Float) = (room - height(0, dp)) / 4
    }
}
