package com.istaryo.satellite

import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.concurrent.CountDownLatch
import java.util.zip.GZIPInputStream
import kotlin.math.abs
import kotlin.math.log10
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Assume.assumeTrue
import org.junit.Test

/** Against what the desktop's Python package makes of the same phrases (scripts/android_voice_fixture.py). */
class SupertonicTest {
    private fun file(name: String) = File(javaClass.getResource("/supertonic/$name")!!.toURI())
    private fun JSONArray.objects() = (0 until length()).map(::getJSONObject)

    /** scripts/android_voice_fixture.py's `noise`. */
    private fun noise(size: Int): FloatArray {
        var state = 1L
        return FloatArray(size) {
            var total = 0.0
            repeat(12) { state = (state * 1103515245 + 12345) % (1L shl 31); total += state / (1L shl 31).toDouble() }
            (total - 6).toFloat()
        }
    }

    private fun reader(known: JSONObject): SupertonicText {
        val numbers = IntArray(65_536) { -1 }
        for (char in known.keys()) numbers[char.toInt()] = known.getInt(char)
        return SupertonicText(numbers.joinToString(",", "[", "]"))
    }

    @Test fun aPhraseBecomesTheSameNumbersAsOnTheDesktop() {
        val fixture = JSONObject(file("tokens.json").readText())
        val reader = reader(fixture.getJSONObject("known"))
        for (row in fixture.getJSONArray("phrases").objects()) {
            val expected = row.getJSONArray("tokens").let { all -> List(all.length()) { all.getLong(it) } }
            assertEquals(row.getString("text"), expected, reader.tokens(row.getString("text"), row.getString("language"))?.toList())
        }
    }

    @Test fun whatTheDesktopRefusesIsCleanedOrLeftToAndroid() {
        val reader = reader(JSONObject(file("tokens.json").readText()).getJSONObject("known"))
        fun same(a: String, b: String) = assertEquals(a, reader.tokens(b, "ro")?.toList(), reader.tokens(a, "ro")?.toList())
        same("„Bine” a spus.", "\"Bine\" a spus.")
        same("Bine ≥ rău.", "Bine rău.")
        assertNull(reader.tokens("Это по-русски.", "en"))
        assertEquals(0, reader.tokens(" … — 🎉", "en")?.size)
    }

    @Test fun theStandInModelGivesTheSameSoundAsOnTheDesktop() {
        Supertonic(file("standin"), 1).use { voice ->
            for (row in JSONArray(file("standin.json").readText()).objects()) {
                val look = Look.valueOf(row.getString("look").uppercase())
                val sound = voice.say(row.getString("text"), row.getString("language"), look.preset, noise = ::noise)!!
                assertEquals(row.getInt("samples"), sound.size)
                val expected = row.getJSONArray("every997th")
                for (i in 0 until expected.length()) assertEquals(expected.getDouble(i).toFloat(), sound[i * 997], 1e-5f)
            }
            assertEquals(0, voice.say("Hello.", "en", "M1", stopped = { true })!!.size)
        }
    }

    /** With -PistaryoVoiceModel=DIR only: the model takes 400 MB. */
    @Test fun theRealModelGivesTheSameSoundAsOnTheDesktop() {
        val folder = System.getProperty("istaryo.voiceModel")
        assumeTrue(folder != null)
        val pcm = GZIPInputStream(file("speech.pcm.gz").inputStream()).readBytes()
        val expected = ByteBuffer.wrap(pcm).order(ByteOrder.LITTLE_ENDIAN).asShortBuffer()
        Supertonic(File(folder!!), 4).use { voice ->
            for (row in JSONArray(file("speech.json").readText()).objects()) {
                val look = Look.valueOf(row.getString("look").uppercase())
                val sound = voice.say(row.getString("text"), row.getString("language"), look.preset, noise = ::noise)!!
                assertEquals(row.getInt("samples"), sound.size)
                var worst = 0f; var signal = 0.0; var error = 0.0
                for (sample in sound) {
                    val other = expected.get() / 32767f
                    worst = maxOf(worst, abs(sample - other)); signal += other * other; error += (sample - other) * (sample - other)
                }
                val decibels = 10 * log10(signal / error)
                println("${row.getString("text")}: largest difference $worst, the desktop's sound is $decibels dB above the difference")
                assertTrue("$worst, $decibels dB", worst < .01f && decibels > 40)
            }
        }
    }

    /** With -PistaryoVoiceModel=DIR only: prints how fast it is on this computer. */
    @Test fun theRealModelIsFasterThanItsSpeech() {
        val folder = System.getProperty("istaryo.voiceModel")
        assumeTrue(folder != null)
        for (threads in listOf(1, 2, 4)) VoiceMeasure.run(File(folder!!), threads) { println(it) }
        for (threads in listOf(1, 2, 4)) for (kind in listOf("cold", "warm"))
            println("$threads threads: first sound, $kind: ${firstSound(File(folder!!), threads, kind == "warm")} ms")
    }

    /** Milliseconds from the words of an answer to the first sound for the speaker. */
    private fun firstSound(folder: File, threads: Int, warm: Boolean): Long {
        class Ear<T>(val hears: () -> Unit) : Mouth<T> {
            override fun add(piece: T) = hears()
            override val idle = true
            override val level = 0f
            override fun stop() {}
        }
        val engine = lazy { Supertonic(folder, threads) }
        if (warm) engine.value.say("Yes.", "en", "M1")
        val heard = CountDownLatch(1)
        val reading = Reading(Ear(heard::countDown), Ear {}, "en", { true }, true) { piece, language, stopped ->
            engine.value.say(piece, language, "M1", stopped)
        }
        val from = System.nanoTime()
        reading.start()
        reading.add("You have two meetings today. The first one starts at nine in the big room, and the second one at half past three.")
        reading.end { engine.value.close() }
        heard.await()
        return VoiceMeasure.ms(from)
    }

    @Test fun theRobotKeepsLengthAndItsWaveGoesOnAcrossPieces() {
        val whole = FloatArray(4_410) { .5f }.also { Supertonic.robot(it) }
        val pieces = listOf(1_000, 3_410).fold(0L to listOf<Float>()) { (at, done), size ->
            at + size to done + FloatArray(size) { .5f }.also { Supertonic.robot(it, at) }.toList()
        }.second
        assertEquals(whole.toList(), pieces)
        assertEquals(.5f, whole.max(), .002f)   // 0.65 + 0.35 of it
        assertEquals(.15f, whole.min(), .002f)  // 0.65 - 0.35
    }
}
