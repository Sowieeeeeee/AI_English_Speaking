import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:path/path.dart' as p;
import 'package:speaking_coach/data/practice_database.dart';
import 'package:speaking_coach/data/realtime_turn.dart';
import 'package:speaking_coach/practice/lesson.dart';
import 'package:sqflite_common_ffi/sqflite_ffi.dart';

void main() {
  sqfliteFfiInit();
  final factory = databaseFactoryFfi;
  late Directory dir;
  late String path;
  late PracticeDatabase db;

  setUp(() async {
    dir = await Directory.systemTemp.createTemp('speaking-turns-');
    path = p.join(dir.path, 'history.db');
    db = await PracticeDatabase.open(factory: factory, path: path);
  });

  tearDown(() async {
    await db.close();
    await dir.delete(recursive: true);
  });

  test(
    'realtime turns resume with transcript and confirmed playback',
    () async {
      final sessionId = 'session-1';
      await db.create(
        Practice.start(Lesson.forScene(Scene.interview), PracticeMode.guided),
      );
      final session = (await db.load()).single;
      expect(session.id, isNot(sessionId));
      final id = session.id;
      expect(
        await db.beginRealtimeTurn(
          sessionId: id,
          turnId: 1,
          generation: 4,
          started: DateTime.fromMillisecondsSinceEpoch(1000),
        ),
        isTrue,
      );
      expect(
        await db.beginRealtimeTurn(sessionId: id, turnId: 1, generation: 5),
        isFalse,
      );
      expect(
        await db.updateRealtimeTurn(
          sessionId: id,
          turnId: 1,
          generation: 4,
          eventId: 'transcript-1',
          status: RealtimeTurnStatus.partial,
          userTranscript: 'I led the project.',
          playedMs: 250,
        ),
        isTrue,
      );
      expect(
        await db.updateRealtimeTurn(
          sessionId: id,
          turnId: 1,
          generation: 4,
          eventId: 'transcript-1',
          status: RealtimeTurnStatus.waiting,
        ),
        isFalse,
      );
      expect(
        await db.updateRealtimeTurn(
          sessionId: id,
          turnId: 1,
          generation: 3,
          eventId: 'stale',
          status: RealtimeTurnStatus.failed,
        ),
        isFalse,
      );
      expect(
        await db.updateRealtimeTurn(
          sessionId: id,
          turnId: 1,
          generation: 4,
          eventId: 'done-1',
          status: RealtimeTurnStatus.completed,
          assistantText: 'Tell me more about the result.',
          playedMs: 1680,
        ),
        isTrue,
      );
      expect(
        await db.updateRealtimeTurn(
          sessionId: id,
          turnId: 1,
          generation: 4,
          eventId: 'late',
          status: RealtimeTurnStatus.failed,
        ),
        isFalse,
      );

      await db.close();
      db = await PracticeDatabase.open(factory: factory, path: path);
      final restored = await db.loadRealtimeTurns(id);
      expect(restored, hasLength(1));
      expect(restored.single.status, RealtimeTurnStatus.completed);
      expect(restored.single.userTranscript, 'I led the project.');
      expect(restored.single.assistantText, 'Tell me more about the result.');
      expect(restored.single.playedMs, 1680);
    },
  );

  test(
    'turn rows are removed with a session and invalid input is rejected',
    () async {
      final session = Practice.start(
        Lesson.forScene(Scene.dining),
        PracticeMode.listening,
      );
      await db.create(session);
      expect(
        () => db.beginRealtimeTurn(
          sessionId: session.id,
          turnId: 0,
          generation: 1,
        ),
        throwsArgumentError,
      );
      expect(
        await db.beginRealtimeTurn(
          sessionId: session.id,
          turnId: 1,
          generation: 1,
        ),
        isTrue,
      );
      expect(
        () => db.updateRealtimeTurn(
          sessionId: session.id,
          turnId: 1,
          generation: 1,
          eventId: 'negative',
          playedMs: -1,
        ),
        throwsArgumentError,
      );
      await db.delete(session.id);
      expect(await db.loadRealtimeTurns(session.id), isEmpty);
      expect(
        await db.beginRealtimeTurn(
          sessionId: session.id,
          turnId: 2,
          generation: 1,
        ),
        isFalse,
      );
    },
  );
}
