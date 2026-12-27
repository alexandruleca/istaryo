package com.istaryo.satellite

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.os.BatteryManager
import android.os.Handler
import android.os.Looper
import android.os.PowerManager
import android.os.SystemClock
import android.util.Log
import java.io.File
import kotlin.concurrent.thread

/** How fast Echo's own voice is with a number of threads. Also for a computer (SupertonicTest). */
internal object VoiceMeasure {
    private val PHRASES = listOf("en" to "Your next meeting starts at half past three.",
        "ro" to "Am găsit două notițe despre copia de siguranță. Cea mai nouă spune că a rulat azi-noapte.")

    private fun memory() = File("/proc/self/status").readLines().first { it.startsWith("VmRSS") }.filter(Char::isDigit).toLong() / 1024

    fun run(folder: File, threads: Int, rounds: Int = 2, say: (String) -> Unit) {
        val before = memory()
        val start = System.nanoTime()
        Supertonic(folder, threads).use { voice ->
            say("$threads threads: loaded in ${ms(start)} ms")
            repeat(rounds) {
                for ((language, phrase) in PHRASES) {
                    val from = System.nanoTime()
                    val seconds = voice.say(phrase, language, Look.ECHO.preset)!!.size.toDouble() / Supertonic.RATE
                    val took = ms(from) / 1000.0
                    say("$threads threads: $language, %.2f s of sound in %.2f s, %.2f of real time, %.1f words a second".format(
                        seconds, took, took / seconds, phrase.split(' ').size / took))
                }
            }
            say("$threads threads: ${memory() - before} MB more memory")
        }
    }

    fun ms(from: Long) = (System.nanoTime() - from) / 1_000_000
}

/** Measures the voice on a device, in about a minute and a half, and writes it to the log as "VoiceBench". */
class VoiceBench : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val app = context.app
        thread(name = "voice-bench") {
            try { measure(app) } catch (error: Exception) { say("stopped: $error") }
        }
    }

    private fun measure(app: IstaryoApp) {
        if (!app.voices.files.installed) return say("Download the voices on Devices first")
        app.voices.close()
        say("cores choose ${VoiceThreads.here()} threads; ${heat(app)}")
        for (threads in listOf(1, 2, 4)) VoiceMeasure.run(app.voices.files.folder, threads, 1, ::say)
        say("after the threads: ${heat(app)}")
        val main = Handler(Looper.getMainLooper())
        lateinit var voice: Voice
        for (kind in listOf("cold", "warm")) {
            val from = System.nanoTime()
            main.post {
                if (kind == "cold") voice = Voice(app)
                voice.speak("You have two meetings today. The first one starts at nine in the big room, and the second one at half past three.")
            }
            while (Voice.level == 0f && VoiceMeasure.ms(from) < 20_000) SystemClock.sleep(2)
            say("first sound, $kind: ${VoiceMeasure.ms(from)} ms")
            SystemClock.sleep(2_500)
            main.post { voice.hush() }
            SystemClock.sleep(500)
        }
        // As a long answer would: no pause for the processor.
        val until = SystemClock.elapsedRealtime() + 40_000
        Supertonic(app.voices.files.folder, VoiceThreads.here()).use { engine ->
            var round = 0
            while (SystemClock.elapsedRealtime() < until) {
                val from = System.nanoTime()
                val seconds = engine.say("The backup ran last night at two and copied four hundred files to the other disk.", "en", "M1")!!.size / 44_100.0
                if (round++ % 4 == 0) say("without a pause, round $round: %.2f of real time".format(VoiceMeasure.ms(from) / 1000.0 / seconds))
            }
        }
        say("done; ${heat(app)}")
    }

    private fun heat(context: Context): String {
        val battery = context.registerReceiver(null, android.content.IntentFilter(Intent.ACTION_BATTERY_CHANGED))
        val power = context.getSystemService(PowerManager::class.java)
        return "battery ${(battery?.getIntExtra(BatteryManager.EXTRA_TEMPERATURE, 0) ?: 0) / 10.0} °C, thermal status ${power.currentThermalStatus}, " +
            "headroom ${power.getThermalHeadroom(0)}"
    }

    private fun say(line: String) { Log.i("VoiceBench", line) }
}
