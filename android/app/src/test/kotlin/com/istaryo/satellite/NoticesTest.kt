package com.istaryo.satellite

import java.io.File
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class NoticesTest {
    /** Keeps what was posted, as Android does, also when Ranyar's process ends, and what sounded. */
    private class Shown(override var locked: Boolean = false) : Notices.Shade<String> {
        val texts = linkedMapOf<NoticeId, String>()
        var short: String? = null
        val sounded = mutableListOf<String>()
        override fun importance() = 4
        override fun texts() = texts.keys.toSet()
        override fun text(at: NoticeId, text: String, sounds: Boolean) { texts[at] = text; if (sounds) sounded += text }
        override fun short(text: String, sounds: Boolean) { short = text; if (sounds) sounded += text }
        override fun cancel(at: NoticeId) { texts.remove(at) }
        override fun cancelShort() { short = null }
    }

    private val bank = NoticeId("a", 10)
    private val bread = NoticeId("b", 10)

    @Test fun theTextAndTheShortLineStandTogetherAndTheOneThatCanBeReadSounds() {
        val shown = Shown()
        val notices = Notices(shown)
        notices.post(bank, text = "Call the bank", short = "Reminder")
        assertEquals("Reminder", shown.short)
        shown.locked = true
        notices.post(bread, text = "Buy bread", short = "Reminder")
        assertEquals(mapOf(bank to "Call the bank", bread to "Buy bread"), shown.texts)
        assertEquals("Reminder", shown.short)
        assertEquals(listOf("Call the bank", "Reminder"), shown.sounded)
    }

    @Test fun aTextThatIsToldOnceIsSilentUntilThePersonLooked() {
        for (locked in listOf(false, true)) {
            val shown = Shown(locked)
            val notices = Notices(shown)
            repeat(3) { notices.post(bank, once = true, "A visitor commented", "Something needs you") }
            assertEquals(1, shown.sounded.size)
            assertEquals(mapOf(bank to "A visitor commented"), shown.texts)
            notices.cancel(setOf(bank))
            notices.post(bank, once = true, "A visitor commented", "Something needs you")
            assertEquals(2, shown.sounded.size)
            // Every other one sounds each time.
            repeat(2) { notices.post(bread, text = "Buy bread", short = "Reminder") }
            assertEquals(4, shown.sounded.size)
        }
    }

    @Test fun theShortLineGoesWithTheLastTextHoweverThatWent() {
        val shown = Shown()
        val notices = Notices(shown)
        notices.post(bank, text = "Call the bank", short = "Reminder")
        notices.post(bread, text = "Buy bread", short = "Reminder")
        notices.cancel(setOf(bank))
        assertEquals(setOf(bread), shown.texts())
        notices.cancel()
        assertEquals("Reminder", shown.short)
        shown.texts.clear()  // The person swiped it away, and Ranyar started again for that.
        Notices(shown).cancel()
        assertEquals(null, shown.short)
        notices.post(bank, text = "Call the bank", short = "Reminder")
        notices.cancel(setOf(bank, bread))
        assertEquals(null, shown.short)
    }

    /** Android hides a private text on the lock screen only where the person set it to (T-ep5xs); a secret one always. */
    @Test fun noNotificationLeavesItsPrivateTextToAndroidsSettings() {
        val sources = File("src/main/kotlin/com/istaryo/satellite").listFiles().orEmpty().associate { it.name to it.readText() }
        for ((name, source) in sources) assertFalse(name, Regex("VISIBILITY_PRIVATE|setPublicVersion").containsMatchIn(source))
        val notices = sources.getValue("Notices.kt")
        assertEquals(3, Regex("""\.notify\(""").findAll(notices).count())
        assertTrue(Regex("""\.notify\(at\.tag, at\.id, grouped\(text, sounds\)\.setVisibility\(Notification\.VISIBILITY_SECRET\)""").containsMatchIn(notices))
        assertTrue(Regex("""\.notify\(channel, SHORT, grouped\(text, sounds\)\.setVisibility\(Notification\.VISIBILITY_PUBLIC\)""").containsMatchIn(notices))
        assertTrue("Something needs you" in sources.getValue("Push.kt").substringAfter("short = ").substringBefore("\n"))
        assertTrue("\"Istaryo\", \"Reminder\"" in sources.getValue("Alarms.kt").substringAfter("short = ").substringBefore("\n"))
        for (name in listOf("Push.kt", "Alarms.kt")) assertFalse(name, Regex("""anager\.notify\(|notifications\.notify\(""").containsMatchIn(sources.getValue(name)))
        // The others say what Ranyar does, and never what it is about.
        val fixed = setOf("SyncService.kt", "RecorderService.kt", "OrbService.kt", "ListenEchoService.kt", "Updates.kt")
        assertEquals(fixed + setOf("Push.kt", "Alarms.kt"),
            sources.filterValues { "Notification.Builder(" in it }.keys)
        for (name in fixed) for (line in Regex("""setContent(?:Title|Text)\((.*)\)""").findAll(sources.getValue(name)))
            assertTrue("$name: ${line.value}", Regex(""""[^$]*"|getString\([\w.]+\)|"\${'$'}NAME \${'$'}name is ready"|"Open \${'$'}\{context\.getString\(R\.string\.app_name\)\} to install the update"""").matches(line.groupValues[1]))
    }
}
