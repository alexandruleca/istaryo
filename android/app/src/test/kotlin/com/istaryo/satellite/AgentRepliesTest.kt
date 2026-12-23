package com.istaryo.satellite

import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test

class AgentRepliesTest {
    private var made = 0
    private val replies = AgentReplies { "t${++made}" }

    private fun script(token: String, reply: String) =
        "dispatchEvent(new CustomEvent('ranyar-agent-reply',{detail:{token:\"$token\",reply:$reply}}))"

    @Test fun eachActionGetsARandomTokenOfItsOwn() {
        val random = AgentReplies()
        val tokens = List(20) { random.ask() }
        assertEquals(20, tokens.toSet().size)
        assertTrue(tokens.all { it.length == 36 })
    }

    @Test fun eachTokenTakesItsOwnReplyOnceInAnyOrder() {
        val start = replies.ask()
        replies.confirmed(start)
        val message = replies.ask()
        replies.confirmed(message)
        assertEquals(script("t2", "\"sent\""), replies.reply(message, "sent"))
        assertEquals(script("t1", "\"started\""), replies.reply(start, "started"))
        assertNull(replies.reply(start, "again"))
        assertNull(replies.reply("t9", "never asked"))
    }

    @Test fun aCanceledConfirmationRepliesNull() {
        assertEquals(script("t1", "null"), replies.reply(replies.ask(), null))
    }

    @Test fun aReplyReachesThePageAsOneQuotedString() {
        val reply = """{"error":"it's \"off\"'}}));alert(1)//\n</script>"}"""
        val quoted = JSONObject.quote(reply)
        assertEquals(script("t1", quoted), replies.reply(replies.ask(), reply))
        assertEquals(reply, JSONObject("{\"reply\":$quoted}").getString("reply"))
    }

    @Test fun aPageThatLeftGetsNoReplyAndNeitherDoesTheNextOne() {
        val token = replies.ask()
        replies.confirmed(token)
        val late = replies.ask()
        replies.confirmed(late)
        replies.suspend()
        replies.reply(token, "held")
        replies.clear()
        assertNull(replies.reply(late, "late"))
        assertEquals(emptyList<String>(), replies.resume())
        // The next page's own replies go through at once.
        replies.clear()
        assertEquals(script("t3", "\"new\""), replies.reply(replies.ask(), "new"))
    }

    @Test fun aPageHiddenBehindTheFilePickerGetsItsRepliesWhenItShowsAgain() {
        val running = replies.ask()
        replies.confirmed(running)
        replies.ask()  // its confirmation is canceled as the page hides
        replies.suspend()
        assertNull(replies.reply(running, "started"))
        assertEquals(listOf(script("t2", "null"), script("t1", "\"started\"")), replies.resume())
        assertEquals(emptyList<String>(), replies.resume())
        assertNull(replies.reply(running, "again"))
    }
}
