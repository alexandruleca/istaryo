package com.istaryo.satellite

import android.annotation.SuppressLint
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.ActivityNotFoundException
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.ServiceInfo
import android.graphics.drawable.Icon
import android.media.AudioFormat
import android.media.AudioManager
import android.media.AudioRecord
import android.media.AudioRecordingConfiguration
import android.media.MediaRecorder
import android.media.ToneGenerator
import android.media.audiofx.AcousticEchoCanceler
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.ParcelFileDescriptor
import android.os.PowerManager
import android.os.Process
import android.service.voice.VoiceInteractionService
import android.service.voice.VoiceInteractionSession
import android.service.voice.VoiceInteractionSessionService
import android.speech.RecognitionListener
import android.speech.RecognitionService
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import android.system.ErrnoException
import android.system.Os
import android.system.OsConstants
import android.util.Log
import java.io.IOException
import java.nio.ByteBuffer
import java.nio.ByteOrder

/** Listens for "Listen Echo" while the device charges (ADR 0647). Android keeps it bound while Ranyar is the default
 * assistant, and lets only such a service open the microphone from the background; its notification says so.
 *
 * [Ear] finds speech in the sound. Android's own recognizer, on the device, writes down the first words of each burst,
 * and what does not begin with the phrase is forgotten. Without Ranyar's PIN, Echo sets a timer or changes the lights
 * or the heating and nothing else: any other question waits, in memory, until Ranyar is unlocked. */
@SuppressLint("NewApi") // The manifest enables it from Android 13 on.
class ListenEchoService : VoiceInteractionService() {
    private lateinit var audio: AudioManager
    private lateinit var voice: Voice
    private var ear: Ear? = null
    private var wake: PowerManager.WakeLock? = null
    private var recognizer: SpeechRecognizer? = null
    private var burst: Burst? = null
    // The phrase came alone just now: the next words are the question.
    private var called = false
    private var ready = false
    private var others = false

    private val power = object : BroadcastReceiver() {
        override fun onReceive(context: Context, intent: Intent) = review()
    }

    // Talk, dictation, a meeting's recording, a call or any other app: the microphone is theirs while they use it.
    private val recordings = object : AudioManager.AudioRecordingCallback() {
        override fun onRecordingConfigChanged(configs: List<AudioRecordingConfiguration>) {
            others = configs.any { it.clientAudioSessionId != ear?.session }
            // Our own recording may still be listed for a moment after it closed.
            main.removeCallbacks(resume)
            if (others) deafen() else main.postDelayed(resume, RESUME_MS)
        }
    }
    private val resume = Runnable(::listen)
    private val forget = Runnable {
        called = false
        EchoSession.go()
    }

    /** The person chose Ranyar as the assistant, or the device started with it. */
    override fun onReady() {
        super.onReady()
        audio = getSystemService(AudioManager::class.java)
        voice = Voice(this)
        running = this
        ready = true
        // Ranyar never asks Android for what is on the screen.
        setDisabledShowContext(VoiceInteractionSession.SHOW_WITH_ASSIST or VoiceInteractionSession.SHOW_WITH_SCREENSHOT)
        registerReceiver(power, IntentFilter(Intent.ACTION_POWER_CONNECTED).apply { addAction(Intent.ACTION_POWER_DISCONNECTED) },
            RECEIVER_NOT_EXPORTED)
        audio.registerAudioRecordingCallback(recordings, main)
        review()
    }

    /** The person chose another assistant. */
    override fun onShutdown() {
        leave()
        super.onShutdown()
    }

    override fun onDestroy() {
        leave()
        super.onDestroy()
    }

    private fun leave() {
        if (!ready) return
        rest()
        ready = false
        running = null
        unregisterReceiver(power)
        audio.unregisterAudioRecordingCallback(recordings)
    }

    private fun wanted() = ready && ListenEcho.on(this) && ListenEcho.available(this) && ListenEcho.microphone(this) && ListenEcho.charging(this)

