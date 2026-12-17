import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:speaking_coach/realtime/realtime_client.dart';

class FakeTransport implements RealtimeTransport {
  final connections = <int>[];
  final sent = <Uint8List>[];
  final commits = <int>[];
  final interrupts = <int>[];
  int closes = 0;

  @override
  Future<void> connect({
    required String sessionId,
    required int generation,
  }) async {
    connections.add(generation);
  }

  @override
  Future<void> sendAudio(Uint8List pcm16) async => sent.add(pcm16);

  @override
  Future<void> commit({required int turnId}) async => commits.add(turnId);

  @override
  Future<void> interrupt({required int turnId}) async => interrupts.add(turnId);

  @override
  Future<void> close() async => closes++;
}

RealtimeEvent event({
  required int generation,
  required String id,
  RealtimeEventType type = RealtimeEventType.audioDelta,
  Uint8List? audio,
  int turn = 1,
}) => RealtimeEvent(
  sessionId: 's1',
  generation: generation,
  turnId: turn,
  eventId: id,
  type: type,
  audio: audio,
);

void main() {
  test(
    'connects, sends audio, commits and interrupts the current turn',
    () async {
      final transport = FakeTransport();
      final client = RealtimeClient(sessionId: 's1', transport: transport);

      expect(client.state, RealtimeConnectionState.idle);
      await expectLater(
        client.sendAudio(Uint8List.fromList([1])),
        throwsA(isA<RealtimeClientException>()),
      );
      await client.connect();
      await client.sendAudio(Uint8List.fromList([1, 2]));
      expect(await client.commit(), 1);
      await client.interrupt();

      expect(transport.connections, [1]);
      expect(transport.sent.single, [1, 2]);
      expect(transport.commits, [1]);
      expect(transport.interrupts, [1]);
    },
  );

  test('drops stale generations and duplicate event IDs', () async {
    final transport = FakeTransport();
    final client = RealtimeClient(sessionId: 's1', transport: transport);
    await client.connect();
    final first = event(
      generation: 1,
      id: 'audio-1',
      audio: Uint8List.fromList([1, 2]),
    );
    client.accept(first);
    client.accept(first);
    client.accept(
      event(generation: 0, id: 'old', audio: Uint8List.fromList([3])),
    );
    expect(client.queuedAudioBytes, 2);
    expect(client.takeAudio(), [1, 2]);
    expect(client.takeAudio(), isNull);

    await client.close();
    await client.connect();
    client.accept(
      event(
        generation: 1,
        id: 'old-after-reconnect',
        audio: Uint8List.fromList([3]),
      ),
    );
    expect(client.queuedAudioBytes, 0);
  });

  test(
    'clears queued audio and publishes an error when the bound is exceeded',
    () async {
      final transport = FakeTransport();
      final client = RealtimeClient(
        sessionId: 's1',
        transport: transport,
        maxQueuedAudioBytes: 3,
      );
      final errors = <RealtimeEvent>[];
      final subscription = client.events.listen((event) {
        if (event.type == RealtimeEventType.error) errors.add(event);
      });
      await client.connect();
      client.accept(
        event(generation: 1, id: 'a', audio: Uint8List.fromList([1, 2])),
      );
      client.accept(
        event(generation: 1, id: 'b', audio: Uint8List.fromList([3, 4])),
      );
      await Future<void>.delayed(Duration.zero);
      expect(client.queuedAudioBytes, 0);
      expect(client.lastError, 'audio_queue_full');
      expect(errors.single.code, 'audio_queue_full');
      await subscription.cancel();
      await client.dispose();
    },
  );

  test('close clears audio and prevents reuse until reconnect', () async {
    final transport = FakeTransport();
    final client = RealtimeClient(sessionId: 's1', transport: transport);
    await client.connect();
    client.accept(
      event(generation: 1, id: 'a', audio: Uint8List.fromList([1])),
    );
    await client.close();
    expect(client.state, RealtimeConnectionState.closed);
    expect(client.queuedAudioBytes, 0);
    client.accept(
      event(
        generation: 1,
        id: 'late-after-close',
        audio: Uint8List.fromList([2]),
      ),
    );
    expect(client.queuedAudioBytes, 0);
    await expectLater(client.commit(), throwsA(isA<RealtimeClientException>()));
    expect(transport.closes, 1);
  });

  test(
    'transport errors fail the connection and block later commits',
    () async {
      final transport = FakeTransport();
      final client = RealtimeClient(sessionId: 's1', transport: transport);
      await client.connect();
      client.accept(
        event(
          generation: 1,
          id: 'transport-error',
          type: RealtimeEventType.error,
        ),
      );

      expect(client.state, RealtimeConnectionState.ready);
      client.accept(
        RealtimeEvent(
          sessionId: 's1',
          generation: 1,
          turnId: 1,
          eventId: 'transport-error-coded',
          type: RealtimeEventType.error,
          code: 'realtime_transport',
        ),
      );
      expect(client.state, RealtimeConnectionState.failed);
      await expectLater(
        client.commit(),
        throwsA(isA<RealtimeClientException>()),
      );
      await client.dispose();
    },
  );
}
