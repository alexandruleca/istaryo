package com.istaryo.satellite

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class ListenEchoTest {
    @Test fun thePhraseIsFoundTheWayRecognizersWriteIt() {
        for (text in listOf("Listen Echo", "listen ecco", "Listen, Echo!", "Listen Eko."))
            assertEquals(text, "", WakePhrase.after(text))
        assertEquals("turn off the living room lights", WakePhrase.after("Listen Echo, turn off the living room lights"))
        assertEquals("What's on my Board today?", WakePhrase.after("Listen Echo. What's on my Board today?"))
        assertEquals("open İstanbul", WakePhrase.after("Listen Echo open İstanbul"))
    }

    @Test fun otherTalkIsNotThePhrase() {
        for (text in listOf("", "Listen", "Echo", "Listen to the echo in this room", "Listen, I got it", "Did you listen to Echo?",
            "Please listen to Echo", "Listen, echoes are everywhere", "Listen Echo worker called you", "You never listen, Echo that to the others",
            "The echo in this room is terrible", "Echo, come here", "Hey Echo", "OK Echo, what's on my Board today?", "İİİİ",
            "I told them all to say listen Echo"))
            assertNull(text, WakePhrase.after(text))
    }

    @Test fun aBurstIsFollowedOnlyWhileItMayBeForEcho() {
        assertEquals(Heard.More, Heard.of("listen", 900, over = false, called = false))
        assertEquals(Heard.Nothing, Heard.of("listen to me", Heard.DECIDED_MS + 20, over = false, called = false))
        assertEquals(Heard.Nothing, Heard.of("", 400, over = true, called = false))
        // The person goes on speaking after the phrase, for as long as they like.
        assertEquals(Heard.More, Heard.of("Listen Echo turn off", 6_000, over = false, called = false))
        assertEquals(Heard.Asked("turn off the lights"), Heard.of("Listen Echo, turn off the lights", 2_000, over = true, called = false))
    }

    @Test fun thePhraseAloneMakesTheNextWordsTheQuestion() {
        assertEquals(Heard.Called, Heard.of("Listen Echo", 900, over = true, called = false))
        assertEquals(Heard.More, Heard.of("turn off", 9_000, over = false, called = true))
        assertEquals(Heard.Asked("turn off the lights"), Heard.of("turn off the lights", 1_500, over = true, called = true))
        assertEquals(Heard.Asked("turn off the lights"), Heard.of("Listen Echo turn off the lights", 1_500, over = true, called = true))
        assertEquals(Heard.Called, Heard.of("Listen Echo", 900, over = true, called = true))
        assertEquals(Heard.Nothing, Heard.of("", 300, over = true, called = true))
    }

    @Test fun neverMindAsksNothing() {
        assertTrue(WakePhrase.nothing("Never mind."))
        assertFalse(WakePhrase.nothing("stop the kitchen timer"))
    }

    @Test fun aTimerTakesItsTime() {
        for ((text, seconds) in listOf("set a timer for ten minutes" to 600, "Set a timer for 5 minutes, please" to 300,
            "start a 90 second timer" to 90, "Set a 5-minute timer" to 300, "timer for an hour" to 3600, "set a timer for half an hour" to 1800,
            "can you set a timer for one hour and thirty minutes" to 5400, "set a timer for an hour and a half" to 5400,
            "put twenty five minutes on the timer" to 1500))
            assertEquals(text, TimerOrder(seconds), TimerOrder.of(text))
    }

    @Test fun whatIsNoTimerGoesToChat() {
        for (text in listOf("how long is a ten minute timer in seconds", "set a timer", "set a timer for half", "cancel the timer",
            "set a timer for 40 hours", "remind me in ten minutes", "set a timer for ten", "set a timer for 1:30", "set a timer for one and a half hours"))
            assertNull(text, TimerOrder.of(text))
    }

    @Test fun echoSaysTheTimeItSet() {
        assertEquals("10 minutes", TimerOrder(600).spoken())
        assertEquals("1 hour, 1 minute and 5 seconds", TimerOrder(3665).spoken())
        assertEquals("1 hour and 30 minutes", TimerOrder(5400).spoken())
    }

    private fun sound(level: Double) = ShortArray(SoundGate.FRAME) { (if (it % 2 == 0) level * 32767 else -level * 32767).toInt().toShort() }

    @Test fun aBurstBeginsWithWhatCameJustBeforeAndEndsAfterAPause() {
        val gate = SoundGate()
        repeat(100) { assertEquals(SoundGate.Step.QUIET, gate.feed(sound(.002))) }
        repeat(4) { assertEquals(SoundGate.Step.QUIET, gate.feed(sound(.1))) }
        assertEquals(SoundGate.Step.BEGAN, gate.feed(sound(.1)))
        assertEquals(35, gate.lead().size)
        assertTrue(gate.lead().last().contentEquals(sound(.1)))
        // A short pause between two words does not end it.
        repeat(30) { assertEquals(SoundGate.Step.GOES_ON, gate.feed(sound(.002))) }
        assertEquals(SoundGate.Step.GOES_ON, gate.feed(sound(.1)))
        repeat(39) { assertEquals(SoundGate.Step.GOES_ON, gate.feed(sound(.002))) }
        assertEquals(SoundGate.Step.ENDED, gate.feed(sound(.002)))
        assertEquals(SoundGate.Step.QUIET, gate.feed(sound(.1)))
    }

    @Test fun aRustleFarBelowTheVoiceDoesNotHoldABurstOpen() {
        val gate = SoundGate()
        repeat(50) { gate.feed(sound(.002)) }
        repeat(20) { gate.feed(sound(.04)) }
        repeat(39) { assertEquals(SoundGate.Step.GOES_ON, gate.feed(sound(.006))) }
        assertEquals(SoundGate.Step.ENDED, gate.feed(sound(.006)))
        // On its own, the same rustle is loud enough to begin one: a soft voice sounds like that.
        repeat(4) { gate.feed(sound(.006)) }
        assertEquals(SoundGate.Step.BEGAN, gate.feed(sound(.006)))
    }

    @Test fun aKnockAndTheRoomsOwnNoiseBeginNothing() {
        val gate = SoundGate()
        repeat(3) { gate.feed(sound(.5)) }
        assertEquals(SoundGate.Step.QUIET, gate.feed(sound(.001)))
        // A fan: it grows louder slowly, and the gate learns it.
        var level = .002
        repeat(3_000) {
            assertEquals(SoundGate.Step.QUIET, gate.feed(sound(level)))
            level = minOf(.015, level * 1.0008)
        }
    }

    @Test fun aQuestionWaitsForTheUnlockButNotForLong() {
        var now = 0L
        val asked = ListenEcho.Asked { now }
        assertFalse(asked.waits)
        asked.keep("what is on my board")
        now = 60_000
        assertTrue(asked.waits)
        assertEquals(ListenEcho.Asked.Kept("what is on my board", null), asked.take())
        assertNull(asked.take())
        asked.keep("what is on my board")
        now += 120_000
        assertFalse(asked.waits)
        assertNull(asked.take())
    }

    @Test fun whatEchoDidAlreadyIsSaidOnceByItsWindowOrWithoutIt() {
        val asked = ListenEcho.Asked { 0 }
        val first = asked.keep("turn off the lights", "The lights are off.")
        assertEquals("The lights are off.", asked.take()?.said)
        assertFalse(asked.drop(first))
        val second = asked.keep("turn on the lights", "The lights are on.")
        assertTrue(asked.drop(second))
        assertNull(asked.take())
        val third = asked.keep("what is on my board")
        assertFalse(asked.drop(second))
        assertEquals(third, asked.take())
    }
}
