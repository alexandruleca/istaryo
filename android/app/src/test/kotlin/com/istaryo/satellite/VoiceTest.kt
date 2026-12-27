package com.istaryo.satellite

import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.Collections
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import kotlin.math.PI
import kotlin.math.sin
import org.junit.Assert.*
import org.junit.Test

class VoiceTest {
    private val heard: MutableList<String> = Collections.synchronizedList(mutableListOf<String>())

    /** Plays a piece for [ms], and notes when it begins; two at a time would be a fault. */
    private inner class Fake<T>(private val ms: Long, private val other: () -> Mouth<*>?, private val name: (T) -> String) : Mouth<T> {
        private var until = 0L
        @Synchronized override fun add(piece: T) {
            assertTrue("Both at once", other()?.idle ?: true)
            heard += name(piece)
            until = maxOf(until, System.nanoTime()) + ms * 1_000_000
        }
        override val idle @Synchronized get() = System.nanoTime() >= until
        override val level get() = if (idle) 0f else .5f
        @Synchronized override fun stop() { until = 0 }
    }

    private val android: Fake<String> = Fake(30, { own }) { "Android: $it" }
    private val own: Fake<FloatArray> = Fake(30, { android }) { "own ${it.size}" }
    private val made: MutableList<String> = Collections.synchronizedList(mutableListOf<String>())
    private val sound = FloatArray(4_410) { .5f }

    private fun reading(ready: Boolean = true, make: (String) -> FloatArray? = { sound }) =
        Reading(own, android, "en", { ready }, false) { piece, language, _ -> made += "$language: $piece"; make(piece) }

    private fun Reading.toItsEnd() {
        val done = CountDownLatch(1)
        var ends = 0
        end { ends++; done.countDown() }
        assertTrue("It did not end", done.await(5, TimeUnit.SECONDS))
        assertEquals(1, ends)
        assertFalse(sounding)
        assertEquals(0f, level)
    }

    @Test fun anAnswerIsHeardInOrderAndEndsOnce() {
        val reading = reading().apply { start() }
        reading.add("The first sentence of the answer is here. Another one that is long enough to stand on its own follows it, as it should.")
        reading.add("Acum răspunsul continuă în română.")
        reading.toItsEnd()
        assertEquals(listOf("en: The first sentence of the answer is here.",
            "en: Another one that is long enough to stand on its own follows it, as it should.", "ro: Acum răspunsul continuă în română."), made)
        val each = sound.size + (.3 * Supertonic.RATE).toInt()
        assertEquals(List(3) { "own $each" }, heard)
    }

    @Test fun withoutTheVoicesAndroidReadsTheWholeText() {
        val reading = reading(ready = false).apply { start() }
        reading.add("One sentence. And a second one.")
        reading.toItsEnd()
        assertEquals(listOf("Android: One sentence. And a second one."), heard)
        assertTrue(made.isEmpty())
    }

    @Test fun androidReadsWhatTheVoicesCannotInItsPlace() {
        val reading = reading { if ("fails" in it) null else sound }.apply { start() }
        reading.add("This one is read by the voice of the look, as it should be. " +
            "This one fails and so the other voice has to read it in its place. " +
            "Der Zug nach Berlin ist heute leider nicht mehr da, und das ist nicht gut für uns.")
        reading.add("And this is the last one, in the voice of the look again.")
        reading.toItsEnd()
        assertEquals(listOf("own", "Android:", "Android:", "own"), heard.map { it.substringBefore(' ') })
        assertEquals(3, made.size)  // The German one was never tried.
    }

    @Test fun nothingIsHeardOrEndsOnceItWasStopped() {
        val begun = CountDownLatch(1)
        val over = CountDownLatch(1)
        var ended = false
        val reading = Reading(own, android, "en", { true }, false) { _, _, stopped ->
            begun.countDown()
            while (!stopped()) Thread.sleep(1)
            sound
        }
        reading.start { over.countDown() }
        reading.add("Hello there, this is an answer.")
        reading.end { ended = true }
        assertTrue(begun.await(5, TimeUnit.SECONDS))
        reading.stop()
        assertFalse(reading.sounding)
        assertTrue("Its threads go on", over.await(5, TimeUnit.SECONDS))
        assertTrue(heard.isEmpty())
        assertFalse(ended)
    }

    @Test fun anAnswerNobodyMayHearStillEnds() {
        val reading = reading().apply { start(heard = false) }
        reading.add("In a call.")
        reading.toItsEnd()
        assertTrue(heard.isEmpty() && made.isEmpty())
    }

    @Test fun anAnswerWaitsForItsNextSentence() {
        val reading = reading().apply { start() }
        assertFalse(reading.sounding)
        reading.add("The first sentence comes alone.")
        Thread.sleep(150)
        assertFalse(reading.sounding)
        assertEquals(1, heard.size)
        reading.add("The second one comes later.")
        reading.toItsEnd()
        assertEquals(2, heard.size)
    }

    @Test fun loudnessFollowsTheSoundInStepsOf20Ms() {
        val rate = 16_000
        // 100 ms of silence, then 100 ms of a tone at a tenth of full scale.
        val pcm = ByteBuffer.allocate(2 * rate / 5).order(ByteOrder.LITTLE_ENDIAN)
        for (i in 0 until rate / 10) pcm.putShort(0)
        for (i in 0 until rate / 10) pcm.putShort((3276.7 * sin(2 * PI * 200 * i / rate)).toInt().toShort())
        val loudness = Loudness(rate)
        // Android hands the sound over in pieces of any size.
        pcm.array().toList().chunked(1000).forEach { loudness.add(it.toByteArray()) }
        assertEquals(0f, loudness.at(-1))
        assertEquals(0f, loudness.at(99))
        assertEquals(.495f, loudness.at(100), .01f)  // 0.1 / √2 × 7, the desktop's scale.
        assertEquals(.495f, loudness.at(199), .01f)
        assertEquals(0f, loudness.at(200))
    }

    @Test fun loudnessStaysWithinOne() {
        val loudness = Loudness(8_000)
        loudness.add(FloatArray(8_000 * 60) { 1f })
        assertEquals(1f, loudness.at(0))
        assertEquals(1f, loudness.at(59_999))
        assertEquals(0f, loudness.at(60_000))
    }

    @Test fun theModelsSilenceGivesWayToAPause() {
        val quiet = FloatArray(20_000) { .001f }
        val trimmed = Loudness.trimmed(quiet + sound + quiet, .1)
        val margin = Supertonic.RATE * 3 / 100
        assertEquals(sound.size + 2 * margin - 1 + Supertonic.RATE / 10, trimmed.size)
        assertEquals(.5f, trimmed[margin])
        assertTrue(trimmed.takeLast(Supertonic.RATE / 10).all { it == 0f })
        assertEquals(0, Loudness.trimmed(quiet, .1).size)
        assertEquals(sound.size + 441, Loudness.trimmed(sound, .01).size)
    }

    @Test fun theFasterCoresMakeTheVoice() {
        assertEquals(4, VoiceThreads.best(listOf(2_265L, 2_265, 3_148, 3_148, 3_148, 2_956, 2_956, 3_302)))
        assertEquals(2, VoiceThreads.best(List(6) { 2_000L } + List(2) { 2_400L }))
        assertEquals(4, VoiceThreads.best(List(8) { 0L }))  // Android does not say.
        assertEquals(1, VoiceThreads.best(listOf(1_500L)))
        assertEquals(1, VoiceThreads.best(emptyList()))
    }
}