    /** Something it depends on may have changed. */
    private fun review() {
        if (!wanted()) return rest()
        if (listening) return
        try {
            startService(Intent(this, ListenEchoService::class.java))
        } catch (error: IllegalStateException) {
            Log.w(TAG, "\"Listen Echo\" could not start (${error.javaClass.simpleName})")
        }
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == OFF) ListenEcho.turn(this, false)
        if (!wanted()) rest() else if (!listening) try {
            startForeground(ID, notification(), ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE)
            listening = true
            problem = ""
            others = audio.activeRecordingConfigurations.isNotEmpty()
            listen()
        } catch (error: RuntimeException) {
            Log.w(TAG, "\"Listen Echo\" could not stay (${error.javaClass.simpleName})")
            rest()
        }
        return START_NOT_STICKY
    }

    /** Closes the microphone and takes the notification away. */
    private fun rest() {
        deafen()
        recognizer?.destroy()
        recognizer = null
        if (ready) voice.close()
        if (listening) stopForeground(STOP_FOREGROUND_REMOVE)
        listening = false
        stopSelf()
    }

    private fun listen() {
        if (!listening || others || ear != null) return
        val made = Ear.open(::heard) ?: return failed()
        wake = getSystemService(PowerManager::class.java).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "istaryo:listen-echo")
            .apply { acquire() }
        ear = made
        made.start()
    }

    private fun deafen() {
        main.removeCallbacks(resume)
        main.removeCallbacks(forget)
        val waited = called
        called = false
        drop()
        ear?.close()
        ear = null
        wake?.let { if (it.isHeld) it.release() }
        wake = null
        if (waited) EchoSession.go()
    }

    /** What [Ear] tells of a burst, on the main thread. */
    private fun heard(from: Ear, of: Burst, news: Ear.News) {
        if (from !== ear) {
            of.close()
            return of.free()
        }
        when (news) {
            Ear.News.BEGAN -> begin(of)
            Ear.News.LONG_ENOUGH -> judge(of)
            // The recognizer says its last words once its sound ends; without them, what came so far counts.
            Ear.News.ENDED -> main.postDelayed({ judge(of, over = true) }, LAST_WORDS_MS)
            Ear.News.FAILED -> failed()
        }
    }

    private fun failed() {
        rest()
        problem = "The microphone could not record. Ranyar tries again by itself."
        main.postDelayed(::review, RETRY_MS)
    }

    private fun begin(next: Burst) {
        burst?.let { judge(it, over = true) }  // Its last words had not come yet.
        burst = next
        main.removeCallbacks(forget)  // The question has begun.
        val recognizer = recognizer ?: SpeechRecognizer.createOnDeviceSpeechRecognizer(this).also { recognizer = it }
        recognizer.setRecognitionListener(object : RecognitionListener {
            override fun onPartialResults(partialResults: Bundle) {
                take(partialResults)
                judge(next)
            }
            override fun onResults(results: Bundle) {
                take(results)
                judge(next, over = true)
            }
            override fun onError(error: Int) {
                if (burst !== next) return
                when (error) {
                    SpeechRecognizer.ERROR_LANGUAGE_NOT_SUPPORTED, SpeechRecognizer.ERROR_LANGUAGE_UNAVAILABLE -> {
                        recognizer.triggerModelDownload(request())
                        problem = "Android has no English speech pack on this device yet. Allow its download, then turn this on again."
                        ListenEcho.turn(this@ListenEchoService, false)
                    }
                    // Its last words were the partial ones.
                    SpeechRecognizer.ERROR_NO_MATCH, SpeechRecognizer.ERROR_SPEECH_TIMEOUT -> judge(next, over = true)
                    else -> {
                        Log.w(TAG, "The recognizer stopped (error $error)")
                        judge(next, over = true)
                        recognizer.destroy()
                        if (this@ListenEchoService.recognizer === recognizer) this@ListenEchoService.recognizer = null
                    }
                }
            }
            override fun onReadyForSpeech(params: Bundle?) {}
            override fun onBeginningOfSpeech() {}
            override fun onRmsChanged(rmsdB: Float) {}
            override fun onBufferReceived(buffer: ByteArray?) {}
            override fun onEndOfSpeech() {}
            override fun onEvent(eventType: Int, params: Bundle?) {}

            // Android's own often gives its words only as partial ones, and an empty result.
            private fun take(results: Bundle) {
                val text = results.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)?.firstOrNull().orEmpty().trim()
                if (text.isNotEmpty()) next.text = text
            }
        })
        recognizer.startListening(request().putExtra(RecognizerIntent.EXTRA_AUDIO_SOURCE, next.sound))
    }

    private fun request() = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
        .putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
        .putExtra(RecognizerIntent.EXTRA_LANGUAGE, "en-US")  // The phrase and the commands are English.
        .putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 1)
        .putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true)
        .putStringArrayListExtra(RecognizerIntent.EXTRA_BIASING_STRINGS, arrayListOf("Listen Echo", "Echo"))
        .putExtra(RecognizerIntent.EXTRA_AUDIO_SOURCE_SAMPLING_RATE, Ear.RATE)
        .putExtra(RecognizerIntent.EXTRA_AUDIO_SOURCE_CHANNEL_COUNT, 1)
        .putExtra(RecognizerIntent.EXTRA_AUDIO_SOURCE_ENCODING, AudioFormat.ENCODING_PCM_16BIT)

    private fun judge(of: Burst, over: Boolean = false) {
        if (burst !== of) return
        val heard = Heard.of(of.text, of.ms, over, called)
        if (heard == Heard.More) return
        when (heard) {
            is Heard.Asked -> {
                called = false
                main.post { answer(heard.question) }
            }
            Heard.Called -> {
                called = true
                of.again = true
                chime()
                voice.prepare()
                main.postDelayed(forget, QUESTION_MS)
                if (EchoSession.fits(this)) showSession(Bundle(), 0)
            }
            // A cough after the phrase does not end the wait for the question.
            else -> if (called) main.postDelayed(forget, QUESTION_MS)
        }
        drop()
    }

    private fun drop() {
        val last = burst ?: return
        burst = null
        recognizer?.cancel()
        last.close()
        // A recognizer still being started has yet to take its own copy of this end.
        main.postDelayed(last::free, FREE_MS)
    }

    private fun chime() {
        val tone = ToneGenerator(AudioManager.STREAM_MUSIC, 60)
        tone.startTone(ToneGenerator.TONE_PROP_ACK, 150)
        main.postDelayed(tone::release, 400)
    }

    /** The short list Echo does without Ranyar's PIN, then Ranyar itself. */
    private fun answer(question: String) {
        if (WakePhrase.nothing(question)) return EchoSession.leave()
        (application as IstaryoApp).lights.hear(question) { said ->
            if (!listening) return@hear
            val done = said ?: TimerOrder.of(question)?.set(this)
            when {
                EchoSession.fits(this) -> show(question, done)
                done != null -> speak(done)
                else -> open(question)
            }
        }
    }

    /** Echo comes over the app in use, to say what was [done] or to answer. Should its window not come, all goes on without it. */
    private fun show(question: String, done: String?) {
        val kept = ListenEcho.asked.keep(question, done)
        showSession(Bundle(), 0)
        main.postDelayed({
            if (ListenEcho.asked.drop(kept)) if (done != null) speak(done) else open(question)
        }, WINDOW_MS)
    }

    /** What Echo asks back, such as which room, is answered without the phrase. */
    private fun speak(text: String) = voice.speak(text) {
        if (!listening || !(application as IstaryoApp).lights.asks) return@speak
        called = true
        main.postDelayed(forget, QUESTION_MS)
    }

    /** Ranyar answers it, once it is unlocked. */
    private fun open(question: String) {
        val app = application as IstaryoApp
        ListenEcho.asked.keep(question)
        startActivity(QuickAction.intent(this, QuickAction.TALK))
        if (!app.screen.visible || !app.pin.open()) voice.speak("Unlock Ranyar, and I will answer.")
    }

    private fun notification(): Notification {
        val channel = NotificationChannel(CHANNEL, getString(R.string.listen_echo_channel), NotificationManager.IMPORTANCE_LOW)
        getSystemService(NotificationManager::class.java).createNotificationChannel(channel)
        val off = PendingIntent.getService(this, 0, Intent(this, ListenEchoService::class.java).setAction(OFF), PendingIntent.FLAG_IMMUTABLE)
        val open = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE)
        return Notification.Builder(this, CHANNEL)
            .setSmallIcon(R.drawable.ic_notification)
            .setContentTitle(getString(R.string.listen_echo_on))
            .setContentText(getString(R.string.listen_echo_on_text))
            .setShowWhen(false)
            .setOngoing(true)
            .setContentIntent(open)
            .addAction(Notification.Action.Builder(null as Icon?, getString(R.string.listen_echo_turn_off), off).build())
            .build()
    }

    companion object {
        private const val TAG = "Istaryo"
        private const val ID = 5
        private const val CHANNEL = "listen-echo"
        private const val OFF = "com.istaryo.satellite.LISTEN_ECHO_OFF"
        private const val RESUME_MS = 700L
        private const val LAST_WORDS_MS = 2_500L
        private const val QUESTION_MS = 7_000L
        private const val FREE_MS = 5_000L
        private const val WINDOW_MS = 3_000L
        private const val RETRY_MS = 60_000L

        private val main = Handler(Looper.getMainLooper())
        private var running: ListenEchoService? = null

        /** The notification shows, whether or not another app holds the microphone just now. */
        var listening = false
            private set

        /** The phrase came alone just now, and the service still listens for the question. */
        val expects get() = running?.run { called && ear != null } == true

        /** Why it stopped by itself. */
        var problem = ""
            private set

        /** The person turned it on or off, or allowed the microphone. */
        fun follow() {
            running?.review()
        }
    }
}

