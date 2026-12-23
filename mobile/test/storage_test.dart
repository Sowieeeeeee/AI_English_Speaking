import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:path/path.dart' as p;
import 'package:speaking_coach/data/practice_database.dart';
import 'package:speaking_coach/practice/book.dart';
import 'package:speaking_coach/practice/lesson.dart';
import 'package:sqflite_common_ffi/sqflite_ffi.dart';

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

  Future<void> restart() async {
    await db.close();
    await restore();
  }

  setUp(() async {
    dir = await Directory.systemTemp.createTemp('speaking-test-');
    path = p.join(dir.path, 'history.db');
    await restore();
  });
  tearDown(() async {
    await db.close();
    await dir.delete(recursive: true);
  });

  const typed = Answer('Yesterday I went to the park.', AnswerSource.note);
  const blank = Answer('', AnswerSource.spoken);
  final lesson = Lesson.custom(
    'Check-in',
    'Receptionist',
    'May I see your ID?',
  );

  test(
    'two rounds survive reopening, resume from the saved prompt and finish exactly once',
    () async {
      final s = await book.start(lesson, PracticeMode.listening);
      final first = s.advance(typed);
      await book.save(s, first);
      await book.save(first, first.advance(blank));
      await restart();
      final restored = book.sessions.single;
      expect(restored.id, s.id);
      expect(restored.mode, PracticeMode.listening);
      expect(restored.lesson.title, lesson.title);
      expect(restored.lesson.role, lesson.role);
      expect(restored.lesson.prompts.first.line, lesson.prompts.first.line);
      expect(restored.current.line, lesson.prompts.last.line);
      expect(restored.answers.first.text, typed.text);
      expect(restored.answers.last.text, isEmpty);
      expect(restored.answers.last.source, AnswerSource.spoken);
      final last = restored.advance(
        const Answer('A sample', AnswerSource.example),
      );
      await book.save(restored, last);
      await book.save(last, last.finish());
      await restart();
      expect(book.sessions.single.finished, isTrue);
      expect(book.sessions.single.index, 3);
      expect(book.sessions.single.answers.last.source, AnswerSource.example);
    },
  );

  test(
    'material selection and repeat origin survive restart and cascade delete',
    () async {
      final source = await book.start(
        lesson,
        PracticeMode.realtime,
        material: const MaterialContext(
          filename: 'resume.txt',
          excerpt: 'Selected marker only',
          preview: 'Selected marker only',
          pageCount: 1,
          extractionMethod: 'selected-text',
        ),
      );
      final repeat = await book.startRepeat(
        source: source,
        turnIndex: 1,
        target: 'past tense',
        correction: 'I went to the park.',
      );
      await restart();
      final restoredSource = book.find(source.id)!;
      final restoredRepeat = book.find(repeat.id)!;
      expect(restoredSource.material?.excerpt, 'Selected marker only');
      expect(restoredRepeat.repeatOrigin?.sourceSessionId, source.id);
      await book.remove(source.id);
      await restart();
      expect(book.find(source.id), isNull);
      expect(book.find(repeat.id), isNull);
    },
  );

  test(
    'realtime practice keeps saving rounds past the lesson script until ended',
    () async {
      var current = await book.start(lesson, PracticeMode.realtime);
      for (var i = 0; i < 5; i++) {
        final next = current.advance(
          Answer('Round ${i + 1}', AnswerSource.spoken),
        );
        expect(next.finished, isFalse);
        await book.save(current, next);
        current = next;
      }

      await restart();
      final restored = book.sessions.single;
      expect(restored.mode, PracticeMode.realtime);
      expect(restored.index, 5);
      expect(restored.finished, isFalse);

      await book.save(restored, restored.finish());
      await restart();
      expect(book.sessions.single.index, 5);
      expect(book.sessions.single.finished, isTrue);
    },
  );

  test('atomic progress rejects duplicate and concurrent answers', () async {
    final s = await book.start(lesson, PracticeMode.guided);
    final contenders = [s.advance(typed), s.advance(blank)];
    final results = await Future.wait([
      for (final n in contenders)
        db.save(s, n).then((_) => true, onError: (Object _) => false),
    ]);
    expect(results.where((ok) => ok).length, 1);
    await restart();
    expect(book.sessions.single.index, 1);
    await expectLater(db.save(s, contenders.first), throwsStateError);
  });

  test(
    'failure inserting an answer rolls back progress and permits explicit retry',
    () async {
      final s = await book.start(lesson, PracticeMode.guided);
      final raw = await factory.openDatabase(
        path,
        options: OpenDatabaseOptions(singleInstance: false),
      );
      try {
        await raw.execute(
          "CREATE TRIGGER fail BEFORE INSERT ON turns BEGIN SELECT RAISE(ABORT,'test failure'); END",
        );
        await expectLater(
          book.save(s, s.advance(typed)),
          throwsA(isA<DatabaseException>()),
        );
        expect(book.sessions.single.index, 0);
        expect((await db.load()).single.index, 0);
        await raw.execute('DROP TRIGGER fail');
        await book.save(s, s.advance(typed));
        expect((await db.load()).single.index, 1);
      } finally {
        await raw.close();
      }
    },
  );

  test(
    'deletion survives late writes and never affects adjacent sessions',
    () async {
      final first = await book.start(lesson, PracticeMode.guided);
      final next = first.advance(typed);
      await book.save(first, next);
      final second = await book.start(
        Lesson.forScene(Scene.meeting),
        PracticeMode.guided,
      );
      await book.remove(first.id);
      await book.remove(first.id);
      await expectLater(db.save(next, next.advance(blank)), throwsStateError);
      await restart();
      expect(book.sessions.single.id, second.id);
      final survivor = book.sessions.single;
      await book.save(survivor, survivor.finish());
      await book.clear();
      await expectLater(
        db.save(survivor, survivor.advance(typed)),
        throwsStateError,
      );
      await restart();
      expect(book.sessions, isEmpty);
      final raw = await factory.openDatabase(
        path,
        options: OpenDatabaseOptions(singleInstance: false),
      );
      try {
        expect(await raw.query('turns'), isEmpty);
      } finally {
        await raw.close();
      }
    },
  );

  test(
    'v1 fixture upgrades without losing its original script or learner note',
    () async {
      await db.close();
      path = p.join(dir.path, 'prior.db');
      final old = await factory.openDatabase(
        path,
        options: OpenDatabaseOptions(
          version: 1,
          onCreate: (tx, version) => PracticeDatabase.migrate(tx, 0, version),
        ),
      );
      await old.insert('sessions', {
        'id': 'prior',
        'started': 123,
        'scene': 'custom',
        'mode': 'guided',
        'role': 'Host',
        'title': 'Prior lesson',
        'progress': 1,
        'prompts': jsonEncode([
          ['Question one', 'Hint', 'Example'],
          ['Original question two', 'Another hint', 'Example'],
        ]),
      });
      await old.insert('turns', {
        'session_id': 'prior',
        'seq': 0,
        'source': 'note',
        'answer': typed.text,
      });
      await old.close();
      // A migration failure must leave the old, readable schema in place.
      await expectLater(
        factory.openDatabase(
          path,
          options: OpenDatabaseOptions(
            version: 2,
            onUpgrade: (tx, from, to) async {
              await PracticeDatabase.migrate(tx, from, to);
              throw StateError('injected failure');
            },
          ),
        ),
        throwsA(anything),
      );
      final preserved = await factory.openDatabase(path);
      expect(await preserved.getVersion(), 1);
      expect((await preserved.query('turns')).single['answer'], typed.text);
      expect(
        (await preserved.query(
          'sessions',
        )).single.containsKey('script_version'),
        isFalse,
      );
      await preserved.close();
      await restore();
      expect(book.sessions.single.current.line, 'Original question two');
      expect(book.sessions.single.answers.single.text, typed.text);
      await restart();
      expect(book.sessions.single.id, 'prior');
    },
  );
}
