package com.istaryo.satellite

import android.content.Context
import android.os.Handler
import android.os.Looper
import android.util.Log
import com.chaquo.python.PyObject
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import org.json.JSONObject

/** Asks Chat for Echo's window over other apps (ADR 0652): what Echo looks up itself comes first, then Chat, in one
 * chat for as long as the window shows. The page gets the lines of an answer and never an address or a credential.
 * Main thread only. */
internal class EchoAnswers(private val context: Context, private val deliver: (String) -> Unit) {
    private val main = Handler(Looper.getMainLooper())
    private var server: PyObject? = null
    private var asking: Asking? = null
    // The chat that keeps the conversation, as Chat's page names it to the server.
    private var chat: JSONObject? = null
    private var opened = 0

    /** The window shows. Ranyar's own links to the laptops end with its page, so the window holds them itself, and from
     * now on: a laptop is there by the time the question is. No service, since Android already runs the app for the window. */
    fun open() = hold(true)

    private fun hold(on: Boolean) = Satellite.executor.execute {
        try {
            Satellite.syncing(context).callAttr("foreground", on, "echo")
        } catch (error: Exception) {
            Log.w("Istaryo", "Echo's sync could not ${if (on) "start" else "stop"} (${error.javaClass.simpleName})")
        }
    }

    /** The caller has checked the PIN. */
    fun ask(number: Int, question: String) {
        stop()
        val mine = Asking(number, question, chat)
        asking = mine
        val current = server
        if (current != null) return mine.start(current)
        val visit = opened
        Satellite.executor.execute {
            val made = runCatching {
                Satellite.python(context).callAttr("open_dashboard", DashboardAssets(context.assets),
                    CloudKeys(context.applicationContext), 1.0, (context.applicationContext as IstaryoApp).model)
            }.getOrNull()
            main.post {
                if (visit != opened) return@post made?.let(::shut) ?: Unit
                server = made
                if (made != null) mine.start(made) else mine.over("Ranyar could not open. Try again.")
            }
        }
    }

    /** The person spoke or tapped meanwhile. */
    fun stop() {
        asking?.stop()
        asking = null
    }

    /** The window closed: the next one begins another chat. */
    fun close() {
        stop()
        opened++
        chat = null
        server?.let(::shut)
        server = null
        hold(false)
    }

    private fun shut(server: PyObject) = Satellite.executor.execute { server.callAttr("close") }

    private inner class Asking(private val number: Int, private val question: String, private val into: JSONObject?) {
        @Volatile private var stopped = false
        @Volatile private var connection: HttpURLConnection? = null

        fun start(server: PyObject) {
            if (stopped) return
            Thread({
                val problem = try {
                    val (origin, token) = Door.of(server.callAttr("url").toString())
                    val said = try {
                        post(origin, token, "ask/echo", JSONObject().put("text", question)) { EchoLine.said(it.joinToString("\n")) }
                    } catch (_: Refused) {
                        null  // A lookup that fails is one more question for Chat.
                    }
                    if (said != null) line(JSONObject().put("type", "token").put("text", said).toString())
                    else post(origin, token, "chat", JSONObject().put("message", question).put("chat", into)) { lines -> lines.forEach(::line) }
                    null
                } catch (refused: Refused) {
                    refused.message
                } catch (error: Exception) {
                    if (!stopped) Log.w("Istaryo", "Echo's answer stopped (${error.javaClass.simpleName})")
                    "Echo could not finish this answer. Try again."
                }
                main.post { over(problem) }
            }, "istaryo-echo").start()
        }

        private fun <T> post(origin: String, token: String, path: String, body: JSONObject, read: (Sequence<String>) -> T): T {
            val made = URL("$origin/api/satellite/$path").openConnection() as HttpURLConnection
            connection = made
            try {
                if (stopped) throw IOException("stopped")
                made.requestMethod = "POST"
                made.doOutput = true
                made.setRequestProperty("Content-Type", "application/json")
                made.setRequestProperty("Origin", origin)
                made.setRequestProperty("X-Imprint-Dashboard", token)
                made.outputStream.use { it.write(body.toString().toByteArray()) }
                if (made.responseCode == HttpURLConnection.HTTP_OK) return made.inputStream.bufferedReader().useLines(read)
                val why = made.errorStream?.bufferedReader()?.use { it.readText() }.orEmpty()
                throw Refused(runCatching { JSONObject(why).getString("error") }.getOrDefault("Chat could not start."))
            } finally {
                made.disconnect()
            }
        }

        private fun line(line: String) {
            if (line.isBlank()) return
            main.post {
                if (stopped) return@post
                EchoLine.chat(line)?.let { chat = it }
                deliver(EchoLine.event(number, line))
            }
        }

        fun over(problem: String?) {
            if (stopped) return
            stopped = true
            deliver(EchoLine.end(number, problem))
        }

        fun stop() {
            stopped = true
            connection?.let { Satellite.background.execute(it::disconnect) }  // The server stops writing the reply.
        }
    }

    /** The server's own words about why. */
    private class Refused(why: String) : IOException(why)

    /** The server's own address and the token that opens it, from the address of Ranyar's page. */
    internal data class Door(val origin: String, val token: String) {
        companion object {
            fun of(url: String) = Door(url.substringBefore("/satellite/"), url.substringAfter("#dashboard="))
        }
    }
}

/** One line of Chat's answer on its way to the page. The words travel as quoted JSON, never as code. */
internal object EchoLine {
    private fun tell(detail: JSONObject) = "dispatchEvent(new CustomEvent('ranyar-answer',{detail:$detail}))"

    fun event(number: Int, line: String) = tell(JSONObject().put("number", number).put("line", line))
    fun end(number: Int, problem: String?) = tell(JSONObject().put("number", number).put("done", true).put("error", problem ?: JSONObject.NULL))

    /** Echo's own answer, if it has one. */
    fun said(reply: String): String? = JSONObject(reply).run { if (isNull("said")) null else getString("said") }

    /** The chat a reply started or went on with, as the next question names it. */
    fun chat(line: String): JSONObject? {
        val event = runCatching { JSONObject(line) }.getOrNull()?.takeIf { it.optString("type") == "chat" } ?: return null
        return JSONObject().put("where", event.getString("where")).put("id", event.getString("id")).apply {
            if (!event.isNull("device")) put("device", event.getString("device"))
        }
    }
}
