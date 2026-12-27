package com.istaryo.satellite

import java.io.File
import java.io.IOException
import java.net.InetAddress
import java.net.ServerSocket
import java.util.Collections
import kotlin.concurrent.thread
import org.junit.After
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class OptionalDownloadTest {
    @get:Rule val folder = TemporaryFolder()
    private val server = ServerSocket(0, 5, InetAddress.getLoopbackAddress())
    private val asked: MutableList<String> = Collections.synchronizedList(mutableListOf<String>())
    /** What each address answers, and how many bytes of it before the connection breaks. */
    private val served = mutableMapOf<String, ByteArray>()
    private var breaksAfter = Int.MAX_VALUE
    private var ranges = true

    init {
        thread(isDaemon = true) {
            while (!server.isClosed) try {
                server.accept().use { socket ->
                    val lines = generateSequence(socket.getInputStream().bufferedReader()::readLine).takeWhile { it.isNotEmpty() }.toList()
                    val path = lines.first().split(' ')[1]
                    val from = lines.firstOrNull { it.startsWith("Range: bytes=") }?.substringAfter('=')?.trimEnd('-')?.toInt() ?: 0
                    asked += "$path $from"
                    val all = served.getValue(path)
                    val start = if (ranges) from else 0
                    val status = if (start > 0) "206 Partial Content" else "200 OK"
                    socket.getOutputStream().apply {
                        write("HTTP/1.1 $status\r\nContent-Length: ${all.size - start}\r\nConnection: close\r\n\r\n".toByteArray())
                        write(all, start, minOf(breaksAfter, all.size - start))
                        flush()
                    }
                }
            } catch (_: IOException) {}
        }
    }

    @After fun close() = server.close()

    private fun pinned(name: String, bytes: ByteArray, sha256: String = Releases.hex(Releases.sha256().digest(bytes))): PinnedFile {
        served["/$name"] = bytes
        return PinnedFile(name, "http://127.0.0.1:${server.localPort}/$name", bytes.size.toLong(), sha256)
    }

    private val first = ByteArray(300_000) { (it * 7).toByte() }
    private val second = ByteArray(5_000) { (it * 3).toByte() }

    @Test fun aBrokenDownloadGoesOnWhereItStopped() {
        val list = listOf(pinned("one.bin", first), pinned("sub/two.json", second))
        val files = PinnedFiles(folder.root, list)
        breaksAfter = 100_000
        assertThrows(IOException::class.java) { files.fetch("it", { false }) {} }
        assertEquals(100_000, files.kept())
        assertFalse(files.installed)
        breaksAfter = Int.MAX_VALUE
        val progress = mutableListOf<Long>()
        files.fetch("it", { false }, progress::add)
        assertEquals(listOf("/one.bin 0", "/one.bin 100000", "/sub/two.json 0"), asked)
        assertTrue(files.installed)
        assertArrayEquals(first, files.file(list[0]).readBytes())
        assertArrayEquals(second, File(folder.root, "sub/two.json").readBytes())
        assertEquals(100_000, progress.first())
        assertEquals(305_000, progress.last())
        assertEquals(progress.sorted(), progress)
        files.fetch("it", { false }) {}
        assertEquals(3, asked.size)  // Nothing is fetched twice.
        files.remove()
        assertEquals(0, files.kept())
    }

    @Test fun aServerThatStartsOverIsReadFromItsStart() {
        val files = PinnedFiles(folder.root, listOf(pinned("one.bin", first)))
        breaksAfter = 1_000
        assertThrows(IOException::class.java) { files.fetch("it", { false }) {} }
        breaksAfter = Int.MAX_VALUE
        ranges = false
        files.fetch("it", { false }) {}
        assertTrue(files.installed)
    }

    @Test fun aFileThatIsNotTheOneExpectedIsRemoved() {
        val files = PinnedFiles(folder.root, listOf(pinned("one.bin", first, "0".repeat(64))))
        assertThrows(DownloadRefused::class.java) { files.fetch("it", { false }) {} }
        assertEquals(0, files.kept())
        assertFalse(files.installed)
    }

    @Test fun aPausedDownloadKeepsWhatItHas() {
        val files = PinnedFiles(folder.root, listOf(pinned("one.bin", first), pinned("two.bin", second)))
        var reads = 0
        files.fetch("it", { ++reads > 2 }) {}
        assertTrue(files.kept() in 1 until 300_000)
        assertFalse(files.installed)
        assertEquals(1, asked.size)
    }

    @Test fun aSizeIsWrittenAsThePageWritesIt() {
        assertEquals("399 MB", PinnedFiles.size(VoiceFiles.ALL.sumOf { it.bytes }))
        assertEquals("1.3 GB", PinnedFiles.size(ModelFiles.CHAT.bytes + ModelFiles.SEARCH.bytes))
    }

    /** The desktop's own list: requirements/runtime-manifest.json. */
    @Test fun theVoicesAreTheDesktops() {
        val manifest = org.json.JSONObject(File("../../requirements/runtime-manifest.json").readText()).getJSONObject("supertonic-3")
        val assets = manifest.getJSONObject("assets")
        for (file in VoiceFiles.ALL) {
            assertEquals(file.file, assets.getString(file.file), file.sha256)
            assertTrue(file.address.endsWith("/${manifest.getString("version")}/${file.file}"))
        }
        assertEquals(setOf("onnx/tts.json"), assets.keys().asSequence().toSet() - VoiceFiles.ALL.map { it.file }.toSet())
        assertTrue(Look.entries.all { look -> VoiceFiles.ALL.any { it.file == "voice_styles/${look.preset}.json" } })
    }
}
