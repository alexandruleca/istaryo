package com.istaryo.satellite

import android.content.Context
import org.json.JSONObject

/** How Echo shows over another app (ADR 0652): on a card at the bottom, on a stage that takes the whole screen, or in
 * the corner beside an app that stays in use. [EchoSession] and the page's satellite/echo go by it. */
internal enum class EchoPlace {
    CARD, STAGE, BESIDE;

    val id get() = name.lowercase()

    companion object {
        /** A screen this wide on its narrow side, in dp, is a tablet to Android. */
        private const val TABLET = 600

        fun of(id: String?) = entries.find { it.id == id }

        /** Until the person chooses: a tablet has room for Echo beside the app. */
        fun usual(narrowSide: Int) = if (narrowSide >= TABLET) BESIDE else CARD

        private fun prefs(context: Context) = context.getSharedPreferences("echo-place", Context.MODE_PRIVATE)

        fun chosen(context: Context) = of(prefs(context).getString("place", null))
            ?: usual(context.resources.configuration.smallestScreenWidthDp)

        /** The page's card in Settings: [action] is a place the person chose, or only asks. */
        fun card(context: Context, action: String?): String {
            of(action)?.let { prefs(context).edit().putString("place", it.id).apply() }
            return JSONObject().put("available", ListenEcho.available(context)).put("place", chosen(context).id).toString()
        }
    }
}
