package com.istaryo.satellite

import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Path
import android.graphics.RadialGradient
import android.graphics.Shader
import kotlin.math.max
import kotlin.math.min

/** The lock screen's drawing: Istaryo's mark, whose arches repeat outward as a gate and fade.
 * Sizes are pixels; [dp] is one Android dp, and [x] is the mark's middle. */
internal class Gate(val width: Float, val height: Float, dp: Float, val x: Float = width / 2) {
    /** The mark's side. In a low window it also keeps room for the name and the button under it. */
    val mark = min(min(width * 0.36f, height * 0.32f), 150 * dp)
    val y = height * 0.27f
    private val unit = mark / 64  // The mark's arches are centred on (32, 37.85) of its 64 units.
    val stroke = 8.4f * unit
    // res/drawable/mark.xml has 4 units around the mark, since its strokes reach past it.
    val side = 72 * unit
    val left = x - 36 * unit
    val top = y - 41.85f * unit
    /** Where the name starts. */
    val name = y + mark * 0.42f
    /** How far the arches reach before they have faded out. */
    val reach = min(width * 0.95f, height * 0.62f)

    /** The arch [ring]'s radius: the mark itself is rings 1 and 2. */
    fun radius(ring: Int) = ring * 14.45f * unit
    val rings = generateSequence(3) { it + 1 }.takeWhile { radius(it) - stroke / 2 < reach }.toList()

    private val arches = rings.map { ring ->
        val r = radius(ring)
        lazy(LazyThreadSafetyMode.NONE) {
            Path().apply {
                moveTo(x - r, height)
                lineTo(x - r, y)
                arcTo(x - r, y - r, x + r, y + r, 180f, 180f, false)
                lineTo(x + r, height)
            }
        }
    }

    /** Draws the arches in [color]; [seconds] since Ranyar began to open, or null at rest. */
    fun draw(canvas: Canvas, paint: Paint, color: Int, dark: Boolean, seconds: Float?) {
        paint.style = Paint.Style.STROKE
        paint.strokeWidth = stroke
        paint.shader = RadialGradient(x, y, max(reach, 1f), intArrayOf(color, color and 0xFFFFFF), floatArrayOf(0.12f, 1f),
            Shader.TileMode.CLAMP)
        rings.forEachIndexed { i, ring ->
            paint.alpha = Math.round(255 * (seconds?.let { sweep(ring, it) } ?: rest(ring, dark)))
            canvas.drawPath(arches[i].value, paint)
        }
        paint.shader = null
    }

    companion object {
        /** An arch at rest, fainter the further out. */
        fun rest(ring: Int, dark: Boolean) = max(0f, if (dark) 0.13f - ring * 0.008f else 0.10f - ring * 0.006f)

        const val LOOP = 1.5f
        private const val LOW = 0.06f
        private const val HIGH = 0.42f

        /** An arch while Ranyar opens: light runs outward from the mark, one arch after the other. */
        fun sweep(ring: Int, seconds: Float): Float {
            val at = seconds - ring * 0.11f
            if (at < 0) return LOW
            val part = at % LOOP / LOOP
            fun ease(x: Float) = 1 - (1 - x) * (1 - x)
            return when {
                part < 0.22f -> LOW + (HIGH - LOW) * ease(part / 0.22f)
                part < 0.70f -> HIGH - (HIGH - LOW) * ease((part - 0.22f) / 0.48f)
                else -> LOW
            }
        }
    }
}
