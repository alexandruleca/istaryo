package com.istaryo.satellite

import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.PI
import kotlin.math.sin
import org.junit.Assert.*
import org.junit.Test

class VoiceTest {
    @Test fun anAnswerIsOverOnlyWhenItsLastPieceWasRead() {
        var ends = 0
        val answer = Answer()
        answer.add(2)
        assertFalse(answer.read())
        assertTrue(answer.read())
        assertFalse(answer.over)  // More may come: the answer is still being written.
        answer.add(1)
        answer.end { ends++ }
        assertTrue(answer.complete)
        assertFalse(answer.over)
        assertTrue(answer.read())
        assertTrue(answer.over)
        answer.done()
        assertEquals(1, ends)
    }

    @Test fun anAnswerWithNothingLeftToReadIsOverAtItsEnd() {
        assertTrue(Answer().apply { end {} }.over)
        assertTrue(Answer().apply { add(1); read(); add(0); end {} }.over)
        assertNotEquals(Answer().id, Answer().id)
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
        repeat(8_000 * 60) { loudness.add(1f) }
        assertEquals(1f, loudness.at(0))
        assertEquals(1f, loudness.at(59_999))
        assertEquals(0f, loudness.at(60_000))
    }
}
