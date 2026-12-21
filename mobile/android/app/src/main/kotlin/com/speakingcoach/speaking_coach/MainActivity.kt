package com.speakingcoach.speaking_coach

import android.Manifest
import android.content.Intent
import android.database.Cursor
import android.content.pm.PackageManager
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.AudioTrack
import android.media.MediaRecorder
import android.os.SystemClock
import androidx.core.content.ContextCompat
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodCall
import io.flutter.plugin.common.MethodChannel
import io.flutter.plugin.common.EventChannel
import java.io.ByteArrayOutputStream
import java.util.concurrent.atomic.AtomicBoolean
import android.util.Base64
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import kotlin.concurrent.thread
import kotlin.math.max

class MainActivity : FlutterActivity() {
    companion object {
        private const val CHANNEL = "speaking_coach/audio"
        private const val FRAME_CHANNEL = "speaking_coach/audio_frames"
        private const val REQUEST_RECORD_AUDIO = 301
        private const val SAMPLE_RATE = 16_000
        private const val MAX_RECORD_BYTES = SAMPLE_RATE * 2 * 60
        private const val CREDENTIALS = "speaking_coach_credentials"
        private const val FILE_CHANNEL = "speaking_coach/files"
        private const val PICK_FILE_REQUEST = 302
        private const val KEYSTORE = "AndroidKeyStore"
        private const val KEY_PREFIX = "speaking_coach_"
    }

