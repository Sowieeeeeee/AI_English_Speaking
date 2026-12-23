import 'dart:async';
import 'dart:math' as math;
import 'dart:typed_data';

import 'package:flutter/foundation.dart';

import '../practice/voice.dart';
import 'realtime_client.dart';
import 'turn_coordinator.dart';

enum RealtimePracticeState {
  idle,
  recording,
  submitting,
  awaitingResponse,
  playing,
  failed,
  closed,
}

enum RealtimePracticeMode { pushToTalk, continuous }

class RealtimePracticeController extends ChangeNotifier {
  RealtimePracticeController({
    required String sessionId,
    required RealtimeTurnCoordinator coordinator,
    required VoiceInput input,
    RealtimePracticeMode mode = RealtimePracticeMode.pushToTalk,
  }) : _sessionId = sessionId,
       _coordinator = coordinator,
       _input = input,
       _mode = mode {
    _events = _coordinator.events.listen(_handleEvent);
    _input.addListener(_handleInputChanged);
  }

  final RealtimeTurnCoordinator _coordinator;
  final VoiceInput _input;
  RealtimePracticeMode _mode;
  final String _sessionId;
  late final StreamSubscription<RealtimeEvent> _events;
  RealtimePracticeState _state = RealtimePracticeState.idle;
  String? _failureMessage;
  String? _transcript;
  String? _assistantText;
  final _assistantAudio = BytesBuilder(copy: false);
  int _expectedPlaybackMs = 0;
  bool _audioReceived = false;
  bool _responseComplete = false;
  bool _playbackStarted = false;
  int? _completedTurnId;
  bool _closed = false;

  RealtimePracticeState get state => _state;
  String? get failureMessage => _failureMessage;
  String? get transcript => _transcript;
  String? get assistantText => _assistantText;
  bool get active => _state != RealtimePracticeState.idle && !_closed;
  bool get recording => _state == RealtimePracticeState.recording;
  bool get responseReady =>
      _responseComplete &&
      _assistantText != null &&
      (!_audioReceived || !_playbackStarted);
  int? get completedTurnId => _completedTurnId;

  StreamSubscription<Uint8List>? _audioFrames;
  bool _continuousSpeech = false;
  bool _continuousHadSpeech = false;
  bool _streamingStarted = false;
  bool _continuousRestarting = false;
  int _continuousSpeechMs = 0;
  int _continuousSilenceMs = 0;
  Future<void> _audioSendQueue = Future<void>.value();

  RealtimePracticeMode get mode => _mode;
  bool get continuous => _mode == RealtimePracticeMode.continuous;
  bool get continuousRunning => continuous && _streamingStarted;

  void setMode(RealtimePracticeMode value) {
    _ensureOpen();
    _ensureState(RealtimePracticeState.idle);
    if (_mode == value) return;
    _mode = value;
    notifyListeners();
  }

  Future<void> startTurn() async {
    _ensureOpen();
    _ensureState(RealtimePracticeState.idle);
    _failureMessage = null;
    _transcript = null;
    _assistantText = null;
    _assistantAudio.clear();
    _expectedPlaybackMs = 0;
    _audioReceived = false;
    _responseComplete = false;
    _playbackStarted = false;
    _continuousSpeechMs = 0;
    _continuousSilenceMs = 0;
    _continuousHadSpeech = false;
    if (_input.playing) await _input.stopPlayback();
    await _coordinator.startTurn(sessionId: _sessionId);
    if (continuous) {
      if (!_streamingStarted) {
        _audioFrames ??= _input.audioFrames.listen(_handleAudioFrame);
        final streamingStarted = await _input.startStreaming();
        if (!streamingStarted) {
          await _fail('无法开始连续录音');
          return;
        }
        _streamingStarted = true;
      }
    }
    final started = continuous ? true : await _input.startRecording();
    if (!started) {
      await _fail('无法开始录音');
      return;
    }
    _setState(RealtimePracticeState.recording);
  }

  Future<void> finishTurn() async {
    _ensureOpen();
    _ensureState(RealtimePracticeState.recording);
    _setState(RealtimePracticeState.submitting);
    final pcm16 = continuous ? null : await _input.stopRecording();
    if (continuous) {
      await _audioSendQueue;
    }
    if ((!continuous && (pcm16 == null || pcm16.isEmpty)) ||
        (continuous && !_continuousHadSpeech)) {
      await _fail('没有录到声音');
      return;
    }
    try {
      if (continuous) await _audioSendQueue;
      if (!continuous) await _coordinator.sendPcm(pcm16!);
      await _coordinator.commit();
      _setState(RealtimePracticeState.awaitingResponse);
    } catch (error) {
      _setFailure(error.toString());
    }
  }

  Future<void> cancelTurn() async {
    _ensureOpen();
    if (!recording &&
        _state != RealtimePracticeState.submitting &&
        _state != RealtimePracticeState.awaitingResponse &&
        _state != RealtimePracticeState.playing) {
      return;
    }
    _playbackStarted = false;
    _assistantAudio.clear();
    _continuousSpeech = false;
    _continuousHadSpeech = false;
    _continuousSpeechMs = 0;
    _continuousSilenceMs = 0;
    await _input.stopAll();
    _streamingStarted = false;
    try {
      if (_coordinator.active) await _coordinator.interrupt();
    } catch (_) {
      // The server may have completed the turn before local playback stopped.
    }
    _setState(RealtimePracticeState.idle);
  }

  Uint8List? takeAssistantAudio() {
    _ensureOpen();
    return _coordinator.takeAudio();
  }

  void accept(RealtimeEvent event) {
    _ensureOpen();
    _coordinator.accept(event);
  }

