import 'dart:async';
import 'dart:typed_data';

import '../data/practice_database.dart';
import '../data/realtime_turn.dart';
import 'realtime_client.dart';

class RealtimeTurnCoordinator {
  RealtimeTurnCoordinator({
    required RealtimeClient client,
    required PracticeDatabase database,
  }) : _client = client,
       _database = database,
       _nextTurnId = client.currentTurn + 1 {
    _events = _client.events.listen(_handleEvent);
  }

  final RealtimeClient _client;
  final PracticeDatabase _database;
  late final StreamSubscription<RealtimeEvent> _events;
  final _visibleEvents = StreamController<RealtimeEvent>.broadcast();
  Future<void> _writeQueue = Future<void>.value();
  Object? _eventWriteError;
  StackTrace? _eventWriteStack;
  String? _sessionId;
  int? _turnId;
  int? _generation;
  String? _playbackSessionId;
  int? _playbackTurnId;
  int? _playbackGeneration;
  int _nextTurnId;
  bool _terminalPending = false;
  bool _disposed = false;

  String? get sessionId => _sessionId;
  int? get turnId => _turnId;
  int? get generation => _generation;
  bool get active => _turnId != null && !_terminalPending;
  Stream<RealtimeEvent> get events => _visibleEvents.stream;

  Uint8List? takeAudio() => _client.takeAudio();

  void accept(RealtimeEvent event) {
    _ensureOpen();
    _client.accept(event);
  }

  Future<void> startTurn({required String sessionId}) async {
    _ensureOpen();
    await flushPendingWrites();
    if (_turnId != null) {
      if (_terminalPending) await _writeQueue;
      if (_turnId != null) {
        throw const RealtimeTurnCoordinatorException('话轮已经开始');
      }
    }
    if (_client.sessionId != sessionId) {
      throw const RealtimeTurnCoordinatorException('会话标识不匹配');
    }
    if (!_client.isReady) await _client.connect();
    final generation = _client.generation;
    final turnId = _nextTurnId;
    final inserted = await _database.beginRealtimeTurn(
      sessionId: sessionId,
      turnId: turnId,
      generation: generation,
    );
    if (!inserted) {
      throw const RealtimeTurnCoordinatorException('本地练习不存在或话轮已存在');
    }
    _sessionId = sessionId;
    _turnId = turnId;
    _generation = generation;
    _playbackSessionId = null;
    _playbackTurnId = null;
    _playbackGeneration = null;
    _nextTurnId = turnId + 1;
    _terminalPending = false;
  }

  Future<void> sendPcm(Uint8List pcm16, {int chunkBytes = 16 * 1024}) async {
    _ensureActive();
    if (chunkBytes <= 0 || chunkBytes.isOdd) {
      throw ArgumentError('音频分块必须是正偶数');
    }
    try {
      for (var offset = 0; offset < pcm16.length; offset += chunkBytes) {
        final end = (offset + chunkBytes).clamp(0, pcm16.length);
        await _client.sendAudio(pcm16.sublist(offset, end));
      }
    } catch (error) {
      try {
        await _markFailed('local:audio-failed:${_turnId!}');
      } catch (_) {
        // Preserve the transport error for the caller.
      }
      rethrow;
    }
  }

  Future<void> commit() async {
    _ensureActive();
    final sessionId = _sessionId!;
    final turnId = _turnId!;
    final generation = _generation!;
    try {
      final committed = await _client.commit(turnId: turnId);
      if (committed != turnId) {
        throw const RealtimeTurnCoordinatorException('话轮序号不一致');
      }
      await _awaitQueuedWrites();
      await _enqueueWrite(
        () => _database.updateRealtimeTurn(
          sessionId: sessionId,
          turnId: turnId,
          generation: generation,
          eventId: 'local:commit:$turnId',
          status: RealtimeTurnStatus.waiting,
        ),
      );
    } catch (error) {
      try {
        await _markFailed('local:commit-failed:$turnId');
      } catch (_) {
        // Preserve the transport or protocol error for the caller.
      }
      rethrow;
    }
  }

  Future<void> interrupt() async {
    _ensureActive();
    final sessionId = _sessionId!;
    final turnId = _turnId!;
    final generation = _generation!;
    try {
      await _client.interrupt(turnId: turnId);
    } finally {
      try {
        await _awaitQueuedWrites();
        await _enqueueWrite(
          () => _database.updateRealtimeTurn(
            sessionId: sessionId,
            turnId: turnId,
            generation: generation,
            eventId: 'local:cancel:$turnId',
            status: RealtimeTurnStatus.cancelled,
          ),
        );
      } finally {
        _clearActive();
      }
    }
  }

  Future<void> fail({String eventId = 'local:failed'}) async {
    _ensureActive();
    await _markFailed(eventId);
  }

