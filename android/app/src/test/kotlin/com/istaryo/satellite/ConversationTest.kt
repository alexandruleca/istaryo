package com.istaryo.satellite

import android.speech.SpeechRecognizer
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ConversationTest {
    private class PlayedEars(override var overhears: Boolean = true, private val ear: PlayedRecognizer = PlayedRecognizer()) : Ears, Recognizer by ear {
        var microphone = false
        var works = true
        val turns get() = ear.turns
        val now get() = ear.now
        val listening get() = ear.open
        override fun open(): Boolean {
            microphone = works
            return works
        }
        override fun shut() {
            microphone = false
            ear.close()
        }
    }

    private class Reader : Speaks {
        val read = mutableListOf<String>()
        var speaking = false
        var done: () -> Unit = {}
        override val level get() = if (speaking) .5f else 0f
        override var cut: () -> Unit = {}
        override fun more(text: String, last: Boolean, done: () -> Unit) {
            read += text
            speaking = true
            if (last) this.done = { speaking = false; done() }
        }
        override fun hush() { speaking = false }
    }

    private var ears = PlayedEars()
    private val reader = Reader()
    private val time = PlayedTime()
    private var screenOn = false
    private val scripts = mutableListOf<String>()
    // What the home was told to do, and its answer to it, which may take a while.
    private val home = mutableListOf<String>()
    private var slow: ((String?) -> Unit)? = null
    private fun conversation(waits: Boolean = false) = Conversation(ears, reader, { text, begins, then ->
        if ("lights" !in text) then(null) else if (begins()) {
            home += text
            if (waits) slow = then else then("The lights are off.")
        }
    },
        time::later, time::now, { screenOn = it }, { scripts += it })

    /** What the page heard since the last look, without the avatar's mouth. */
    private fun page(): List<String> = scripts.map {
        val head = "dispatchEvent(new CustomEvent('ranyar-talk',{detail:"
        assertTrue(it.startsWith(head) && it.endsWith("}))"))
        JSONObject(it.removePrefix(head).removeSuffix("}))")).also { detail -> assertEquals("t", detail.getString("token")) }
    }.filter { !it.has("level") }.map {
        when {
            it.has("state") -> it.getString("state")
            it.has("words") -> "… " + it.getString("words")
            it.has("asked") -> it.getInt("number").toString() + " " + it.getString("asked") + if (it.isNull("said")) "" else " -> " + it.getString("said")
            else -> "ended" + if (it.isNull("error")) "" else ": " + it.getString("error")
        }
    }.also { scripts.clear() }

    private fun says(text: String) {
        ears.now.partial(text)
        time.pass(Pause.after(text) + Question.LAST_WORDS_MS)
    }

    @Test fun theyTakeTurnsUntilThePersonEndsIt() {
        val talk = conversation()
        talk.start("t")
        assertTrue(talk.active && screenOn && ears.microphone)
        says("what is on my board")
        assertEquals(listOf("listening", "… what is on my board", "1 what is on my board"), page())
        talk.say(1, "Two Tasks wait.", last = false)
        talk.say(1, "One is in review.", last = true)
        assertEquals(listOf("speaking"), page())
        assertEquals(listOf("Two Tasks wait.", "One is in review."), reader.read)
        reader.done()
        assertEquals(listOf("listening"), page())
        says("thank you")
        assertEquals(listOf("… thank you", "ended"), page())
        assertFalse(talk.active || screenOn || ears.microphone || ears.listening)
    }

    @Test fun whatTheLightsAnsweredGoesWithTheWords() {
        conversation().start("t")
        says("turn off the lights")
        assertEquals("1 turn off the lights -> The lights are off.", page().last())
    }

    @Test fun thePersonInterruptsBySpeakingAndEchoDoesNotHearItself() {
        val talk = conversation()
        talk.start("t")
        says("tell me about the relay")
        talk.say(1, "The relay passes sealed messages between your devices.", last = true)
        page()
        // Its own voice, as the microphone may still hear it, and a word from the next room.
        ears.now.partial("the relay passes sealed")
        ears.now.partial("the relay passes sailed messages")
        assertTrue(reader.speaking)
        says("dinner")
        assertTrue(reader.speaking && ears.listening)
        ears.now.partial("wait what about tomorrow")
        assertFalse(reader.speaking)
        time.pass(Pause.ORDINARY + Question.LAST_WORDS_MS)
        assertEquals(listOf("interrupted", "… wait what about tomorrow", "2 wait what about tomorrow".replace("2", "3")), page())
        // What the page still had of the first answer is not read.
        talk.say(1, "They cannot be read there.", last = true)
        assertEquals(1, reader.read.size)
    }

    @Test fun goingOnBeforeTheAnswerMakesOneQuestion() {
        val talk = conversation()
        talk.start("t")
        says("what is due today")
        page()
        says("and what about tomorrow")
        assertEquals(listOf("interrupted", "… what is due today and what about tomorrow", "3 what is due today and what about tomorrow"), page())
    }

    @Test fun stopOnlySilencesIt() {
        val talk = conversation()
        talk.start("t")
        says("tell me about the relay")
        talk.say(1, "It is a long story.", last = true)
        page()
        says("stop")
        assertFalse(reader.speaking)
        assertEquals(listOf("interrupted", "… stop", "listening"), page())
        assertTrue(ears.listening)
    }

    @Test fun withoutEchoCancellingItListensOnlyInThePersonsTurn() {
        ears = PlayedEars(overhears = false)
        val talk = conversation()
        talk.start("t")
        says("tell me about the relay")
        assertFalse(ears.listening)
        talk.say(1, "It is a long story.", last = true)
        assertEquals(1, ears.turns.size)
        talk.tap()
        assertFalse(reader.speaking)
        assertTrue(ears.listening)
        assertEquals("listening", page().last())
    }

    @Test fun aLongSilenceClosesTheMicrophoneUntilATap() {
        val talk = conversation()
        talk.start("t")
        time.pass(Conversation.QUIET_MS - 1)
        assertTrue(ears.microphone)
        // A recognizer that gives up on a silence is asked again.
        ears.now.ended(SpeechRecognizer.ERROR_SPEECH_TIMEOUT)
        assertTrue(ears.listening)
        time.pass(1)
        assertEquals(listOf("listening", "resting"), page())
        assertFalse(ears.microphone || screenOn)
        assertTrue(talk.active)
        talk.tap()
        assertTrue(ears.microphone && ears.listening && screenOn)
        assertEquals(listOf("listening"), page())
    }

    @Test fun mutedItHearsNothingAndStillReads() {
        val talk = conversation()
        talk.start("t")
        says("tell me about the relay")
        talk.mute(true)
        assertFalse(ears.microphone || ears.listening)
        talk.say(1, "It is a long story.", last = true)
        assertTrue(reader.speaking)
        reader.done()
        assertFalse(ears.listening)
        time.pass(2 * Conversation.QUIET_MS)
        assertEquals("listening", page().last())
        talk.mute(false)
        assertTrue(ears.microphone && ears.listening)
    }

    @Test fun whatWasAskedBeforeTheUnlockComesFirst() {
        conversation().start("t", first = "what is on my board")
        assertEquals("1 what is on my board", page().last())
    }

    @Test fun troubleEndsItAndSaysWhy() {
        val talk = conversation()
        talk.start("t")
        ears.now.ended(SpeechRecognizer.ERROR_NETWORK)
        assertEquals("ended: Speech recognition needs the network on this phone.", page().last())
        ears.works = false
        talk.start("t")
        assertEquals("ended: The microphone could not record.", page().last())
        assertFalse(talk.active || screenOn)
    }

    @Test fun leavingEndsItQuietly() {
        val talk = conversation()
        talk.start("t")
        says("tell me about the relay")
        talk.say(1, "It is a long story.", last = true)
        page()
        talk.end(null)
        reader.done()
        time.pass(60_000)
        assertEquals(listOf("ended"), page())
        assertFalse(reader.speaking || ears.microphone)
    }

    @Test fun whatEchoDidBeforeItsWindowCameIsNotDoneAgain() {
        val talk = conversation()
        talk.start("t", "turn off the lights", "All done.")
        assertEquals(listOf("listening", "1 turn off the lights -> All done."), page())
        talk.say(1, "All done.", last = true)
        reader.done()
        page()
        talk.ask("turn on the lights", "Already on.")
        assertEquals(listOf("2 turn on the lights -> Already on."), page())
    }

    @Test fun whatTheHomeIsDoingIsNotDoneAgainWithMoreWords() {
        val talk = conversation(waits = true)
        talk.start("t")
        says("turn up the lights")
        page()
        says("in the bedroom")
        assertEquals(emptyList<String>(), page())
        slow!!("The lights are up.")
        assertEquals(listOf("1 turn up the lights -> The lights are up."), page())
        says("in the bedroom please")
        assertEquals(listOf("turn up the lights"), home)
        assertEquals(emptyList<String>(), page())
        talk.say(1, "The lights are up.", last = true)
        says("turn off the lights")
        assertEquals(listOf("turn up the lights", "turn off the lights"), home)
        page()
        // "Stop" is always heard.
        says("stop")
        assertEquals(listOf("interrupted", "… stop", "listening"), page())
    }

    @Test fun anAnswerThatACallCutsOffGivesThePersonTheirTurn() {
        val talk = conversation()
        talk.start("t")
        says("tell me about the relay")
        talk.say(1, "It is a long story.", last = false)
        page()
        reader.hush()
        reader.cut()
        assertEquals(listOf("interrupted", "listening"), page())
        talk.say(1, "It began long ago.", last = true)
        assertEquals(1, reader.read.size)
        time.pass(Conversation.QUIET_MS)
        assertEquals(listOf("resting"), page())
        reader.cut()
        assertEquals(emptyList<String>(), page())
    }

    @Test fun aQuestionIsAskedOnceMoreAfterThePin() {
        val talk = conversation()
        talk.start("t")
        says("what is on my board")
        talk.say(1, "That needs the PIN.", last = true)
        talk.mute(true)
        assertTrue(talk.muted && !ears.microphone)
        page()
        talk.mute(false)
        talk.ask("what is on my board")
        assertFalse(reader.speaking)
        assertEquals(listOf("interrupted", "3 what is on my board"), page())
        talk.end(null)
        page()
        talk.ask("what is on my board")
        assertEquals(emptyList<String>(), page())
    }
}