  Future<void> finishPlayback(int playedMs) async {
    _ensureOpen();
    if (_state != RealtimePracticeState.playing &&
        _state != RealtimePracticeState.awaitingResponse) {
      throw const RealtimePracticeControllerException('没有待完成的回复');
    }
    try {
      _playbackStarted = false;
      if (_input.playing) await _input.stopPlayback();
      await _coordinator.markPlayed(playedMs);
      _setState(RealtimePracticeState.idle);
    } catch (error) {
      _setFailure(error.toString());
    }
  }

  void resetFailure() {
    _ensureOpen();
    if (_state != RealtimePracticeState.failed) return;
    _failureMessage = null;
    _setState(RealtimePracticeState.idle);
  }

  Future<void> close() async {
    if (_closed) return;
    _closed = true;
    await _audioFrames?.cancel();
    _audioFrames = null;
    _streamingStarted = false;
    await _events.cancel();
    _input.removeListener(_handleInputChanged);
    await _input.stopAll();
    await _coordinator.close();
    _setState(RealtimePracticeState.closed);
  }

  void _handleEvent(RealtimeEvent event) {
    if (_closed) return;
    switch (event.type) {
      case RealtimeEventType.audioDelta:
        final audio = _coordinator.takeAudio();
        if (audio != null) {
          _assistantAudio.add(audio);
          _audioReceived = true;
        }
        _setState(RealtimePracticeState.playing);
        if (_responseComplete) unawaited(_playAssistantAudio());
      case RealtimeEventType.transcript:
        _transcript = event.text;
        notifyListeners();
      case RealtimeEventType.completed:
        _completedTurnId = event.turnId;
        _responseComplete = true;
        if (_state != RealtimePracticeState.playing) {
          _setState(RealtimePracticeState.awaitingResponse);
        }
        unawaited(_playAssistantAudio());
      case RealtimeEventType.assistantText:
        _assistantText = event.text;
        notifyListeners();
      case RealtimeEventType.error:
        _setFailure(event.code ?? '实时服务返回错误');
        unawaited(_fail(event.code ?? '实时服务返回错误'));
      case RealtimeEventType.ready || RealtimeEventType.cancelled:
        notifyListeners();
    }
  }

  Future<void> _playAssistantAudio() async {
    if (_closed || _playbackStarted || _assistantAudio.isEmpty) return;
    final pcm16 = _assistantAudio.takeBytes();
    _expectedPlaybackMs = (pcm16.length * 1000 / (16_000 * 2)).round();
    if (_expectedPlaybackMs <= 0) return;
    final started = await _input.play(pcm16);
    if (!started || _closed) {
      _setState(RealtimePracticeState.awaitingResponse);
      return;
    }
    _playbackStarted = true;
    _setState(RealtimePracticeState.playing);
    if (!_input.playing) await finishPlayback(_expectedPlaybackMs);
  }

  void _handleInputChanged() {
    if (_closed) return;
    if (_playbackStarted && !_input.playing) {
      unawaited(finishPlayback(_expectedPlaybackMs));
      return;
    }
    notifyListeners();
  }

  void _handleAudioFrame(Uint8List frame) {
    if (!continuous || !_streamingStarted || frame.isEmpty) return;
    var sum = 0.0;
    for (var i = 0; i + 1 < frame.length; i += 2) {
      final sample = (frame[i] | (frame[i + 1] << 8));
      final signed = sample >= 0x8000 ? sample - 0x10000 : sample;
      sum += signed * signed;
    }
    final rms = math.sqrt(sum / (frame.length / 2));
    final frameMs = math.max(1, (frame.length / 32).round());
    if (rms > 700) {
      if (_state == RealtimePracticeState.idle) {
        unawaited(startTurn());
        return;
      }
      if ((_state == RealtimePracticeState.playing ||
              _state == RealtimePracticeState.awaitingResponse) &&
          !_continuousRestarting) {
        _continuousRestarting = true;
        unawaited(
          cancelTurn().then((_) => startTurn()).whenComplete(() {
            _continuousRestarting = false;
          }),
        );
        return;
      }
      if (!recording) return;
      _audioSendQueue = _audioSendQueue.then(
        (_) => _coordinator.sendPcm(frame),
      );
      _continuousSpeechMs += frameMs;
      _continuousSilenceMs = 0;
      _continuousSpeech = true;
      _continuousHadSpeech = true;
      return;
    }
    if (!recording) return;
    _audioSendQueue = _audioSendQueue.then((_) => _coordinator.sendPcm(frame));
    if (!_continuousSpeech) return;
    _continuousSilenceMs += frameMs;
    if (_continuousSilenceMs >= 900 && _continuousSpeechMs >= 250) {
      _continuousSpeech = false;
      _continuousSpeechMs = 0;
      _continuousSilenceMs = 0;
      unawaited(finishTurn());
    }
  }

  Future<void> _fail(String message) async {
    try {
      await _coordinator.fail(eventId: 'local:failed:${message.hashCode}');
    } catch (_) {
      // Keep the original local failure visible even if persistence also fails.
    }
    _setFailure(message);
  }

  void _setFailure(String message) {
    _failureMessage = message;
    _setState(RealtimePracticeState.failed);
  }

  void _setState(RealtimePracticeState state) {
    if (_state == state) {
      notifyListeners();
      return;
    }
    _state = state;
    notifyListeners();
  }

  void _ensureOpen() {
    if (_closed) {
      throw const RealtimePracticeControllerException('控制器已关闭');
    }
  }

  void _ensureState(RealtimePracticeState expected) {
    if (_state != expected) {
      throw RealtimePracticeControllerException(
        '当前状态为 ${_state.name}，需要 ${expected.name}',
      );
    }
  }
}

class RealtimePracticeControllerException implements Exception {
  const RealtimePracticeControllerException(this.message);
  final String message;

  @override
  String toString() => message;
}
