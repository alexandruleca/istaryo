package com.istaryo.satellite

import android.util.DisplayMetrics

/** The page's Automatic size: a control of 44 px measures 44/160 inch on the screen (ADR 0617).
 * Android's own density is often higher than the screen's pixels per inch, which draws everything larger. */
internal object PageSize {
    /** Below this a maker's dpi is likelier wrong than the screen that dense. */
    private const val PLAUSIBLE = 0.6
    private const val SMALLEST = 0.8

    fun real(metrics: DisplayMetrics) = real(metrics.xdpi, metrics.ydpi, DisplayMetrics.DENSITY_DEVICE_STABLE)

    /** The scale against the density the device ships with, so Android's Display size still makes the page
     * larger or smaller. Never larger than Android's own size, and never below [SMALLEST]. */
    fun real(xdpi: Float, ydpi: Float, shipped: Int): Double {
        val scale = (xdpi + ydpi) / 2.0 / shipped
        return if (scale.isFinite() && scale >= PLAUSIBLE) Math.round(scale.coerceIn(SMALLEST, 1.0) * 1000) / 1000.0 else 1.0
    }
}