/** One burst of speech on its way to the recognizer, which reads [sound]. */
internal class Burst private constructor(val sound: ParcelFileDescriptor, private val end: ParcelFileDescriptor) {
    /** The words so far. Main thread only. */
    var text = ""
    /** It was the phrase alone: what the person says right after it is a burst of its own. */
    @Volatile var again = false
    @Volatile var ms = 0
        private set
    private var closed = false
    private val bytes = ByteBuffer.allocate(SoundGate.FRAME * 2).order(ByteOrder.LITTLE_ENDIAN)

    /** False once nobody listens to it. A recognizer that stopped reading must not hold up the microphone. */
    @Synchronized fun write(frame: ShortArray): Boolean {
        if (closed) return false
        ms += SoundGate.FRAME_MS
        bytes.clear()
        bytes.asShortBuffer().put(frame)
        return try {
            Os.write(end.fileDescriptor, bytes)
            true
        } catch (_: ErrnoException) {
            false
        } catch (_: IOException) {
            false
        }
    }

    /** The person stopped speaking, or nobody listens any more. */
    @Synchronized fun close() {
        closed = true
        runCatching { end.close() }
    }

    fun free() { runCatching { sound.close() } }

    companion object {
        fun open(): Burst {
            val (read, write) = ParcelFileDescriptor.createPipe()
            Os.fcntlInt(write.fileDescriptor, OsConstants.F_SETFL, OsConstants.O_NONBLOCK)
            return Burst(read, write)
        }
    }
}

