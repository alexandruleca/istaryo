package com.istaryo.satellite

import android.Manifest
import android.app.Activity
import android.content.ClipData
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.FileObserver
import android.provider.MediaStore
import android.util.Log
import android.webkit.ValueCallback
import androidx.activity.ComponentActivity
import androidx.activity.result.contract.ActivityResultContracts.RequestPermission
import androidx.activity.result.contract.ActivityResultContracts.StartActivityForResult
import androidx.core.content.FileProvider
import java.io.File

/** WebChromeClient reports the top URL even for a frame. Only the top document
 * gets this extra accept type. A sandboxed Artifact cannot read it or cause a
 * click to bubble into that document. Strip it before asking Android. */
internal class FileInputs(private val marker: String) {
    companion object {
        fun images(types: List<String>) = types.any { it == "*/*" || it.startsWith("image/") }
    }

    val install = """
        (() => {
          const mark = input => {
            if (input instanceof HTMLInputElement && input.type === 'file' && !input.accept.includes('$marker'))
              input.accept = [input.accept, '$marker'].filter(Boolean).join(',');
          };
          window.addEventListener('click', event => mark(event.target), true);
          // A programmatic picker can use a detached input, with no bubbling click.
          const proto = HTMLInputElement.prototype;
          for (const name of ['click', 'showPicker']) {
            const original = proto[name];
            if (original) proto[name] = function(...args) {
              mark(this);
              return original.apply(this, args);
            };
          }
        })()
    """.trimIndent()

    fun types(accept: Array<String>, byExtension: (String) -> String?): List<String>? {
        val values = accept.flatMap { it.split(',') }.map { it.trim().lowercase() }
        if (marker !in values) return null
        val types = values.filter { it != marker && it.isNotBlank() }.map {
            if (it.startsWith('.')) byExtension(it.drop(1)) ?: "*/*" else it
        }.distinct()
        return if (types.isEmpty() || "*/*" in types) listOf("*/*") else types
    }
}

/** Activity results belong to the chooser that launched them. A replacement must
 * wait for that result and discard it, even if it arrives before unlock. */
internal class FileChoices<T>(private val discard: () -> Unit) {
    private var answer: ((T?) -> Unit)? = null
    private var replacement: (() -> Unit)? = null
    private var afterUnlock: (() -> Unit)? = null
    private var locked = false
    val active get() = answer != null

    fun show(callback: (T?) -> Unit, start: () -> Unit) {
        val previous = answer
        answer = callback
        if (previous == null) start()
        else {
            replacement = start
            previous(null)
        }
    }

    fun returned(action: () -> Unit) {
        if (!active) return
        val next = replacement
        if (locked) afterUnlock = { returned(action) }
        else if (next != null) {
            discard()
            replacement = null
            next()
        } else action()
    }

    fun finish(value: T?) {
        val callback = answer
        answer = null
        replacement = null
        afterUnlock = null
        locked = false
        callback?.invoke(value)
    }

    fun suspendResult() { locked = true }

    fun resumeResult() {
        locked = false
        val action = afterUnlock
        afterUnlock = null
        action?.invoke()
    }
}

internal class AttachmentPicker(private val activity: ComponentActivity) {
    private val directory get() = File(activity.cacheDir, "captures")
    private val authority get() = activity.packageName + ".captures"
    private var types = emptyList<String>()
    private var capture: File? = null
    val choices = FileChoices<Array<Uri>> {
        capture?.delete()
        capture = null
    }
    private val reading = mutableSetOf<CaptureRead>()

    private val permission = activity.registerForActivityResult(RequestPermission()) { granted ->
        choices.returned { launch(granted) }
    }
    private val chooser = activity.registerForActivityResult(StartActivityForResult()) { result ->
        choices.returned { complete(result.resultCode == Activity.RESULT_OK, result.data) }
    }

    fun show(types: List<String>, callback: ValueCallback<Array<Uri>>) {
        choices.show(callback::onReceiveValue) {
            this.types = types
            start()
        }
    }

