package com.istaryo.satellite

import android.content.res.Configuration
import android.view.WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS
import android.view.WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS
import java.io.File
import org.junit.Assert.*
import org.junit.Test

class SystemBarsTest {
    @Test fun theStripsTakeThePagesBackgroundAndTheIconsContrastWithIt() {
        assertEquals(0xFF0A0A0A.toInt(), SystemBars.background(dark = true))
        assertEquals(0xFFFAFAFA.toInt(), SystemBars.background(dark = false))
        assertEquals(0, SystemBars.appearance(dark = true))  // light icons on the dark page
        assertEquals(APPEARANCE_LIGHT_STATUS_BARS or APPEARANCE_LIGHT_NAVIGATION_BARS, SystemBars.appearance(dark = false))
        assertTrue(SystemBars.dark("dark"))
        for (other in listOf("light", "system", "", null)) assertFalse(SystemBars.dark(other))
    }

    @Test fun theUnlockScreenFollowsAndroidsDarkTheme() {
        assertTrue(SystemBars.night(Configuration.UI_MODE_NIGHT_YES or Configuration.UI_MODE_TYPE_NORMAL))
        assertFalse(SystemBars.night(Configuration.UI_MODE_NIGHT_NO or Configuration.UI_MODE_TYPE_NORMAL))
        assertFalse(SystemBars.night(Configuration.UI_MODE_NIGHT_UNDEFINED))
    }

    @Test fun theAppsThemesHaveANightPairSoThePageHearsAndroidsDarkTheme() {
        // The WebView takes prefers-color-scheme from the window theme's isLightTheme (targetSdk 33 and up).
        val day = File("src/main/res/values/themes.xml").readText()
        val night = File("src/main/res/values-night/themes.xml").readText()
        for (name in listOf("Theme.Ranyar", "Theme.Ranyar.Dialog")) {
            assertTrue(name, Regex("""name="$name" parent="@android:style/Theme\.Material\.Light\.""").containsMatchIn(day))
            assertTrue(name, Regex("""name="$name" parent="@android:style/Theme\.Material\.(NoActionBar|Dialog\.NoActionBar)"""").containsMatchIn(night))
        }
        val manifest = File("src/main/AndroidManifest.xml").readText()
        assertTrue(manifest.contains("android:theme=\"@style/Theme.Ranyar\""))
        assertTrue(manifest.contains("android:theme=\"@style/Theme.Ranyar.Dialog\""))
        assertFalse(manifest.contains("@android:style/Theme.Material.Light"))
    }
}