    private lateinit var channel: MethodChannel
    private lateinit var fileChannel: MethodChannel
    private var frameSink: EventChannel.EventSink? = null
    private var permissionResult: MethodChannel.Result? = null
    private var permissionStreaming = false
    @Volatile private var recording = false
    @Volatile private var streaming = false
    private var recorder: AudioRecord? = null
    private var recordThread: Thread? = null
    private var recorded = ByteArrayOutputStream()
    private var playback: AudioTrack? = null
    private var playbackRelease: AtomicBoolean? = null
    @Volatile private var playbackGeneration = 0
    private var fileResult: MethodChannel.Result? = null

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        channel = MethodChannel(flutterEngine.dartExecutor.binaryMessenger, CHANNEL)
        channel.setMethodCallHandler(::handleCall)
        fileChannel = MethodChannel(flutterEngine.dartExecutor.binaryMessenger, FILE_CHANNEL)
        fileChannel.setMethodCallHandler { call, result ->
            if (call.method != "pickMaterial" || fileResult != null) {
                result.notImplemented()
                return@setMethodCallHandler
            }
            fileResult = result
            val intent = Intent(Intent.ACTION_OPEN_DOCUMENT).apply {
                addCategory(Intent.CATEGORY_OPENABLE)
                type = "text/*"
                putExtra(Intent.EXTRA_MIME_TYPES, arrayOf("text/plain", "text/markdown", "application/pdf"))
            }
            startActivityForResult(intent, PICK_FILE_REQUEST)
        }
        EventChannel(flutterEngine.dartExecutor.binaryMessenger, FRAME_CHANNEL)
            .setStreamHandler(object : EventChannel.StreamHandler {
                override fun onListen(arguments: Any?, events: EventChannel.EventSink?) {
                    frameSink = events
                }

                override fun onCancel(arguments: Any?) {
                    frameSink = null
                }
            })
    }

    private fun handleCall(call: MethodCall, result: MethodChannel.Result) {
        when (call.method) {
            "startRecording" -> startRecording(result)
            "stopRecording" -> result.success(stopRecording(false))
            "startStreaming" -> startStreaming(result)
            "stopStreaming" -> {
                stopStreaming()
                result.success(null)
            }
            "cancelRecording" -> {
                cancelPendingPermission()
                stopRecording(true)
                result.success(null)
            }
            "playRecording" -> {
                val pcm = call.argument<ByteArray>("pcm")
                result.success(pcm != null && startPlayback(pcm))
            }
            "stopPlayback" -> {
                stopPlayback(true)
                result.success(null)
            }
            "hasCredential" -> result.success(hasCredential(call.argument<String>("provider")))
            "saveCredential" -> saveCredential(call, result)
            "deleteCredential" -> deleteCredential(call, result)
            else -> result.notImplemented()
        }
    }

    private fun hasCredential(provider: String?): Boolean {
        if (provider.isNullOrBlank()) return false
        return getSharedPreferences(CREDENTIALS, MODE_PRIVATE).contains(provider) &&
            try {
                KeyStore.getInstance(KEYSTORE).apply { load(null) }
                    .containsAlias(KEY_PREFIX + provider)
            } catch (_: Exception) {
                false
            }
    }

    private fun saveCredential(call: MethodCall, result: MethodChannel.Result) {
        val provider = call.argument<String>("provider")?.trim()
        val value = call.argument<String>("key")
        if (provider.isNullOrEmpty() || value.isNullOrEmpty() || value.length > 4096) {
            result.error("INVALID_CREDENTIAL", "密钥不能为空或过长", null)
            return
        }
        try {
            val alias = KEY_PREFIX + provider
            val keyStore = KeyStore.getInstance(KEYSTORE).apply { load(null) }
            if (!keyStore.containsAlias(alias)) {
                val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, KEYSTORE)
                generator.init(
                    KeyGenParameterSpec.Builder(
                        alias,
                        KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT,
                    )
                        .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                        .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                        .setUserAuthenticationRequired(false)
                        .build(),
                )
                generator.generateKey()
            }
            val secret = keyStore.getKey(alias, null) as SecretKey
            val cipher = Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(Cipher.ENCRYPT_MODE, secret)
            val packed = cipher.iv + cipher.doFinal(value.toByteArray(Charsets.UTF_8))
            getSharedPreferences(CREDENTIALS, MODE_PRIVATE).edit()
                .putString(provider, Base64.encodeToString(packed, Base64.NO_WRAP))
                .apply()
            result.success(true)
        } catch (error: Exception) {
            result.error("SECURE_STORAGE", "安全存储不可用", error.javaClass.simpleName)
        }
    }

    private fun deleteCredential(call: MethodCall, result: MethodChannel.Result) {
        val provider = call.argument<String>("provider")?.trim()
        if (provider.isNullOrEmpty()) {
            result.error("INVALID_CREDENTIAL", "供应商不能为空", null)
            return
        }
        try {
            getSharedPreferences(CREDENTIALS, MODE_PRIVATE).edit().remove(provider).apply()
            KeyStore.getInstance(KEYSTORE).apply {
                load(null)
                if (containsAlias(KEY_PREFIX + provider)) deleteEntry(KEY_PREFIX + provider)
            }
            result.success(null)
        } catch (error: Exception) {
            result.error("SECURE_STORAGE", "删除凭证失败", error.javaClass.simpleName)
        }
    }

    private fun startRecording(result: MethodChannel.Result) {
        if (recording || playback != null) {
            result.success(false)
            return
        }
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) !=
            PackageManager.PERMISSION_GRANTED) {
            permissionResult = result
            permissionStreaming = false
            requestPermissions(arrayOf(Manifest.permission.RECORD_AUDIO), REQUEST_RECORD_AUDIO)
            return
        }
        result.success(beginRecording(false))
    }

    private fun startStreaming(result: MethodChannel.Result) {
        if (recording || playback != null) {
            result.success(false)
            return
        }
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) !=
            PackageManager.PERMISSION_GRANTED) {
            permissionResult = result
            permissionStreaming = true
            requestPermissions(arrayOf(Manifest.permission.RECORD_AUDIO), REQUEST_RECORD_AUDIO)
            return
        }
        result.success(beginRecording(true))
    }

    private fun beginRecording(streamFrames: Boolean): Boolean {
        val minimum = AudioRecord.getMinBufferSize(
            SAMPLE_RATE,
            AudioFormat.CHANNEL_IN_MONO,
            AudioFormat.ENCODING_PCM_16BIT,
        )
        if (minimum <= 0) return false
        val bufferSize = max(minimum * 2, 4096)
        val audioRecord = try {
            AudioRecord(
                MediaRecorder.AudioSource.VOICE_RECOGNITION,
                SAMPLE_RATE,
                AudioFormat.CHANNEL_IN_MONO,
                AudioFormat.ENCODING_PCM_16BIT,
                bufferSize,
            )
        } catch (_: SecurityException) {
            return false
        } catch (_: IllegalArgumentException) {
            return false
        }
        if (audioRecord.state != AudioRecord.STATE_INITIALIZED) {
            audioRecord.release()
            return false
        }
        recorded = ByteArrayOutputStream(MAX_RECORD_BYTES)
        recorder = audioRecord
        streaming = streamFrames
        recording = true
        try {
            audioRecord.startRecording()
        } catch (_: IllegalStateException) {
            recording = false
            recorder = null
            audioRecord.release()
            return false
        }
        recordThread = thread(name = "speaking-coach-record") {
            val chunk = ByteArray(4096)
            val deadline = if (streamFrames) Long.MAX_VALUE else SystemClock.elapsedRealtime() + 60_000
            while (recording && SystemClock.elapsedRealtime() < deadline) {
                val count = audioRecord.read(chunk, 0, chunk.size, AudioRecord.READ_BLOCKING)
                if (count <= 0) continue
                if (streaming) {
                    val frame = chunk.copyOf(count)
                    runOnUiThread { frameSink?.success(frame) }
                    continue
                }
                synchronized(recorded) {
                    val room = MAX_RECORD_BYTES - recorded.size()
                    if (room <= 0) {
                        recording = false
                    } else {
                        recorded.write(chunk, 0, minOf(count, room))
                        if (count >= room) recording = false
                    }
                }
            }
        }
        return true
    }

    private fun stopRecording(discard: Boolean): ByteArray {
        val current = recorder ?: return ByteArray(0)
        recording = false
        streaming = false
        try {
            current.stop()
        } catch (_: IllegalStateException) {
            // The record thread may have reached the limit already.
        }
        try {
            recordThread?.join(500)
        } catch (_: InterruptedException) {
            Thread.currentThread().interrupt()
        }
        current.release()
        recorder = null
        recordThread = null
        if (discard) {
            synchronized(recorded) { recorded.reset() }
            return ByteArray(0)
        }
        return synchronized(recorded) { recorded.toByteArray() }
    }

    private fun stopStreaming() {
        streaming = false
        if (recording) stopRecording(true)
    }

    private fun startPlayback(pcm: ByteArray): Boolean {
        stopPlayback(true)
        val minimum = AudioTrack.getMinBufferSize(
            SAMPLE_RATE,
            AudioFormat.CHANNEL_OUT_MONO,
            AudioFormat.ENCODING_PCM_16BIT,
        )
        if (minimum <= 0) return false
        val track = try {
            AudioTrack.Builder()
                .setAudioFormat(
                    AudioFormat.Builder()
                        .setSampleRate(SAMPLE_RATE)
                        .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                        .setChannelMask(AudioFormat.CHANNEL_OUT_MONO)
                        .build(),
                )
                .setBufferSizeInBytes(max(minimum * 2, 4096))
                .setTransferMode(AudioTrack.MODE_STREAM)
                .build()
        } catch (_: IllegalArgumentException) {
            return false
        }
        if (track.state != AudioTrack.STATE_INITIALIZED) {
            track.release()
            return false
        }
        val generation = ++playbackGeneration
        val released = AtomicBoolean(false)
        playback = track
        playbackRelease = released
        thread(name = "speaking-coach-playback") {
            var completed = false
            try {
                track.play()
                var offset = 0
                while (generation == playbackGeneration && offset < pcm.size) {
                    val count = track.write(pcm, offset, pcm.size - offset, AudioTrack.WRITE_BLOCKING)
                    if (count <= 0) break
                    offset += count
                }
                val totalFrames = pcm.size / 2
                val playbackDeadline = SystemClock.elapsedRealtime() +
                    (pcm.size * 1000L / (SAMPLE_RATE * 2)) + 1_000L
                while (generation == playbackGeneration &&
                    offset == pcm.size &&
                    track.playbackHeadPosition < totalFrames &&
                    SystemClock.elapsedRealtime() < playbackDeadline) {
                    Thread.sleep(10)
                }
                completed = generation == playbackGeneration &&
                    offset == pcm.size && track.playbackHeadPosition >= totalFrames
                if (generation == playbackGeneration) track.stop()
            } catch (_: IllegalStateException) {
                completed = false
            } catch (_: InterruptedException) {
                Thread.currentThread().interrupt()
                completed = false
            } finally {
                releasePlayback(track, released)
                if (generation == playbackGeneration) {
                    playback = null
                    playbackRelease = null
                    runOnUiThread {
                        channel.invokeMethod(if (completed) "playbackCompleted" else "playbackStopped", null)
                    }
                }
            }
        }
        return true
    }

    private fun stopPlayback(notify: Boolean) {
        playbackGeneration++
        val current = playback
        val released = playbackRelease
        playback = null
        playbackRelease = null
        if (current != null) {
            try {
                current.stop()
            } catch (_: IllegalStateException) {
                // It may not have reached play yet.
            }
            releasePlayback(current, released)
        }
        if (notify) channel.invokeMethod("playbackStopped", null)
    }

    private fun releasePlayback(track: AudioTrack, released: AtomicBoolean?) {
        if (released == null || released.compareAndSet(false, true)) track.release()
    }

    private fun cancelPendingPermission() {
        permissionResult?.success(false)
        permissionResult = null
        permissionStreaming = false
    }

    override fun onRequestPermissionsResult(
        requestCode: Int,
        permissions: Array<out String>,
        grantResults: IntArray,
    ) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode != REQUEST_RECORD_AUDIO) return
        val result = permissionResult ?: return
        permissionResult = null
        val streamingPermission = permissionStreaming
        permissionStreaming = false
        result.success(
            grantResults.firstOrNull() == PackageManager.PERMISSION_GRANTED &&
                beginRecording(streamingPermission),
        )
    }

    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode != PICK_FILE_REQUEST) return
        val callback = fileResult
        fileResult = null
        if (callback == null) return
        if (resultCode != RESULT_OK || data?.data == null) {
            callback.success(null)
            return
        }
        val uri = data.data!!
        try {
            val bytes = contentResolver.openInputStream(uri)?.use { stream ->
                val buffer = ByteArrayOutputStream()
                val chunk = ByteArray(8192)
                while (true) {
                    val count = stream.read(chunk)
                    if (count < 0) break
                    buffer.write(chunk, 0, count)
                    if (buffer.size() > 10 * 1024 * 1024) {
                        throw IllegalArgumentException("file too large")
                    }
                }
                buffer.toByteArray()
            } ?: ByteArray(0)
            var name = uri.lastPathSegment ?: "selected-material"
            val cursor: Cursor? = contentResolver.query(uri, arrayOf("_display_name"), null, null, null)
            cursor?.use { if (it.moveToFirst()) name = it.getString(0) }
            callback.success(mapOf("name" to name, "bytes" to bytes))
        } catch (_: Exception) {
            callback.error("FILE_READ", "无法读取资料文件", null)
        }
    }

    override fun onPause() {
        super.onPause()
        stopRecording(true)
        stopPlayback(false)
    }

    override fun onDestroy() {
        cancelPendingPermission()
        stopRecording(true)
        stopPlayback(false)
        super.onDestroy()
    }
}
