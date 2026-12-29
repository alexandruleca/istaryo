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
}