  Future<bool> markPlayed(int playedMs) async {
    _ensureOpen();
    if (playedMs < 0) throw ArgumentError('播放时长不能为负数');
    final sessionId = _sessionId ?? _playbackSessionId;
    final turnId = _turnId ?? _playbackTurnId;
    final generation = _generation ?? _playbackGeneration;
    if (sessionId == null || turnId == null || generation == null) {
      throw const RealtimeTurnCoordinatorException('没有可更新播放进度的话轮');
    }
    await _awaitQueuedWrites();
    return _enqueueWrite(
      () => _database.updateRealtimePlayback(
        sessionId: sessionId,
        turnId: turnId,
        generation: generation,
        eventId: 'local:played:$playedMs',
        playedMs: playedMs,
      ),
    );
  }

  Future<void> close() async {
    if (_disposed) return;
    _disposed = true;
    await _events.cancel();
    try {
      await flushPendingWrites();
    } finally {
      await _client.close();
      await _visibleEvents.close();
      _clearActive();
    }
  }

  /// Waits until all events already received by the coordinator are persisted.
  Future<void> flushPendingWrites() async {
    // StreamController delivers accepted events on the next microtask.
    await Future<void>.delayed(Duration.zero);
    await _awaitQueuedWrites();
    final error = _eventWriteError;
    if (error != null) {
      Error.throwWithStackTrace(error, _eventWriteStack ?? StackTrace.current);
    }
  }

  void _handleEvent(RealtimeEvent event) {
    if (_disposed ||
        _turnId == null ||
        _terminalPending ||
        event.sessionId != _sessionId ||
        event.generation != _generation ||
        event.turnId != _turnId) {
      return;
    }
    _visibleEvents.add(event);
    final sessionId = _sessionId!;
    final turnId = _turnId!;
    final generation = _generation!;
    final status = switch (event.type) {
      RealtimeEventType.transcript => RealtimeTurnStatus.partial,
      RealtimeEventType.assistantText => null,
      RealtimeEventType.completed => RealtimeTurnStatus.completed,
      RealtimeEventType.cancelled => RealtimeTurnStatus.cancelled,
      RealtimeEventType.error => RealtimeTurnStatus.failed,
      RealtimeEventType.ready || RealtimeEventType.audioDelta => null,
    };
    if (status?.terminal == true) _terminalPending = true;
    final write = _enqueueWrite(
      () => _database.updateRealtimeTurn(
        sessionId: sessionId,
        turnId: turnId,
        generation: generation,
        eventId: event.eventId,
        status: status,
        userTranscript: event.type == RealtimeEventType.transcript
            ? event.text
            : null,
        assistantText:
            event.type == RealtimeEventType.completed ||
                event.type == RealtimeEventType.assistantText
            ? event.text
            : null,
      ),
    );
    unawaited(
      write.then<void>(
        (_) {
          if (status?.terminal == true &&
              _sessionId == sessionId &&
              _turnId == turnId &&
              _generation == generation) {
            _playbackSessionId = sessionId;
            _playbackTurnId = turnId;
            _playbackGeneration = generation;
            _clearActive();
          }
        },
        onError: (Object error, StackTrace stack) {
          _eventWriteError ??= error;
          _eventWriteStack ??= stack;
          if (status?.terminal == true &&
              _sessionId == sessionId &&
              _turnId == turnId &&
              _generation == generation) {
            _playbackSessionId = sessionId;
            _playbackTurnId = turnId;
            _playbackGeneration = generation;
            _clearActive();
          }
        },
      ),
    );
  }

  Future<void> _markFailed(String eventId) async {
    if (!active) return;
    try {
      await _awaitQueuedWrites();
      await _enqueueWrite(
        () => _database.updateRealtimeTurn(
          sessionId: _sessionId!,
          turnId: _turnId!,
          generation: _generation!,
          eventId: eventId,
          status: RealtimeTurnStatus.failed,
        ),
      );
    } finally {
      _clearActive();
    }
  }

  void _clearActive() {
    _sessionId = null;
    _turnId = null;
    _generation = null;
    _terminalPending = false;
  }

  Future<T> _enqueueWrite<T>(Future<T> Function() operation) {
    final previous = _writeQueue;
    final result = Completer<T>();
    _writeQueue = () async {
      try {
        await previous;
      } catch (_) {
        // Keep the queue moving after an earlier operation failed.
      }
      try {
        result.complete(await operation());
      } catch (error, stack) {
        result.completeError(error, stack);
      }
    }();
    return result.future;
  }

  Future<void> _awaitQueuedWrites() async {
    try {
      await _writeQueue;
    } catch (_) {
      // Individual operation errors are returned by _enqueueWrite.
    }
  }

  void _ensureOpen() {
    if (_disposed) throw const RealtimeTurnCoordinatorException('协调器已关闭');
  }

  void _ensureActive() {
    _ensureOpen();
    if (!active) {
      throw const RealtimeTurnCoordinatorException('没有进行中的话轮');
    }
  }
}

class RealtimeTurnCoordinatorException implements Exception {
  const RealtimeTurnCoordinatorException(this.message);
  final String message;

  @override
  String toString() => message;
}
