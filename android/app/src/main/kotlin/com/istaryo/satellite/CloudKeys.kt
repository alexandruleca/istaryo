package com.istaryo.satellite

import android.annotation.SuppressLint
import android.content.Context
import javax.crypto.SecretKey

/** The phone's own model connection for Chat while no laptop is reachable
 * (ADR 0525): its settings and key as one JSON value, sealed with a Keystore
 * key of its own. It lives in the app's private preferences, outside the
 * data folder that syncs and excluded from backups. Python reads it only
 * for a Chat turn; nothing here logs or shows it. */
@SuppressLint("UseKtx") // The app does not depend on core-ktx for its edit { } helper.
class CloudKeys(context: Context) {
    private val preferences = context.getSharedPreferences("cloud", Context.MODE_PRIVATE)
    private val key: SecretKey by lazy { keystoreKey("istaryo.cloud.v1") }

    /** Null when there is none, or when it can no longer be opened. */
    fun load(): String? = preferences.getString(ENTRY, null)?.let {
        runCatching { PairEnvelope.open(key, ENTRY, it) }.getOrNull()
    }

    fun save(value: String) {
        check(preferences.edit().putString(ENTRY, PairEnvelope.seal(key, ENTRY, value)).commit())
    }

    fun clear() {
        check(preferences.edit().remove(ENTRY).commit())
    }

    private companion object {
        const val ENTRY = "connection"
    }
}
