package com.istaryo.satellite

import android.content.Context

/** This build has no Google Home library (android/README.md#google-home), so it has no lights. */
@Suppress("UNUSED_PARAMETER")
internal fun homeLights(context: Context): HomeLights? = null
