import 'dart:async';
import 'dart:collection';
import 'dart:typed_data';

enum RealtimeEventType {
  ready,
  transcript,
  assistantText,
  audioDelta,
  completed,
  cancelled,
  error,
}

enum RealtimeConnectionState { idle, connecting, ready, closed, failed }

class RealtimeEvent {
  const RealtimeEvent({
    required this.sessionId,
    required this.generation,
    required this.turnId,
    required this.eventId,
    required this.type,
    this.text,
    this.audio,
    this.code,
  });

  final String sessionId;
  final int generation;
  final int turnId;
  final String eventId;
  final RealtimeEventType type;
  final String? text;
  final Uint8List? audio;
  final String? code;
}

abstract interface class RealtimeTransport {
  Future<void> connect({required String sessionId, required int generation});
  Future<void> sendAudio(Uint8List pcm16);
  Future<void> commit({required int turnId});
  Future<void> interrupt({required int turnId});
  Future<void> close();
}

abstract interface class RealtimeEventSource {
  void bind(void Function(RealtimeEvent event) onEvent);
}

class RealtimeClient {
  RealtimeClient({
    required this.sessionId,
    required RealtimeTransport transport,
    this.maxQueuedAudioBytes = 512 * 1024,
  }) : _transport = transport {
    if (transport case final RealtimeEventSource source) {
      source.bind(accept);
    }
  }

  final String sessionId;
  final RealtimeTransport _transport;
  final int maxQueuedAudioBytes;
  final _events = StreamController<RealtimeEvent>.broadcast();
  final _audioQueue = ListQueue<Uint8List>();
  final _seenEvents = <String>{};
  int _generation = 0;
  int _turn = 0;
  int _queuedAudioBytes = 0;
  RealtimeConnectionState _state = RealtimeConnectionState.idle;
  String? _lastError;

  RealtimeConnectionState get state => _state;
  int get generation => _generation;
  int get currentTurn => _turn;
  int get queuedAudioBytes => _queuedAudioBytes;
  String? get lastError => _lastError;
  bool get isReady => _state == RealtimeConnectionState.ready;
  Stream<RealtimeEvent> get events => _events.stream;

  Future<void> connect() async {
    if (_state == RealtimeConnectionState.connecting || isReady) return;
    _state = RealtimeConnectionState.connecting;
    _lastError = null;
    final nextGeneration = ++_generation;
    _seenEvents.clear();
    _clearAudio();
    try {
      await _transport.connect(
        sessionId: sessionId,
        generation: nextGeneration,
      );
      _state = RealtimeConnectionState.ready;
    } catch (error) {
      _state = RealtimeConnectionState.failed;
      _lastError = error.toString();
      rethrow;
    }
  }

  Future<void> sendAudio(Uint8List pcm16) async {
    _requireReady();
    if (pcm16.isEmpty) return;
    await _transport.sendAudio(Uint8List.fromList(pcm16));
  }

  Future<int> commit({int? turnId}) async {
    _requireReady();
    final turn = turnId ?? (_turn + 1);
    if (turn <= _turn) {
      throw const RealtimeClientException('话轮序号必须递增');
    }
    await _transport.commit(turnId: turn);
    _turn = turn;
    return turn;
  }

  Future<void> interrupt({int? turnId}) async {
    _requireReady();
    final turn = turnId ?? _turn;
    _clearAudio();
    await _transport.interrupt(turnId: turn);
  }

  void accept(RealtimeEvent event) {
    if (!isReady ||
        event.sessionId != sessionId ||
        event.generation != _generation) {
      return;
    }
    if (!_seenEvents.add(event.eventId)) return;
    if (event.type == RealtimeEventType.audioDelta) {
      final audio = event.audio;
      if (audio == null || audio.isEmpty) return;
      if (_queuedAudioBytes + audio.length > maxQueuedAudioBytes) {
        _lastError = 'audio_queue_full';
        _clearAudio();
        _events.add(
          RealtimeEvent(
            sessionId: sessionId,
            generation: _generation,
            turnId: event.turnId,
            eventId: '${event.eventId}:overflow',
            type: RealtimeEventType.error,
            code: 'audio_queue_full',
          ),
        );
        return;
      }
      _audioQueue.add(Uint8List.fromList(audio));
      _queuedAudioBytes += audio.length;
    }
    if (event.type == RealtimeEventType.error) {
      _lastError = event.code;
      if (const {
        'realtime_transport',
        'realtime_closed',
        'audio_queue_full',
      }.contains(event.code)) {
        _state = RealtimeConnectionState.failed;
      }
    }
    _events.add(event);
  }

  Uint8List? takeAudio() {
    if (_audioQueue.isEmpty) return null;
    final audio = _audioQueue.removeFirst();
    _queuedAudioBytes -= audio.length;
    return audio;
  }

  Future<void> close() async {
    _clearAudio();
    _state = RealtimeConnectionState.closed;
    await _transport.close();
  }

  Future<void> dispose() async {
    await close();
    await _events.close();
  }

  void _requireReady() {
    if (!isReady) throw const RealtimeClientException('连接尚未就绪');
  }

  void _clearAudio() {
    _audioQueue.clear();
    _queuedAudioBytes = 0;
  }
}

class RealtimeClientException implements Exception {
  const RealtimeClientException(this.message);
  final String message;

  @override
  String toString() => message;
}
