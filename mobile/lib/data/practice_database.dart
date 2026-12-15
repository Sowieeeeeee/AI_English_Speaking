import 'dart:convert';

import 'package:path/path.dart' as p;
import 'package:sqflite/sqflite.dart';

import '../practice/lesson.dart';

/// Local lessons have no audio, provider identifiers, or authentication data.
class PracticeDatabase {
  PracticeDatabase._(this._db);
  final Database _db;

  static Future<PracticeDatabase> open({
    DatabaseFactory? factory,
    String? path,
  }) async {
    final dbFactory = factory ?? databaseFactory;
    final location =
        path ??
        p.join(await dbFactory.getDatabasesPath(), 'english_practice.db');
    final db = await dbFactory.openDatabase(
      location,
      options: OpenDatabaseOptions(
        version: 2,
        onCreate: (db, version) => migrate(db, 0, version),
        onUpgrade: migrate,
      ),
    );
    return PracticeDatabase._(db);
  }

  static Future<void> migrate(Database db, int from, int to) async {
    if (from < 1 && to >= 1) {
      await db.execute('''CREATE TABLE sessions (
        id TEXT PRIMARY KEY NOT NULL,
        scene TEXT NOT NULL, title TEXT NOT NULL, role TEXT NOT NULL,
        prompts TEXT NOT NULL, mode TEXT NOT NULL,
        started INTEGER NOT NULL, ended INTEGER,
        progress INTEGER NOT NULL DEFAULT 0 CHECK(progress >= 0)
      )''');
      await db.execute('''CREATE TABLE turns (
        session_id TEXT NOT NULL, seq INTEGER NOT NULL CHECK(seq >= 0),
        source TEXT NOT NULL, answer TEXT NOT NULL,
        PRIMARY KEY(session_id,seq)
      )''');
    }
    if (from < 2 && to >= 2) {
      await db.execute(
        "ALTER TABLE sessions ADD COLUMN script_version INTEGER NOT NULL DEFAULT 1",
      );
      await db.execute("CREATE INDEX session_order ON sessions(started)");
    }
  }

  Future<void> close() => _db.close();

  Future<void> create(Practice session) async {
    if (session.finished || session.index != 0) {
      throw StateError('Expected a new practice');
    }
    final lesson = session.lesson;
    await _db.insert('sessions', {
      'id': session.id,
      'scene': lesson.scene.name,
      'title': lesson.title,
      'role': lesson.role,
      'mode': session.mode.name,
      'started': session.started.microsecondsSinceEpoch,
      'prompts': jsonEncode([
        for (final p in lesson.prompts) [p.line, p.tip, p.example],
      ]),
      'script_version': 1,
    });
  }

  Future<void> save(Practice previous, Practice next) async {
    final delta = next.index - previous.index;
    if (previous.id != next.id ||
        previous.finished ||
        !(delta == 1 || (delta == 0 && next.finished))) {
      throw StateError('Invalid practice transition');
    }
    await _db.transaction((tx) async {
      final changed = await tx.update(
        'sessions',
        {'progress': next.index, 'ended': next.ended?.microsecondsSinceEpoch},
        where: 'id = ? AND progress = ? AND ended IS NULL',
        whereArgs: [previous.id, previous.index],
      );
      if (changed != 1) throw StateError('Stale or deleted practice');
      if (delta == 1) {
        final answer = next.answers.last;
        await tx.insert('turns', {
          'session_id': next.id,
          'seq': previous.index,
          'source': answer.source.name,
          'answer': answer.text,
        });
      }
    });
  }

  Future<List<Practice>> load() => _db.transaction((tx) async {
    final groups = <String, List<Answer>>{};
    for (final row in await tx.query('turns', orderBy: 'session_id,seq')) {
      final list = groups.putIfAbsent(row['session_id'] as String, () => []);
      if (row['seq'] != list.length) {
        throw const FormatException('Nonconsecutive turns');
      }
      list.add(
        Answer(
          row['answer'] as String,
          AnswerSource.values.byName(row['source'] as String),
        ),
      );
    }
    final result = <Practice>[];
    for (final row in await tx.query('sessions', orderBy: 'started,rowid')) {
      final id = row['id'] as String;
      final answers = groups.remove(id) ?? [];
      final prompts = (jsonDecode(row['prompts'] as String) as List)
          .map((p) => Prompt(p[0] as String, p[1] as String, p[2] as String))
          .toList();
      final ended = row['ended'] as int?;
      if (row['script_version'] != 1 ||
          row['progress'] != answers.length ||
          prompts.isEmpty ||
          answers.length > prompts.length ||
          (ended == null && answers.length == prompts.length)) {
        throw const FormatException('Inconsistent practice history');
      }
      result.add(
        Practice(
          id: id,
          lesson: Lesson(
            Scene.values.byName(row['scene'] as String),
            row['title'] as String,
            row['role'] as String,
            List.unmodifiable(prompts),
          ),
          mode: PracticeMode.values.byName(row['mode'] as String),
          started: DateTime.fromMicrosecondsSinceEpoch(row['started'] as int),
          ended: ended == null
              ? null
              : DateTime.fromMicrosecondsSinceEpoch(ended),
          answers: List.unmodifiable(answers),
        ),
      );
    }
    return result;
  });

  Future<void> delete(String? id) => _db.transaction((tx) async {
    final args = id == null ? null : [id];
    await tx.delete(
      'turns',
      where: id == null ? null : 'session_id = ?',
      whereArgs: args,
    );
    await tx.delete(
      'sessions',
      where: id == null ? null : 'id = ?',
      whereArgs: args,
    );
  });
}