/** The microphone, on a thread of its own. Nothing it reads is kept but the last 0.7 s, in memory. */
internal class Ear private constructor(
    private val record: AudioRecord,
    /** Also while Echo speaks. */
    private val always: Boolean,
    private val tell: (Ear, Burst, News) -> Unit,
) : Thread("istaryo-ear") {
    enum class News { BEGAN, LONG_ENOUGH, ENDED, FAILED }

    val session = record.audioSessionId
    @Volatile private var open = true

    fun close() { open = false }

    override fun run() {
        Process.setThreadPriority(Process.THREAD_PRIORITY_AUDIO)
        val gate = SoundGate()
        val frame = ShortArray(SoundGate.FRAME)
        var burst: Burst? = null
        fun say(of: Burst, news: News) = main.post { tell(this, of, news) }
        try {
            record.startRecording()
            while (open) {
                if (record.read(frame, 0, frame.size) != frame.size) {
                    if (open) say(Burst.open(), News.FAILED)
                    break
                }
                if (Voice.speaking && !always) {
                    burst?.close()
                    burst = null
                    gate.reset()
                    continue
                }
                when (gate.feed(frame)) {
                    SoundGate.Step.QUIET -> {}
                    SoundGate.Step.BEGAN -> burst = Burst.open().also { new ->
                        say(new, News.BEGAN)
                        gate.lead().forEach(new::write)
                    }
                    SoundGate.Step.GOES_ON -> burst?.let {
                        val early = it.ms <= Heard.DECIDED_MS
                        if (!it.write(frame)) {
                            if (it.again) gate.reset()
                            burst = null
                        } else if (early && it.ms > Heard.DECIDED_MS) say(it, News.LONG_ENOUGH)
                    }
                    SoundGate.Step.ENDED -> burst?.let {
                        it.close()
                        say(it, News.ENDED)
                        burst = null
                    }
                }
            }
        } finally {
            burst?.close()
            record.release()
        }
    }

    companion object {
        const val RATE = 16_000
        private val main = Handler(Looper.getMainLooper())

        /** Null when Android gives no microphone. The caller has checked the permission. In a [conversation] it
         * goes on while Echo speaks, where the device can take Echo's own voice out of the sound. */
        @SuppressLint("MissingPermission")
        fun open(tell: (Ear, Burst, News) -> Unit, conversation: Boolean = false): Ear? {
            val least = AudioRecord.getMinBufferSize(RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
            val record = try {
                AudioRecord(if (conversation) MediaRecorder.AudioSource.VOICE_COMMUNICATION else MediaRecorder.AudioSource.VOICE_RECOGNITION, RATE, AudioFormat.CHANNEL_IN_MONO,
                    AudioFormat.ENCODING_PCM_16BIT, maxOf(least, RATE))
            } catch (_: IllegalArgumentException) {
                return null
            }
            if (record.state == AudioRecord.STATE_INITIALIZED) {
                val clean = conversation && AcousticEchoCanceler.isAvailable() &&
                    AcousticEchoCanceler.create(record.audioSessionId)?.run { enabled = true; enabled } == true
                return Ear(record, clean, tell)
            }
            record.release()
            return null
        }
    }
}

/** The person held the home or power button, Android's way to its assistant, or [ListenEchoService] heard them. */
class AssistantSessions : VoiceInteractionSessionService() {
    override fun onNewSession(args: Bundle?): VoiceInteractionSession = EchoSession(this)
}

/** Android offers no assistant that names no recognizer. Ranyar has none to offer: speech stays with Android's own. */
class NoRecognizer : RecognitionService() {
    override fun onStartListening(recognizerIntent: Intent, listener: Callback) = listener.error(SpeechRecognizer.ERROR_CLIENT)
    override fun onStopListening(listener: Callback) {}
    override fun onCancel(listener: Callback) {}
}
