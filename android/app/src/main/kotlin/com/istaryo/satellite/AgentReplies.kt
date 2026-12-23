package com.istaryo.satellite

import java.util.UUID
import org.json.JSONObject

/** The replies the page waits for, each under the random token its agent
 * action's prompt was answered with, so the page never blocks on the action
 * (ADR 0574). A token takes one reply; a page that left takes none with it.
 * Every call belongs to the main thread. */
internal class AgentReplies(private val newToken: () -> String = { UUID.randomUUID().toString() }) {
    private val unconfirmed = mutableSetOf<String>()
    private val running = mutableSetOf<String>()
    private val held = mutableListOf<String>()
    private var suspended = false

    /** A token for an action Android is about to confirm. */
    fun ask(): String = newToken().also { unconfirmed.add(it) }

    /** The person confirmed it: it runs until its reply. */
    fun confirmed(token: String) {
        if (unconfirmed.remove(token)) running.add(token)
    }

    /** The script that gives the page `reply` (null: not confirmed), or null when
     * nothing waits for it, or the page is hidden and gets it from [resume]. */
    fun reply(token: String, reply: String?): String? {
        if (!unconfirmed.remove(token) && !running.remove(token)) return null
        val script = script(token, reply)
        if (!suspended) return script
        held.add(script)
        return null
    }

    /** The page is hidden behind a file picker: keep its replies. The confirmations
     * still open were canceled with it, so those actions never run. */
    fun suspend() {
        suspended = true
        unconfirmed.toList().forEach { reply(it, null) }
    }

    /** The page shows again: the scripts for what was replied meanwhile. */
    fun resume(): List<String> {
        suspended = false
        return held.toList().also { held.clear() }
    }

    /** The page left the screen: nothing waits any more. */
    fun clear() {
        unconfirmed.clear()
        running.clear()
        held.clear()
        suspended = false
    }

    /** `nativeAction` in agents.tsx listens for this event. The reply travels as a quoted string, never as code. */
    private fun script(token: String, reply: String?) =
        "dispatchEvent(new CustomEvent('ranyar-agent-reply',{detail:{token:${JSONObject.quote(token)}," +
            "reply:${reply?.let(JSONObject::quote)}}}))"
}
