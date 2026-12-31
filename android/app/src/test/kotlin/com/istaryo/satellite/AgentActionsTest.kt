package com.istaryo.satellite

import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test

class AgentActionsTest {
    private fun body(json: String) = JSONObject(json)

    @Test fun theConfirmationSaysHowManyFilesGoWithAMessageOrAPrompt() {
        val two = body("""{"agent":"h1","text":"","staged":{"id":"s","count":2}}""")
        assertEquals("Send this message with 2 files?", AgentActions.title("message", two))
        assertEquals("Send this prompt with 2 files?", AgentActions.title("prompt", two))
        assertEquals("Send this prompt with 1 file?",
            AgentActions.title("prompt", body("""{"text":"Look","staged":{"id":"s","count":1}}""")))
        assertEquals("Send this message?", AgentActions.title("message", body("""{"text":"Look"}""")))
        assertEquals("Send this prompt?", AgentActions.title("prompt", null))
    }

    @Test fun aCountThatIsNotOneOfFilesNamesNone() {
        // Python sends staged files only when their count is the one confirmed, so these send none.
        for (staged in listOf("""{"id":"s"}""", """{"id":"s","count":-3}""", "\"s\"", "[1,2]")) {
            val payload = body("""{"text":"x","staged":$staged}""")
            assertEquals(0, AgentActions.files(payload))
            assertEquals("Send this message?", AgentActions.title("message", payload))
        }
    }

    @Test fun otherActionsKeepTheirTitlesAndAnUnknownOneIsNotSent() {
        assertEquals("Send this answer?", AgentActions.title("answer", body("""{"prompt":"p"}""")))
        assertEquals("Stop this run?", AgentActions.title("stop", null))
        assertEquals("Stop this turn?", AgentActions.title("cancel", null))
        assertEquals("Start this session?", AgentActions.title("start", null))
        assertEquals("Allow its agents' requests without asking for 8 h more?",
            AgentActions.title("automode", body("""{"on":true,"hours":8,"extend":true}""")))
        assertEquals("Turn off automode?", AgentActions.title("automode", body("""{"on":false}""")))
        assertEquals("Copy these to another workspace?", AgentActions.title("copy", body("""{"copy":"W-1","approve":true}""")))
        for (other in listOf(body("""{"copy":"W-1","approve":false}"""), body("{}"), null))
            assertEquals("Decline this copy?", AgentActions.title("copy", other))
        assertEquals("Make this change now?", AgentActions.title("connector_change", body("""{"change":"C-1","approve":true}""")))
        for (other in listOf(body("""{"change":"C-1","approve":false}"""), body("{}"), null))
            assertEquals("Decline this change?", AgentActions.title("connector_change", other))
        assertNull(AgentActions.title("claim", null))
        assertNull(AgentActions.title(null, null))
    }

    @Test fun aStartOrAMessageWithFilesRunsOffTheSharedExecutor() {
        assertTrue(AgentActions.slow("start", null))
        assertTrue(AgentActions.slow("prompt", body("""{"staged":{"id":"s","count":6}}""")))
        assertFalse(AgentActions.slow("message", body("""{"text":"x"}""")))
        assertFalse(AgentActions.slow("answer", null))
    }

    /** What Python was asked to send (true: under the PIN), what the PIN was asked for, and what the page got. */
    private class Changed(covered: Boolean, python: (Boolean) -> String, entered: Boolean) {
        val sent = mutableListOf<Boolean>()
        val asked = mutableListOf<String>()
        val replies = mutableListOf<String?>()

        init {
            AgentActions.onLaptop(covered, { confirmed, answer -> sent += confirmed; answer(python(confirmed)) },
                { words, allowed, denied -> asked += words; if (entered) allowed() else denied() }, { replies += it })
        }
    }

    /** satellite_dispatch.change answers so (tests/test_android_satellite_dispatch.py). */
    @Test fun aDispatcherChangeTakesThePinOnlyForWhatTheLaptopSaysItTurnsOn() {
        val on = { confirmed: Boolean -> if (confirmed) """{"roles":["work"]}""" else """{"ask":"Turn on Work on Studio PC?"}""" }
        val entered = Changed(covered = false, on, entered = true)
        assertEquals(listOf("Turn on Work on Studio PC?"), entered.asked)
        assertEquals(listOf(false, true), entered.sent)
        assertEquals(listOf<String?>("""{"roles":["work"]}"""), entered.replies)

        val canceled = Changed(covered = false, on, entered = false)
        assertEquals(listOf(false), canceled.sent)
        assertEquals(listOf<String?>(null), canceled.replies)

        // While the last PIN counts, and for what only switches off or fails, nothing is asked.
        val counts = Changed(covered = true, on, entered = false)
        assertEquals(listOf(true) to emptyList<String>(), counts.sent to counts.asked)
        for (answer in listOf("""{"roles":[]}""", """{"error":"Studio PC is offline"}""")) {
            val off = Changed(covered = false, { answer }, entered = false)
            assertEquals(listOf(false) to emptyList<String>(), off.sent to off.asked)
            assertEquals(listOf<String?>(answer), off.replies)
        }
        assertNull(AgentActions.title("dispatcher", body("""{"pair":"p1","change":{"roles":[]}}""")))
    }

    /** satellite_share.create answers so (tests/test_android_satellite_share.py): it makes no link without the PIN. */
    @Test fun aPublicLinkIsMadeOnlyOnceThePinCounts() {
        val words = "Make v3 public for 24 hours from Studio PC? “Roadmap”"
        val share = { confirmed: Boolean -> if (confirmed) """{"created":{},"device":"Studio PC"}""" else """{"ask":"$words"}""" }
        val entered = Changed(covered = false, share, entered = true)
        assertEquals(listOf(false, true) to listOf(words), entered.sent to entered.asked)
        assertEquals(listOf<String?>("""{"created":{},"device":"Studio PC"}"""), entered.replies)
        val canceled = Changed(covered = false, share, entered = false)
        assertEquals(listOf(false) to listOf<String?>(null), canceled.sent to canceled.replies)
        val counts = Changed(covered = true, share, entered = false)
        assertEquals(listOf(true) to emptyList<String>(), counts.sent to counts.asked)

        // Only the function that asks for the PIN sends it, never the one that sends any action once confirmed.
        assertEquals("artifact_share", AgentActions.ON_LAPTOP["artifact-share"])
        assertNull(AgentActions.title("artifact-share", body("""{"pair":"p1","artifact":"A-1","version":"v","hours":24}""")))
        assertNull(AgentActions.ON_LAPTOP["message"])
    }
}
