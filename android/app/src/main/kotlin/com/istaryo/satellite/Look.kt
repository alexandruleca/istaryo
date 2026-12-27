package com.istaryo.satellite

import android.content.Context

/** How Echo looks and sounds on this device: the desktop's three looks (ADR 0071). The voices and the face both go
 * by the one the person chose here. */
internal enum class Look(val title: String, val says: String, /** Its Supertonic voice. */ val preset: String, val robot: Boolean = false) {
    ECHO("Echo", "A man's voice with a robotic sound", "M1", robot = true),
    IRIS("Iris", "A woman's voice", "F1"),
    KAI("Kai", "A man's voice", "M2");

    /** As the desktop's voice.avatar names it. */
    val id get() = name.lowercase()

    companion object {
        private fun prefs(context: Context) = context.getSharedPreferences("look", Context.MODE_PRIVATE)
        fun of(id: String?) = entries.firstOrNull { it.id == id }
        fun chosen(context: Context): Look = of(prefs(context).getString("look", null)) ?: ECHO
        fun choose(context: Context, look: Look) = prefs(context).edit().putString("look", look.id).apply()
    }
}
