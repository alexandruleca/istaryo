package com.istaryo.satellite

import org.json.JSONObject

/** What Android asks before the app sends an agent action to a paired device (ADRs 0252, 0554),
 * and how long the action may take. A message's files wait on the phone, staged by the page; the
 * action names them by id and count, and Python sends them only if that count is theirs (ADR 0602). */
internal object AgentActions {
    /** How many staged files a message or a prompt carries. */
    fun files(body: JSONObject?): Int = body?.optJSONObject("staged")?.optInt("count")?.coerceAtLeast(0) ?: 0

    /** The confirmation's title, or null for an action the app does not send. */
    fun title(op: String?, body: JSONObject?): String? {
        val files = when (val count = files(body)) {
            0 -> ""
            1 -> " with 1 file"
            else -> " with $count files"
        }
        return when (op) {
            "answer" -> "Send this answer?"
            "message" -> "Send this message$files?"
            "prompt" -> "Send this prompt$files?"
            "stop" -> "Stop this run?"
            "cancel" -> "Stop this turn?"
            "start" -> "Start this session?"
            // The device keeps it on for the hours given, also while this phone is locked (ADR 0554).
            "automode" -> body?.takeIf { it.optBoolean("on") }?.let {
                val more = if (it.optBoolean("extend")) " more" else ""
                "Allow its agents' requests without asking for ${it.optInt("hours")} h$more?"
            } ?: "Turn off automode?"
            // The laptop checks that the list is the one the page showed (ADR 0678).
            "copy" -> if (body?.optBoolean("approve") == true) "Copy these to another workspace?" else "Decline this copy?"
            // The laptop checks that the change is the one the page showed (ADR 0702).
            "connector_change" -> if (body?.optBoolean("approve") == true) "Make this change now?" else "Decline this change?"
            else -> null
        }
    }

    /** Off the shared executor: a start may wait up to 90 s for a device to begin the session, and files
     * minutes to upload (ADRs 0596, 0602), while pairing, closing and unlock work queue there. */
    fun slow(op: String?, body: JSONObject?) = op == "start" || files(body) > 0

    /** What a laptop has to say before Android knows whether to take the PIN and for what, by the function of
     * istaryo_satellite.py that asks it: a change of its Dispatcher (ADR 0701) and a new Public link (ADR 0711). */
    val ON_LAPTOP = mapOf("dispatcher" to "dispatcher_change", "artifact-share" to "artifact_share")

    /** One of [ON_LAPTOP]. [send] hands it to Python and says whether the PIN counts for it; without one, Python asks
     * the laptop what it does there and sends only what needs none, such as switching a Dispatcher's role off. For the
     * rest it answers with the words to ask the PIN with, and it goes once [pin] has it. */
    fun onLaptop(covered: Boolean, send: (confirmed: Boolean, answer: (String) -> Unit) -> Unit,
                 pin: (words: String, allowed: () -> Unit, denied: () -> Unit) -> Unit, reply: (String?) -> Unit) =
        send(covered) { answer ->
            val words = if (covered) null else pinWords(answer)
            if (words == null) reply(answer) else pin(words, { send(true, reply) }, { reply(null) })
        }

    private fun pinWords(answer: String): String? = runCatching { JSONObject(answer).getString("ask") }.getOrNull()
        ?.filter { it >= ' ' }?.take(200)
}
