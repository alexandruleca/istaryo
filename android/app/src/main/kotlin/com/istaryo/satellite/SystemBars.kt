package com.istaryo.satellite

import android.content.res.Configuration
import android.os.Build
import android.view.Window
import android.view.WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS
import android.view.WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS

/** Android's status and navigation bars beside the page: the strips behind them
 * take the page's background, and their icons contrast with it. The page says
 * which theme it shows with a `theme` prompt once the app has marked it (ADR 0573). */
object SystemBars {
    /** globals.css's --background: oklch(0.985 0 0) light and oklch(0.145 0 0) dark. */
    const val LIGHT_PAGE = 0xFFFAFAFA.toInt()
    const val DARK_PAGE = 0xFF0A0A0A.toInt()
    const val DARK_ICONS = APPEARANCE_LIGHT_STATUS_BARS or APPEARANCE_LIGHT_NAVIGATION_BARS

    /** Marks the app's own page, which from then on tells the app each theme it shows (theme.ts). */
    const val MARK = "document.documentElement.dataset.ranyarBars='';dispatchEvent(new Event('ranyar-bars'));"

    fun background(dark: Boolean) = if (dark) DARK_PAGE else LIGHT_PAGE

    /** Dark icons on a light page; Android's light icons on a dark one. */
    fun appearance(dark: Boolean) = if (dark) 0 else DARK_ICONS

    /** The page's word for its theme: anything but "dark" is light. */
    fun dark(theme: String?) = theme == "dark"

    /** Whether Android's Dark theme is on, which the unlock screen follows. */
    fun night(uiMode: Int) = (uiMode and Configuration.UI_MODE_NIGHT_MASK) == Configuration.UI_MODE_NIGHT_YES

    /** The icons' contrast; and below Android 15, which does not draw the app behind its bars, their colour. */
    fun apply(window: Window, dark: Boolean, color: Int?) {
        window.insetsController?.setSystemBarsAppearance(appearance(dark), DARK_ICONS)
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.VANILLA_ICE_CREAM && color != null) {
            @Suppress("DEPRECATION")
            window.statusBarColor = color
            @Suppress("DEPRECATION")
            window.navigationBarColor = color
        }
    }
}
