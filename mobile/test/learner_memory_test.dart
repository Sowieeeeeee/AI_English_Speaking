import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:path/path.dart' as p;
import 'package:speaking_coach/data/learner_memory.dart';
import 'package:speaking_coach/data/practice_database.dart';
import 'package:speaking_coach/practice/book.dart';
import 'package:speaking_coach/practice/lesson.dart';
import 'package:sqflite_common_ffi/sqflite_ffi.dart';
import 'package:uuid/uuid.dart';

void main() {
  sqfliteFfiInit();
  final factory = databaseFactoryFfi;
  late Directory dir;
  late String path;
  late PracticeDatabase db;
  late PracticeBook book;

  Future<void> restore() async {
    db = await PracticeDatabase.open(factory: factory, path: path);
    book = await PracticeBook.restore(db);
  }

  setUp(() async {
    dir = await Directory.systemTemp.createTemp('speaking-memory-');
    path = p.join(dir.path, 'history.db');
    await restore();
  });

  tearDown(() async {
    await db.close();
    await dir.delete(recursive: true);
  });

  final lesson = Lesson.custom(
    'Check-in',
    'Receptionist',
    'May I see your ID?',
  );

  LearnerEvidence evidence(
    String sessionId, {
    required int turnRef,
    required String wrong,
    required String right,
    required DateTime at,
    String point = 'tense.simple_past',
  }) => LearnerEvidence(
    id: const Uuid().v4(),
    sessionId: sessionId,
    sourceKind: 'realtime',
    turnRef: turnRef,
    knowledgePoint: point,
    knowledgePointLabel: point == 'article' ? '冠词' : '一般过去时',
    learnerText: 'Yesterday $wrong and met my team.',
    wrongSpan: wrong,
    suggestedSpan: right,
    confirmedAt: at,
  );

  test('remembers one row per turn and builds an active profile', () async {
    final session = await book.start(lesson, PracticeMode.realtime);
    await db.rememberEvidence(
      evidence(
        session.id,
        turnRef: 1,
        wrong: 'I go to the office',
        right: 'I went to the office',
        at: DateTime(2026, 12, 1),
      ),
    );
    await db.rememberEvidence(
      evidence(
        session.id,
        turnRef: 1,
        wrong: 'I go to the office',
        right: 'I went to the office',
        at: DateTime(2026, 12, 2),
      ),
    );

    final rows = await db.loadEvidence();
    expect(rows, hasLength(1));
    expect(rows.single.confirmedAt, DateTime(2026, 12, 2));

    final profile = await db.loadLearnerProfile();
    expect(profile.points.single.knowledgePoint, 'tense.simple_past');
    expect(profile.points.single.evidenceCount, 1);
    expect(profile.focus().single.suggestedSpan, 'I went to the office');
  });

  test(
    'retraction hides evidence from the profile until it is remembered again',
    () async {
      final session = await book.start(lesson, PracticeMode.realtime);
      await db.rememberEvidence(
        evidence(
          session.id,
          turnRef: 1,
          wrong: 'I go to the office',
          right: 'I went to the office',
          at: DateTime(2026, 12, 1),
        ),
      );
      final row = (await db.loadEvidence()).single;

      expect(await db.retractEvidence(row.id), isTrue);
      expect(await db.retractEvidence(row.id), isFalse);
      expect((await db.loadEvidence()).single.retracted, isTrue);
      expect((await db.loadLearnerProfile()).points, isEmpty);

      await db.rememberEvidence(
        evidence(
          session.id,
          turnRef: 1,
          wrong: 'I go to the office',
          right: 'I went to the office',
          at: DateTime(2026, 12, 3),
        ),
      );
      expect((await db.loadLearnerProfile()).points, hasLength(1));
    },
  );

  test(
    'a resolved point stays visible but leaves the injection focus',
    () async {
      final session = await book.start(lesson, PracticeMode.realtime);
      await db.rememberEvidence(
        evidence(
          session.id,
          turnRef: 1,
          wrong: 'I go to the office',
          right: 'I went to the office',
          at: DateTime(2026, 12, 1),
        ),
      );

      await db.setPointResolved('tense.simple_past', resolved: true);
      final resolved = await db.loadLearnerProfile();
      expect(resolved.points.single.resolved, isTrue);
      expect(resolved.focus(), isEmpty);

      await db.setPointResolved('tense.simple_past', resolved: false);
      expect((await db.loadLearnerProfile()).focus(), hasLength(1));
    },
  );

  test(
    'deleting a session removes its evidence and clearing removes point state',
    () async {
      final first = await book.start(lesson, PracticeMode.realtime);
      final second = await book.start(lesson, PracticeMode.realtime);
      await db.rememberEvidence(
        evidence(
          first.id,
          turnRef: 1,
          wrong: 'I go to the office',
          right: 'I went to the office',
          at: DateTime(2026, 12, 1),
        ),
      );
      await db.rememberEvidence(
        evidence(
          second.id,
          turnRef: 1,
          wrong: 'a apple',
          right: 'an apple',
          at: DateTime(2026, 12, 1),
          point: 'article',
        ),
      );
      await db.setPointResolved('tense.simple_past', resolved: true);

      await book.remove(first.id);
      expect((await db.loadEvidence()).single.sessionId, second.id);

      await book.clear();
      expect(await db.loadEvidence(), isEmpty);
      expect(await db.loadResolvedPoints(), isEmpty);
    },
  );

  test('a v6 database upgrades to v7 without losing sessions', () async {
    await db.close();
    path = p.join(dir.path, 'prior.db');
    final old = await factory.openDatabase(
      path,
      options: OpenDatabaseOptions(
        version: 6,
        onCreate: (tx, version) => PracticeDatabase.migrate(tx, 0, version),
      ),
    );
    await old.insert('sessions', {
      'id': 'prior',
      'scene': 'custom',
      'title': 'Prior lesson',
      'role': 'Host',
      'prompts': jsonEncode([
        ['Question one', 'Hint', 'Example'],
      ]),
      'mode': 'guided',
      'started': 123,
      'progress': 0,
    });
    await old.close();

    await restore();
    expect(book.sessions.single.id, 'prior');
    expect(await db.loadEvidence(), isEmpty);
  });

  test('clearing an empty history also clears global point state', () async {
    await db.setPointResolved('tense.simple_past', resolved: true);
    expect(await db.loadResolvedPoints(), {'tense.simple_past'});

    await db.delete(null);

    expect(await db.loadResolvedPoints(), isEmpty);
  });
}
