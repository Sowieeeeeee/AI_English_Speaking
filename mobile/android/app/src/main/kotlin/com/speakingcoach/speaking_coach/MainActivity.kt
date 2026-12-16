package com.speakingcoach.speaking_coach

import android.Manifest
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
import java.io.ByteArrayOutputStream
import java.util.concurrent.atomic.AtomicBoolean
import android.util.Base64
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import kotlin.concurrent.thread
import kotlin.math.max

class MainActivity : FlutterActivity() {
    companion object {
        private const val CHANNEL = "speaking_coach/audio"
        private const val REQUEST_RECORD_AUDIO = 301
        private const val SAMPLE_RATE = 16_000
        private const val MAX_RECORD_BYTES = SAMPLE_RATE * 2 * 60
        private const val CREDENTIALS = "speaking_coach_credentials"
        private const val KEYSTORE = "AndroidKeyStore"
        private const val KEY_PREFIX = "speaking_coach_"
    }

    private lateinit var channel: MethodChannel
    private var permissionResult: MethodChannel.Result? = null
    @Volatile private var recording = false
    private var recorder: AudioRecord? = null
    private var recordThread: Thread? = null
    private var recorded = ByteArrayOutputStream()
    private var playback: AudioTrack? = null
    private var playbackRelease: AtomicBoolean? = null
    @Volatile private var playbackGeneration = 0

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        channel = MethodChannel(flutterEngine.dartExecutor.binaryMessenger, CHANNEL)
        channel.setMethodCallHandler(::handleCall)
    }

    private fun handleCall(call: MethodCall, result: MethodChannel.Result) {
        when (call.method) {
            "startRecording" -> startRecording(result)
            "stopRecording" -> result.success(stopRecording(false))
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
            "loadCredential" -> loadCredential(call, result)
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

    private fun loadCredential(call: MethodCall, result: MethodChannel.Result) {
        val provider = call.argument<String>("provider")?.trim()
        if (provider.isNullOrEmpty()) {
            result.error("INVALID_CREDENTIAL", "供应商不能为空", null)
            return
        }
        try {
            val packed = getSharedPreferences(CREDENTIALS, MODE_PRIVATE)
                .getString(provider, null) ?: run {
                result.success(null)
                return
            }
            val bytes = Base64.decode(packed, Base64.NO_WRAP)
            if (bytes.size <= 12) {
                result.error("SECURE_STORAGE", "本机密钥数据无效", null)
                return
            }
            val keyStore = KeyStore.getInstance(KEYSTORE).apply { load(null) }
            val secret = keyStore.getKey(KEY_PREFIX + provider, null) as? SecretKey
                ?: run {
                    result.error("SECURE_STORAGE", "本机密钥不可用", null)
                    return
                }
            val cipher = Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(
                Cipher.DECRYPT_MODE,
                secret,
                GCMParameterSpec(128, bytes.copyOfRange(0, 12)),
            )
            result.success(
                cipher.doFinal(bytes.copyOfRange(12, bytes.size)).toString(Charsets.UTF_8),
            )
        } catch (error: Exception) {
            result.error("SECURE_STORAGE", "读取安全凭证失败", error.javaClass.simpleName)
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
            requestPermissions(arrayOf(Manifest.permission.RECORD_AUDIO), REQUEST_RECORD_AUDIO)
            return
        }
        result.success(beginRecording())
    }

    private fun beginRecording(): Boolean {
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
            val deadline = SystemClock.elapsedRealtime() + 60_000
            while (recording && SystemClock.elapsedRealtime() < deadline) {
                val count = audioRecord.read(chunk, 0, chunk.size, AudioRecord.READ_BLOCKING)
                if (count <= 0) continue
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
        result.success(
            grantResults.firstOrNull() == PackageManager.PERMISSION_GRANTED && beginRecording(),
        )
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
