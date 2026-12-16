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
import kotlin.concurrent.thread
import kotlin.math.max

class MainActivity : FlutterActivity() {
    companion object {
        private const val CHANNEL = "speaking_coach/audio"
        private const val REQUEST_RECORD_AUDIO = 301
        private const val SAMPLE_RATE = 16_000
        private const val MAX_RECORD_BYTES = SAMPLE_RATE * 2 * 60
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
            else -> result.notImplemented()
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
                completed = generation == playbackGeneration && offset == pcm.size
                if (generation == playbackGeneration) track.stop()
            } catch (_: IllegalStateException) {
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
