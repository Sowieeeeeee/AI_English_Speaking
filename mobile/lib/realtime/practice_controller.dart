import 'dart:async';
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

class RealtimePracticeController extends ChangeNotifier {
  RealtimePracticeController({
    required String sessionId,
    required RealtimeTurnCoordinator coordinator,
    required VoiceInput input,
  }) : _sessionId = sessionId,
       _coordinator = coordinator,
       _input = input {
    _events = _coordinator.events.listen(_handleEvent);
  }

  final RealtimeTurnCoordinator _coordinator;
  final VoiceInput _input;
  final String _sessionId;
  late final StreamSubscription<RealtimeEvent> _events;
  RealtimePracticeState _state = RealtimePracticeState.idle;
  String? _failureMessage;
  String? _transcript;
  String? _assistantText;
  bool _closed = false;

  RealtimePracticeState get state => _state;
  String? get failureMessage => _failureMessage;
  String? get transcript => _transcript;
  String? get assistantText => _assistantText;
  bool get active => _state != RealtimePracticeState.idle && !_closed;
  bool get recording => _state == RealtimePracticeState.recording;

  Future<void> startTurn() async {
    _ensureOpen();
    _ensureState(RealtimePracticeState.idle);
    _failureMessage = null;
    _transcript = null;
    _assistantText = null;
    await _coordinator.startTurn(sessionId: _sessionId);
    final started = await _input.startRecording();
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
    final pcm16 = await _input.stopRecording();
    if (pcm16 == null || pcm16.isEmpty) {
      await _fail('没有录到声音');
      return;
    }
    try {
      await _coordinator.sendPcm(pcm16);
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
    await _input.stopAll();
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
    await _events.cancel();
    await _input.stopAll();
    await _coordinator.close();
    _setState(RealtimePracticeState.closed);
  }

  void _handleEvent(RealtimeEvent event) {
    if (_closed) return;
    switch (event.type) {
      case RealtimeEventType.audioDelta:
        _setState(RealtimePracticeState.playing);
      case RealtimeEventType.transcript:
        _transcript = event.text;
        notifyListeners();
      case RealtimeEventType.completed:
        if (_state != RealtimePracticeState.playing) {
          _setState(RealtimePracticeState.awaitingResponse);
        }
      case RealtimeEventType.assistantText:
        _assistantText = event.text;
        notifyListeners();
      case RealtimeEventType.error:
        _setFailure(event.code ?? '实时服务返回错误');
      case RealtimeEventType.ready || RealtimeEventType.cancelled:
        notifyListeners();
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
