package com.istaryo.satellite

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import java.io.File
import java.nio.FloatBuffer
import java.nio.LongBuffer
import java.text.Normalizer
import java.util.Random
import org.json.JSONArray
import org.json.JSONObject

/** Supertonic 3 on ONNX Runtime, step for step as its Python package 1.3.1 (MIT) runs it on the desktop, so that a
 * look has the same voice on both (imprint/supertonic_worker.py). Not for two threads at once. */
internal class Supertonic(private val folder: File, threads: Int) : AutoCloseable {
    private val text = SupertonicText(File(folder, "onnx/unicode_indexer.json").readText())
    private val styles = mutableMapOf<String, Style>()
    private val environment = OrtEnvironment.getEnvironment()
    private val sessions = mutableListOf<OrtSession>()
    private val options = OrtSession.SessionOptions().apply {
        setIntraOpNumThreads(threads)
        setInterOpNumThreads(1)
    }
    private val duration = session("duration_predictor")
    private val encoder = session("text_encoder")
    private val estimator = session("vector_estimator")
    private val vocoder = session("vocoder")

    private fun session(name: String): OrtSession = try {
        environment.createSession(File(folder, "onnx/$name.onnx").path, options).also { sessions += it }
    } catch (error: Exception) {
        close()
        throw error
    }

    private class Style(val spoken: OnnxTensor, val timed: OnnxTensor)

    private fun style(preset: String) = styles.getOrPut(preset) {
        val json = JSONObject(File(folder, "voice_styles/$preset.json").readText())
        Style(tensor(json.getJSONObject("style_ttl")), tensor(json.getJSONObject("style_dp")))
    }

    private fun tensor(style: JSONObject): OnnxTensor {
        val shape = style.getJSONArray("dims").let { dims -> LongArray(dims.length()) { dims.getLong(it) } }
        val values = FloatArray(shape.reduce(Long::times).toInt())
        var filled = 0
        fun read(from: JSONArray) {
            for (i in 0 until from.length()) (from.get(i) as? JSONArray)?.let(::read) ?: run { values[filled++] = from.getDouble(i).toFloat() }
        }
        read(style.getJSONArray("data"))
        return floats(values, *shape)
    }

    private fun floats(values: FloatArray, vararg shape: Long) = OnnxTensor.createTensor(environment, FloatBuffer.wrap(values), shape)

    /** The sound of [phrase] in the voice [preset], [RATE] samples a second. Empty when there is nothing to say in it
     * or [stopped] became true meanwhile; null when it has letters the model does not know. */
    fun say(phrase: String, language: String, preset: String, stopped: () -> Boolean = { false },
        noise: (Int) -> FloatArray = ::gaussian): FloatArray? {
        val tokens = text.tokens(phrase, language) ?: return null
        if (tokens.isEmpty()) return FloatArray(0)
        val style = style(preset)
        val open = mutableListOf<AutoCloseable>()
        fun <T : AutoCloseable> T.kept() = also { open += it }
        fun OrtSession.first(vararg inputs: Pair<String, OnnxTensor>) = run(mapOf(*inputs)).kept().get(0) as OnnxTensor
        try {
            val length = tokens.size.toLong()
            val ids = OnnxTensor.createTensor(environment, LongBuffer.wrap(tokens), longArrayOf(1, length)).kept()
            val textMask = floats(FloatArray(tokens.size) { 1f }, 1, 1, length).kept()
            val seconds = duration.first("text_ids" to ids, "style_dp" to style.timed, "text_mask" to textMask).floatBuffer.get(0) / SPEED
            check(seconds.isFinite() && seconds > 0 && seconds <= LONGEST) { "The voice asked for $seconds s" }
            if (stopped()) return FloatArray(0)
            val words = encoder.first("text_ids" to ids, "style_ttl" to style.spoken, "text_mask" to textMask)
            val steps = ((seconds * RATE).toLong() + LATENT - 1) / LATENT
            val mask = floats(FloatArray(steps.toInt()) { 1f }, 1, 1, steps).kept()
            val total = floats(floatArrayOf(STEPS.toFloat()), 1).kept()
            var latent = floats(noise(CHANNELS * steps.toInt()), 1, CHANNELS.toLong(), steps).kept()
            for (step in 0 until STEPS) {
                if (stopped()) return FloatArray(0)
                latent = estimator.first("noisy_latent" to latent, "text_emb" to words, "style_ttl" to style.spoken, "latent_mask" to mask,
                    "text_mask" to textMask, "current_step" to floats(floatArrayOf(step.toFloat()), 1).kept(), "total_step" to total)
            }
            if (stopped()) return FloatArray(0)
            val sound = vocoder.first("latent" to latent).floatBuffer
            val samples = FloatArray(minOf(sound.remaining(), Math.rint(seconds.toDouble() * RATE).toInt())).also { sound.get(it) }
            check(samples.all(Float::isFinite)) { "The voice made no sound" }
            return samples
        } finally {
            open.asReversed().forEach(AutoCloseable::close)
        }
    }

