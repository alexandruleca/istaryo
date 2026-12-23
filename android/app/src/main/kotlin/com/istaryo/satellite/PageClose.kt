package com.istaryo.satellite

/** The end of a page the app has already hidden and locked: [remove] runs once, when the page says a
 * Note's last words are saved, or after [LIMIT_MS] whatever the page does (ADR 0593).
 * [later] runs an action on the main thread after some milliseconds. */
internal class PageClose(private val later: (Long, () -> Unit) -> Unit, private val remove: () -> Unit) {
    private var removed = false

    init { later(LIMIT_MS, ::now) }

    /** What [SAVE] returned: anything but true means that the page has nothing to wait for. */
    fun asked(answer: String?) { if (answer != "true") saved() }

    /** Not at once: a WebView must not be destroyed inside its own callback. */
    fun saved() = later(0, ::now)

    fun now() {
        if (removed) return
        removed = true
        remove()
    }

    companion object {
        const val LIMIT_MS = 1000L

        /** The prompt that says the words are saved. */
        const val SAVED = "notes-saved"

        /** evaluateJavascript cannot wait for a promise, so the page answers with a prompt. The hook is
         * there once Notes was opened (satellite/notes.tsx). */
        const val SAVE = "(() => { const save = window.ranyarSaveNotes; if (!save) return false; " +
            "save().finally(() => prompt('$SAVED', '')); return true; })()"
    }
}
