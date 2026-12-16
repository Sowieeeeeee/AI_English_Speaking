import 'dart:io';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:path/path.dart' as p;
import 'package:speaking_coach/data/practice_database.dart';
import 'package:speaking_coach/practice/lesson.dart';
import 'package:speaking_coach/realtime/realtime_client.dart';
import 'package:speaking_coach/data/realtime_turn.dart';
import 'package:speaking_coach/realtime/turn_coordinator.dart';
import 'package:sqflite_common_ffi/sqflite_ffi.dart';

class FakeTransport implements RealtimeTransport {
  final sent = <Uint8List>[];
  final commits = <int>[];
  final interrupts = <int>[];
  final generations = <int>[];
  int closes = 0;
  Object? sendError;
  Object? commitError;

  @override
  Future<void> connect({
    required String sessionId,
    required int generation,
  }) async {
    generations.add(generation);
  }

  @override
  Future<void> sendAudio(Uint8List pcm16) async {
    final error = sendError;
    if (error != null) throw error;
    sent.add(pcm16);
  }

  @override
  Future<void> commit({required int turnId}) async {
    commits.add(turnId);
    final error = commitError;
    if (error != null) throw error;
  }

  @override
  Future<void> interrupt({required int turnId}) async => interrupts.add(turnId);

  @override
  Future<void> close() async => closes++;
}

void main() {
  sqfliteFfiInit();
  final factory = databaseFactoryFfi;
  late Directory dir;
  late PracticeDatabase database;
  late String sessionId;

  setUp(() async {
    dir = await Directory.systemTemp.createTemp('speaking-coordinator-');
    database = await PracticeDatabase.open(
      factory: factory,
      path: p.join(dir.path, 'practice.db'),
    );
    final lesson = Lesson.forScene(Scene.interview);
    final session = Practice.start(lesson, PracticeMode.guided);
    await database.create(session);
    sessionId = session.id;
  });

  tearDown(() async {
    await database.close();
    await dir.delete(recursive: true);
  });

  test(
    'persists sent audio, transcript, response and playback progress',
    () async {
      final transport = FakeTransport();
      final client = RealtimeClient(sessionId: sessionId, transport: transport);
      final coordinator = RealtimeTurnCoordinator(
        client: client,
        database: database,
      );
      await coordinator.startTurn(sessionId: sessionId);
      await coordinator.sendPcm(
        Uint8List.fromList(List.generate(40_000, (i) => i % 256)),
      );
      await coordinator.commit();
      client.accept(
        RealtimeEvent(
          sessionId: sessionId,
          generation: 1,
          turnId: 1,
          eventId: 'transcript-1',
          type: RealtimeEventType.transcript,
          text: 'I led the project.',
        ),
      );
      client.accept(
        RealtimeEvent(
          sessionId: sessionId,
          generation: 1,
          turnId: 1,
          eventId: 'audio-1',
          type: RealtimeEventType.audioDelta,
          audio: Uint8List.fromList([1, 2]),
        ),
      );
      client.accept(
        RealtimeEvent(
          sessionId: sessionId,
          generation: 1,
          turnId: 1,
          eventId: 'done-1',
          type: RealtimeEventType.completed,
          text: 'Tell me more about the result.',
        ),
      );
      await coordinator.flushPendingWrites();
      expect(transport.sent, hasLength(3));
      expect(transport.sent.map((chunk) => chunk.length), [
        16_384,
        16_384,
        7_232,
      ]);
      expect(transport.commits, [1]);
      await expectLater(
        coordinator.markPlayed(820),
        throwsA(isA<RealtimeTurnCoordinatorException>()),
      );
      final turn = (await database.loadRealtimeTurns(sessionId)).single;
      expect(turn.status, RealtimeTurnStatus.completed);
      expect(turn.userTranscript, 'I led the project.');
      expect(turn.assistantText, 'Tell me more about the result.');
      expect(turn.playedMs, 0);
      await coordinator.close();
    },
  );

  test(
    'interrupt cancels the local turn and clears coordinator state',
    () async {
      final transport = FakeTransport();
      final client = RealtimeClient(sessionId: sessionId, transport: transport);
      final coordinator = RealtimeTurnCoordinator(
        client: client,
        database: database,
      );
      await coordinator.startTurn(sessionId: sessionId);
      await coordinator.interrupt();

      expect(coordinator.active, isFalse);
      expect(transport.interrupts, [1]);
      expect(
        (await database.loadRealtimeTurns(sessionId)).single.status,
        RealtimeTurnStatus.cancelled,
      );
      await coordinator.startTurn(sessionId: sessionId);
      expect(coordinator.turnId, 2);
      await coordinator.interrupt();
      expect(
        (await database.loadRealtimeTurns(
          sessionId,
        )).map((turn) => turn.turnId),
        [1, 2],
      );
      await expectLater(
        coordinator.sendPcm(Uint8List(2)),
        throwsA(isA<RealtimeTurnCoordinatorException>()),
      );
      await coordinator.close();
    },
  );

  test(
    'a transport failure marks the turn failed and does not retry',
    () async {
      final transport = FakeTransport()..commitError = StateError('timeout');
      final client = RealtimeClient(sessionId: sessionId, transport: transport);
      final coordinator = RealtimeTurnCoordinator(
        client: client,
        database: database,
      );
      await coordinator.startTurn(sessionId: sessionId);
      await expectLater(coordinator.commit(), throwsA(isA<StateError>()));
      expect(coordinator.active, isFalse);
      expect(
        (await database.loadRealtimeTurns(sessionId)).single.status,
        RealtimeTurnStatus.failed,
      );
      await expectLater(
        coordinator.commit(),
        throwsA(isA<RealtimeTurnCoordinatorException>()),
      );
      await coordinator.close();
      expect(transport.commits, [1]);
    },
  );

  test(
    'an audio transport failure marks the turn failed without retrying',
    () async {
      final transport = FakeTransport()
        ..sendError = StateError('socket closed');
      final client = RealtimeClient(sessionId: sessionId, transport: transport);
      final coordinator = RealtimeTurnCoordinator(
        client: client,
        database: database,
      );
      await coordinator.startTurn(sessionId: sessionId);

      await expectLater(
        coordinator.sendPcm(Uint8List.fromList([1, 2])),
        throwsA(isA<StateError>()),
      );
      expect(coordinator.active, isFalse);
      expect(
        (await database.loadRealtimeTurns(sessionId)).single.status,
        RealtimeTurnStatus.failed,
      );
      expect(transport.sent, isEmpty);
      await coordinator.close();
    },
  );
}