    private fun start() {
        try {
            val camera = FileInputs.images(types) &&
                Intent(MediaStore.ACTION_IMAGE_CAPTURE).resolveActivity(activity.packageManager) != null
            // CAMERA is already declared for the QR scanner, so capture needs the runtime grant too.
            if (camera && activity.checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED)
                permission.launch(Manifest.permission.CAMERA)
            else launch(camera)
        } catch (error: RuntimeException) {
            failed(error)
        }
    }

    private fun launch(camera: Boolean) {
        val files = Intent(Intent.ACTION_OPEN_DOCUMENT).apply {
            addCategory(Intent.CATEGORY_OPENABLE)
            type = types.singleOrNull() ?: "*/*"
            if (types.size > 1) putExtra(Intent.EXTRA_MIME_TYPES, types.toTypedArray())
            putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true)
        }
        try {
            val photo = if (camera) cameraIntent() else null
            if (photo == null) chooser.launch(files)
            else chooser.launch(Intent.createChooser(files, null).putExtra(Intent.EXTRA_INITIAL_INTENTS, arrayOf(photo)))
        } catch (error: RuntimeException) {
            failed(error)
        }
    }

    private fun failed(error: RuntimeException) {
        Log.w("Istaryo", "Could not open the file picker (${error.javaClass.simpleName})")
        complete(false, null)
    }

    private fun cameraIntent(): Intent? {
        if (!directory.isDirectory && !directory.mkdirs()) return null
        val file = try {
            File.createTempFile("photo-", ".jpg", directory)
        } catch (_: java.io.IOException) {
            return null
        }
        capture = file
        val uri = FileProvider.getUriForFile(activity, authority, file)
        return Intent(MediaStore.ACTION_IMAGE_CAPTURE).apply {
            putExtra(MediaStore.EXTRA_OUTPUT, uri)
            clipData = ClipData.newRawUri("photo", uri)
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION)
        }
    }

    private fun complete(ok: Boolean, data: Intent?) {
        val file = capture
        capture = null
        val result = try {
            if (ok) selected(file, data) else null
        } catch (error: RuntimeException) {
            // An invalid result from another app must not leave the WebView waiting.
            Log.w("Istaryo", "Could not take the selected files (${error.javaClass.simpleName})")
            null
        }
        if (result == null || file?.length() == 0L) file?.delete()
        choices.finish(result)
    }

    private fun selected(file: File?, data: Intent?): Array<Uri>? {
        val uris = mutableSetOf<Uri>()
        if (file != null && file.length() > 0) {
            uris.add(FileProvider.getUriForFile(activity, authority, file))
            // WebView reads the content URI asynchronously, after onReceiveValue.
            val observer = CaptureRead(file)
            reading.add(observer)
            observer.startWatching()
        } else {
            data?.clipData?.let { clip ->
                for (i in 0 until clip.itemCount) clip.getItemAt(i).uri?.let(uris::add)
            }
            data?.data?.let(uris::add)
            uris.removeAll { it.scheme != "content" || it.authority == authority }
        }
        return if (uris.isEmpty()) null else uris.toTypedArray()
    }

    private inner class CaptureRead(private val file: File) :
        FileObserver(file, FileObserver.ACCESS or FileObserver.CLOSE_NOWRITE) {
        private var read = false
        override fun onEvent(event: Int, path: String?) {
            // Metadata queries can open and close the descriptor without reading.
            if (event and FileObserver.ACCESS != 0) read = true
            if (read && event and FileObserver.CLOSE_NOWRITE != 0) activity.runOnUiThread { clean() }
        }

        fun clean() {
            stopWatching()
            reading.remove(this)
            file.delete()
        }
    }

    fun close() {
        complete(false, null)
        reading.toList().forEach { it.clean() }
    }

    /** If Android killed the process in the camera, its WebView callback is gone. */
    fun clearAbandonedCaptures() {
        directory.listFiles()?.forEach { it.delete() }
    }
}
