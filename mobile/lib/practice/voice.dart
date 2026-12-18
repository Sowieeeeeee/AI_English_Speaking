import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';

/// Short microphone clips belong to the current turn and stay in memory.
/// They are never written to the practice database by this implementation.
abstract class VoiceInput extends ChangeNotifier {
  bool get recording;
  bool get playing;

  Future<bool> startRecording();
  Future<Uint8List?> stopRecording();
  Future<void> cancelRecording();
  Future<bool> play(Uint8List pcm16);
  Future<void> stopPlayback();

  /// Native 16 kHz mono PCM frames for continuous practice.
  Stream<Uint8List> get audioFrames => const Stream<Uint8List>.empty();

  Future<bool> startStreaming() async => false;

  Future<void> stopStreaming() async {}

  Future<void> stopAll() async {
    await stopStreaming();
    await cancelRecording();
    await stopPlayback();
  }
}

/// Android's native implementation is provider independent. Other platforms
/// keep the existing text and TTS practice UI until their audio bridge exists.
class DeviceVoiceInput extends VoiceInput {
  DeviceVoiceInput() : _channel = const MethodChannel('speaking_coach/audio') {
    _channel.setMethodCallHandler(_onNativeEvent);
  }

  final MethodChannel _channel;
  final EventChannel _frameChannel = const EventChannel(
    'speaking_coach/audio_frames',
  );
  bool _recording = false;
  bool _playing = false;
  int _operation = 0;

  @override
  bool get recording => _recording;

  @override
  bool get playing => _playing;

  @override
  Stream<Uint8List> get audioFrames =>
      _frameChannel.receiveBroadcastStream().map(
        (value) => value is Uint8List
            ? value
            : Uint8List.fromList(List<int>.from(value as List<dynamic>)),
      );

  void _setRecording(bool value) {
    if (_recording == value) return;
    _recording = value;
    notifyListeners();
  }

  void _setPlaying(bool value) {
    if (_playing == value) return;
    _playing = value;
    notifyListeners();
  }

  Future<void> _onNativeEvent(MethodCall call) async {
    if (call.method == 'playbackCompleted' ||
        call.method == 'playbackStopped') {
      _setPlaying(false);
    }
  }

  @override
  Future<bool> startRecording() async {
    if (_recording || _playing) return false;
    final operation = ++_operation;
    try {
      final ok = await _channel.invokeMethod<bool>('startRecording') ?? false;
      if (operation != _operation) {
        if (ok) await _channel.invokeMethod<void>('cancelRecording');
        return false;
      }
      _setRecording(ok);
      return ok;
    } on MissingPluginException {
      return false;
    } on PlatformException {
      return false;
    }
  }

  @override
  Future<Uint8List?> stopRecording() async {
    final operation = ++_operation;
    if (!_recording) return null;
    try {
      final result = await _channel.invokeMethod<Uint8List>('stopRecording');
      _setRecording(false);
      if (operation != _operation) return null;
      return result == null || result.isEmpty ? null : result;
    } on MissingPluginException {
      _setRecording(false);
      return null;
    } on PlatformException {
      _setRecording(false);
      return null;
    }
  }

  @override
  Future<void> cancelRecording() async {
    ++_operation;
    try {
      await _channel.invokeMethod<void>('cancelRecording');
    } on MissingPluginException {
      // The desktop and iOS implementations do not expose this channel yet.
    } on PlatformException {
      // Clear the local state even when native audio has already stopped.
    } finally {
      _setRecording(false);
    }
  }

  @override
  Future<bool> startStreaming() async {
    if (_recording || _playing) return false;
    final operation = ++_operation;
    try {
      final ok = await _channel.invokeMethod<bool>('startStreaming') ?? false;
      if (operation != _operation) {
        if (ok) await _channel.invokeMethod<void>('stopStreaming');
        return false;
      }
      _setRecording(ok);
      return ok;
    } on MissingPluginException {
      return false;
    } on PlatformException {
      return false;
    }
  }

  @override
  Future<void> stopStreaming() async {
    ++_operation;
    try {
      await _channel.invokeMethod<void>('stopStreaming');
    } on MissingPluginException {
      // The platform does not expose continuous capture.
    } on PlatformException {
      // Always clear local state when native capture has already stopped.
    } finally {
      _setRecording(false);
    }
  }

  @override
  Future<bool> play(Uint8List pcm16) async {
    if (pcm16.isEmpty || _recording || _playing) return false;
    final operation = ++_operation;
    _setPlaying(true);
    try {
      final ok =
          await _channel.invokeMethod<bool>('playRecording', {'pcm': pcm16}) ??
          false;
      if (operation != _operation) {
        if (ok) await _channel.invokeMethod<void>('stopPlayback');
        _setPlaying(false);
        return false;
      }
      _setPlaying(ok);
      return ok;
    } on MissingPluginException {
      _setPlaying(false);
      return false;
    } on PlatformException {
      _setPlaying(false);
      return false;
    }
  }

  @override
  Future<void> stopPlayback() async {
    ++_operation;
    try {
      await _channel.invokeMethod<void>('stopPlayback');
    } on MissingPluginException {
      // See cancelRecording.
    } on PlatformException {
      // Always clear the UI state even if native playback already ended.
    } finally {
      _setPlaying(false);
    }
  }
}