    override fun close() {
        styles.values.forEach { it.spoken.close(); it.timed.close() }
        styles.clear()
        sessions.forEach(OrtSession::close)
        sessions.clear()
        options.close()
    }

    companion object {
        const val RATE = 44_100
        private const val STEPS = 8
        private const val SPEED = 1.05f
        /** What one step of the latent stands for, in samples, and how many numbers it has (onnx/tts.json). */
        private const val LATENT = 512 * 6
        private const val CHANNELS = 24 * 6
        private const val LONGEST = 60f

        private val random = Random()
        private fun gaussian(size: Int) = FloatArray(size) { random.nextGaussian().toFloat() }

        /** Echo's robotic effect, the desktop's (voice-client.ts, ADR 0071): a 70 Hz ring modulation, lightly
         * quantized. [offset] is how many samples of the answer came before, so that the wave goes on evenly. */
        fun robot(samples: FloatArray, offset: Long = 0) {
            for (i in samples.indices) {
                val wave = .65 + .35 * Math.sin(2 * Math.PI * 70 * (offset + i) / RATE)
                samples[i] = Math.round(samples[i] * wave * 512) / 512f
            }
        }
    }
}

/** Turns a phrase into the numbers Supertonic reads, with the clean-up of its Python package in the same order.
 * [indexer] is its onnx/unicode_indexer.json: a number for each character, -1 for one it does not know. */
internal class SupertonicText(indexer: String) {
    private val numbers = JSONArray(indexer).let { all -> ShortArray(all.length()) { all.getInt(it).toShort() } }

    private fun knows(char: Int) = char < numbers.size && numbers[char] >= 0

    /** Null when the phrase has letters the model does not know; empty when nothing in it can be said. */
    fun tokens(phrase: String, language: String): LongArray? {
        val clean = clean(phrase) ?: return null
        if (clean.none(Char::isLetterOrDigit)) return LongArray(0)
        val whole = "<$language>$clean</$language>"
        return LongArray(whole.length) { numbers[whole[it].code].toLong() }
    }

    private fun clean(phrase: String): String? {
        var text = Normalizer.normalize(phrase, Normalizer.Form.NFKD).replace(EMOJI, "")
        for ((from, to) in SYMBOLS) text = text.replace(from, to)
        text = text.replace(DECORATION, "")
        for ((from, to) in SHORT_FORMS) text = text.replace(from, to)
        text = known(text) ?: return null
        text = text.replace(BEFORE_MARK, "$1").replace(TWICE, "$1").replace(SPACES, " ").trim()
        return if (ENDED.containsMatchIn(text)) text else "$text."
    }

    /** The Python package refuses a phrase with any character the model does not know. Here only a letter or a digit
     * among them does that; a Romanian opening quote becomes a plain one, and other signs are left out. */
    private fun known(text: String): String? {
        val kept = StringBuilder(text.length)
        for (char in text.codePoints()) when {
            char == ' '.code -> kept.append(' ')
            Character.isWhitespace(char) -> kept.append('\n')
            knows(char) -> kept.append(char.toChar())
            Character.isLetterOrDigit(char) -> return null
            char == '„'.code -> kept.append('"')
            char == '‚'.code || char == '‹'.code || char == '›'.code -> kept.append('\'')
            else -> kept.append(' ')
        }
        return kept.toString()
    }

    private companion object {
        val EMOJI = Regex("[\\x{1F600}-\\x{1F64F}\\x{1F300}-\\x{1F5FF}\\x{1F680}-\\x{1F6FF}\\x{1F700}-\\x{1F8FF}\\x{1F900}-\\x{1F9FF}" +
            "\\x{1FA00}-\\x{1FAFF}\\x{2600}-\\x{27BF}\\x{1F1E6}-\\x{1F1FF}]+")
        val SYMBOLS = listOf("–" to "-", "‑" to "-", "—" to "-", "¯" to " ", "_" to " ", "“" to "\"", "”" to "\"", "‘" to "'", "’" to "'",
            "´" to "'", "`" to "'", "[" to " ", "]" to " ", "|" to " ", "/" to " ", "#" to " ", "→" to " ", "←" to " ")
        val DECORATION = Regex("[♥☆♡©\\\\]")
        val SHORT_FORMS = listOf("@" to " at ", "e.g.," to "for example, ", "i.e.," to "that is, ")
        val BEFORE_MARK = Regex(" ([,.!?;:'])")
        val TWICE = Regex("([\"'`])\\1+")
        val SPACES = Regex("\\s+")
        val ENDED = Regex("[.!?;:,'\")\\]}…。」』】〉》›»]$")
    }
}
