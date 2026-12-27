package com.istaryo.satellite

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class EchoSessionTest {
    @Test fun itsPageGetsOnlyFilesOfTheApk() {
        assertEquals(EchoFile("satellite/echo/index.html", "text/html"), EchoFile.of("https://echo.invalid/satellite/echo/#x"))
        assertEquals(EchoFile("_next/static/chunks/a-1.js", "text/javascript"), EchoFile.of("https://echo.invalid/_next/static/chunks/a-1.js"))
        assertEquals(EchoFile("models/imprint-iris.glb", "model/gltf-binary"), EchoFile.of("https://echo.invalid/models/imprint-iris.glb"))
        for (other in listOf("https://echo.invalid/satellite/", "https://echo.invalid/_next/static/../../secret.js", "https://echo.invalid/models/other.glb",
            "https://example.com/satellite/echo/", "http://127.0.0.1:8420/api/satellite/chat", "https://echo.invalid/api/satellite/chat"))
            assertNull(other, EchoFile.of(other))
    }

    @Test fun itsPageHasTheSizeOfRanyarsOwn() {
        val page = "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\"/>"
        assertEquals(page.replace("=1\"", "=0.8\""), String(EchoFile("satellite/echo/index.html", "text/html").sized(page.toByteArray(), .8)))
        assertEquals(page, String(EchoFile("_next/static/a.js", "text/javascript").sized(page.toByteArray(), .8)))
    }

    @Test fun aTabletHasRoomForEchoBesideTheApp() {
        assertEquals(EchoPlace.BESIDE, EchoPlace.usual(753))
        assertEquals(EchoPlace.CARD, EchoPlace.usual(390))
        assertEquals(EchoPlace.STAGE, EchoPlace.of("stage"))
        assertNull(EchoPlace.of("status"))
    }

    private fun told(script: String): JSONObject {
        val head = "dispatchEvent(new CustomEvent('ranyar-answer',{detail:"
        assertTrue(script.startsWith(head) && script.endsWith("}))"))
        return JSONObject(script.removePrefix(head).removeSuffix("}))"))
    }

    @Test fun anAnswersWordsReachThePageAsDataAndNeverAsCode() {
        val line = """{"type":"token","text":"'}));alert(1)//"}"""
        assertEquals(line, told(EchoLine.event(3, line)).getString("line"))
        assertEquals(3, told(EchoLine.event(3, line)).getInt("number"))
        assertTrue(told(EchoLine.end(3, null)).run { getBoolean("done") && isNull("error") })
        assertEquals("No laptop answers.", told(EchoLine.end(3, "No laptop answers.")).getString("error"))
    }

    @Test fun theNextQuestionGoesIntoTheSameChat() {
        val chat = EchoLine.chat("""{"type":"chat","where":"home","id":"c1","device":"d1","device_name":"Workshop","title":"Board"}""")!!
        assertEquals(mapOf("where" to "home", "id" to "c1", "device" to "d1"), chat.keys().asSequence().associateWith(chat::get))
        assertEquals(false, EchoLine.chat("""{"type":"chat","where":"phone","id":"c2","device":null}""")!!.has("device"))
        assertNull(EchoLine.chat("""{"type":"token","text":"chat"}"""))
        assertNull(EchoLine.chat("not JSON"))
    }

    private var clock = 5_000_000L
    private var counts = true
    private val talk = EchoTalk({ counts }) { clock }
    private fun said(question: String, vararg lines: String) { talk.asked(question); lines.forEach(talk::heard) }
    private val joined = """{"type":"chat","where":"home","id":"c1","device":"d1"}"""

    @Test fun theNextWindowGoesOnWithTheConversation() {
        assertNull(talk.last())
        said("What did we decide?", joined, """{"type":"token","text":"Two "}""", """{"type":"status","text":"Thinking"}""", """{"type":"token","text":"gates."}""")
        assertEquals("c1", talk.chat()!!.getString("id"))
        assertEquals(listOf("What did we decide?", "Two gates."), talk.last()!!.run { listOf(getString("you"), getString("echo")) })
        clock += AppPin.OPEN_MS - 1
        talk.asked("And the second?")
        clock += AppPin.OPEN_MS - 1
        assertEquals("each question starts the half hour again", "c1", talk.chat()!!.getString("id"))
        clock += 1
        assertNull(talk.chat())
        assertNull(talk.last())
    }

    @Test fun withoutThePinNothingIsShownAndTheChatIsNotLost() {
        said("What did we decide?", joined, """{"type":"token","text":"Two gates."}""")
        counts = false
        assertNull(talk.last())
        counts = true
        assertEquals("Two gates.", talk.last()!!.getString("echo"))
        talk.clear()  // The device was locked.
        assertNull(talk.last())
        assertNull(talk.chat())
    }

    @Test fun anAnswerThatFailedDoesNotHoldTheNextQuestionToItsChat() {
        said("What did we decide?", joined, """{"type":"error","error":"That chat is no longer there"}""")
        assertNull(talk.chat())
        said("What did we decide?", joined, """{"type":"token","text":"Two"}""", """{"type":"error","error":"The laptop went away"}""")
        assertEquals("c1", talk.chat()!!.getString("id"))
    }

    @Test fun thePersonCanBeginAnother() {
        for (text in listOf("Start over", "Echo, let's start over please", "new conversation", "start a new chat", "Forget this conversation.")) assertTrue(text, EchoTalk.over(text))
        for (text in listOf("start over the coffee machine", "what is new", "new", "is there a new chat", "start a timer")) assertEquals(text, false, EchoTalk.over(text))
    }

    @Test fun echosOwnAnswerAndTheServersDoorAreRead() {
        assertEquals("Two agents work.", EchoLine.said("""{"said":"Two agents work."}"""))
        assertNull(EchoLine.said("""{"said":null}"""))
        assertEquals(EchoAnswers.Door("http://127.0.0.1:4242", "abc-_1"), EchoAnswers.Door.of("http://127.0.0.1:4242/satellite/#dashboard=abc-_1"))
    }
}
