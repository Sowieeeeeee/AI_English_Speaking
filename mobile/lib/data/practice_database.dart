import 'dart:convert';

import 'package:path/path.dart' as p;
import 'package:sqflite/sqflite.dart';

import '../practice/lesson.dart';
import 'learner_memory.dart';
import 'realtime_turn.dart';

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
        version: 7,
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
    if (from < 3 && to >= 3) {
      await db.execute('''CREATE TABLE realtime_turns (
        session_id TEXT NOT NULL,
        turn_id INTEGER NOT NULL CHECK(turn_id > 0),
        generation INTEGER NOT NULL CHECK(generation > 0),
        last_event_id TEXT NOT NULL,
        status TEXT NOT NULL,
        user_transcript TEXT,
        assistant_text TEXT,
        played_ms INTEGER NOT NULL DEFAULT 0 CHECK(played_ms >= 0),
        started INTEGER NOT NULL,
        updated INTEGER NOT NULL,
        PRIMARY KEY(session_id, turn_id)
      )''');
    }
    if (from < 4 && to >= 4) {
      await db.execute('''CREATE TABLE realtime_turn_events (
        session_id TEXT NOT NULL,
        turn_id INTEGER NOT NULL CHECK(turn_id > 0),
        generation INTEGER NOT NULL CHECK(generation > 0),
        event_id TEXT NOT NULL,
        received INTEGER NOT NULL,
        PRIMARY KEY(session_id, turn_id, event_id)
      )''');
    }
    if (from < 5 && to >= 5) {
      await db.execute("ALTER TABLE sessions ADD COLUMN context_json TEXT");
    }
    if (from < 6 && to >= 6) {
      await db.execute("ALTER TABLE sessions ADD COLUMN origin_json TEXT");
    }
    if (from < 7 && to >= 7) {
      await db.execute('''CREATE TABLE learner_evidence (
        id TEXT PRIMARY KEY NOT NULL,
        session_id TEXT NOT NULL,
        source_kind TEXT NOT NULL,
        turn_ref INTEGER NOT NULL CHECK(turn_ref >= 0),
        knowledge_point TEXT NOT NULL,
        knowledge_point_label TEXT NOT NULL,
        learner_text TEXT NOT NULL,
        wrong_span TEXT NOT NULL DEFAULT '',
        suggested_span TEXT NOT NULL DEFAULT '',
        confirmed_at INTEGER NOT NULL,
        retracted_at INTEGER,
        UNIQUE(session_id, turn_ref, knowledge_point, wrong_span)
      )''');
      await db.execute(
        'CREATE INDEX evidence_point ON learner_evidence(knowledge_point, confirmed_at)',
      );
      await db.execute('''CREATE TABLE learner_point_state (
        knowledge_point TEXT PRIMARY KEY NOT NULL,
        status TEXT NOT NULL CHECK(status IN ('active','resolved')),
        updated_at INTEGER NOT NULL
      )''');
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
      'context_json': session.material == null
          ? null
          : jsonEncode(session.material!.toMap()),
      'origin_json': session.repeatOrigin == null
          ? null
          : jsonEncode(session.repeatOrigin!.toMap()),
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
      final mode = PracticeMode.values.byName(row['mode'] as String);
      final ended = row['ended'] as int?;
      if (row['script_version'] != 1 ||
          row['progress'] != answers.length ||
          prompts.isEmpty ||
          (mode != PracticeMode.realtime && answers.length > prompts.length) ||
          (mode != PracticeMode.realtime &&
              ended == null &&
              answers.length == prompts.length)) {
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
          mode: mode,
          started: DateTime.fromMicrosecondsSinceEpoch(row['started'] as int),
          ended: ended == null
              ? null
              : DateTime.fromMicrosecondsSinceEpoch(ended),
          answers: List.unmodifiable(answers),
          material: row['context_json'] == null
              ? null
              : MaterialContext.fromMap(
                  jsonDecode(row['context_json'] as String),
                ),
          repeatOrigin: row['origin_json'] == null
              ? null
              : RepeatOrigin.fromMap(jsonDecode(row['origin_json'] as String)),
        ),
      );
    }
    return result;
  });

  Future<void> delete(String? id) => _db.transaction((tx) async {
    final ids = <String>[];
    if (id == null) {
      ids.addAll(
        (await tx.query(
          'sessions',
          columns: const ['id'],
        )).map((row) => row['id'] as String),
      );
    } else {
      ids.add(id);
      final dependent = await tx.query(
        'sessions',
        columns: const ['id'],
        where: 'origin_json LIKE ?',
        whereArgs: ['%"sourceSessionId":"$id"%'],
      );
      ids.addAll(dependent.map((row) => row['id'] as String));
    }
    if (ids.isEmpty) {
      if (id == null) await tx.delete('learner_point_state');
      return;
    }
    final placeholders = List.filled(ids.length, '?').join(',');
    for (final table in [
      'turns',
      'realtime_turns',
      'realtime_turn_events',
      'learner_evidence',
    ]) {
      await tx.delete(
        table,
        where: 'session_id IN ($placeholders)',
        whereArgs: ids,
      );
    }
    await tx.delete('sessions', where: 'id IN ($placeholders)', whereArgs: ids);
    if (id == null) {
      await tx.delete('learner_point_state');
    }
  });

  Future<bool> beginRealtimeTurn({
    required String sessionId,
    required int turnId,
    required int generation,
    DateTime? started,
  }) async {
    if (turnId <= 0 || generation <= 0) {
      throw ArgumentError('Turn and generation must be positive');
    }
    final timestamp = (started ?? DateTime.now()).microsecondsSinceEpoch;
    return _db.transaction((tx) async {
      final exists = await tx.query(
        'sessions',
        columns: const ['id'],
        where: 'id = ?',
        whereArgs: [sessionId],
        limit: 1,
      );
      if (exists.isEmpty) return false;
      final inserted = await tx.insert('realtime_turns', {
        'session_id': sessionId,
        'turn_id': turnId,
        'generation': generation,
        'last_event_id': 'local:$turnId',
        'status': RealtimeTurnStatus.recording.name,
        'started': timestamp,
        'updated': timestamp,
      }, conflictAlgorithm: ConflictAlgorithm.ignore);
      return inserted != 0;
    });
  }

  Future<bool> updateRealtimeTurn({
    required String sessionId,
    required int turnId,
    required int generation,
    required String eventId,
    RealtimeTurnStatus? status,
    String? userTranscript,
    String? assistantText,
    int? playedMs,
    DateTime? updated,
  }) async {
    if (turnId <= 0 || generation <= 0 || eventId.trim().isEmpty) {
      throw ArgumentError('Turn, generation and event ID are required');
    }
    if (playedMs != null && playedMs < 0) {
      throw ArgumentError('Played duration cannot be negative');
    }
    return _db.transaction((tx) async {
      final rows = await tx.query(
        'realtime_turns',
        columns: const ['status'],
        where: 'session_id = ? AND turn_id = ? AND generation = ?',
        whereArgs: [sessionId, turnId, generation],
        limit: 1,
      );
      if (rows.isEmpty) return false;
      if (RealtimeTurnStatus.values
          .byName(rows.single['status'] as String)
          .terminal) {
        return false;
      }
      final insertedEvent = await tx.insert('realtime_turn_events', {
        'session_id': sessionId,
        'turn_id': turnId,
        'generation': generation,
        'event_id': eventId,
        'received': (updated ?? DateTime.now()).microsecondsSinceEpoch,
      }, conflictAlgorithm: ConflictAlgorithm.ignore);
      if (insertedEvent == 0) return false;
      final values = <String, Object?>{
        'last_event_id': eventId,
        'updated': (updated ?? DateTime.now()).microsecondsSinceEpoch,
      };
      if (status != null) values['status'] = status.name;
      if (userTranscript != null) values['user_transcript'] = userTranscript;
      if (assistantText != null) values['assistant_text'] = assistantText;
      if (playedMs != null) values['played_ms'] = playedMs;
      final changed = await tx.update(
        'realtime_turns',
        values,
        where:
            'session_id = ? AND turn_id = ? AND generation = ? AND status NOT IN (?, ?, ?)',
        whereArgs: [
          sessionId,
          turnId,
          generation,
          RealtimeTurnStatus.completed.name,
          RealtimeTurnStatus.cancelled.name,
          RealtimeTurnStatus.failed.name,
        ],
      );
      return changed == 1;
    });
  }

  Future<bool> updateRealtimePlayback({
    required String sessionId,
    required int turnId,
    required int generation,
    required String eventId,
    required int playedMs,
    DateTime? updated,
  }) async {
    if (turnId <= 0 || generation <= 0 || eventId.trim().isEmpty) {
      throw ArgumentError('Turn, generation and event ID are required');
    }
    if (playedMs < 0) {
      throw ArgumentError('Played duration cannot be negative');
    }
    final timestamp = (updated ?? DateTime.now()).microsecondsSinceEpoch;
    return _db.transaction((tx) async {
      final rows = await tx.query(
        'realtime_turns',
        columns: const ['status'],
        where: 'session_id = ? AND turn_id = ? AND generation = ?',
        whereArgs: [sessionId, turnId, generation],
        limit: 1,
      );
      if (rows.isEmpty) return false;
      final insertedEvent = await tx.insert('realtime_turn_events', {
        'session_id': sessionId,
        'turn_id': turnId,
        'generation': generation,
        'event_id': eventId,
        'received': timestamp,
      }, conflictAlgorithm: ConflictAlgorithm.ignore);
      if (insertedEvent == 0) return false;
      final changed = await tx.update(
        'realtime_turns',
        {'last_event_id': eventId, 'played_ms': playedMs, 'updated': timestamp},
        where: 'session_id = ? AND turn_id = ? AND generation = ?',
        whereArgs: [sessionId, turnId, generation],
      );
      return changed == 1;
    });
  }

  Future<List<RealtimeTurn>> loadRealtimeTurns(String sessionId) async {
    final rows = await _db.query(
      'realtime_turns',
      where: 'session_id = ?',
      whereArgs: [sessionId],
      orderBy: 'turn_id',
    );
    return [
      for (final row in rows)
        RealtimeTurn(
          sessionId: row['session_id'] as String,
          turnId: row['turn_id'] as int,
          generation: row['generation'] as int,
          lastEventId: row['last_event_id'] as String,
          status: RealtimeTurnStatus.values.byName(row['status'] as String),
          started: DateTime.fromMicrosecondsSinceEpoch(row['started'] as int),
          updated: DateTime.fromMicrosecondsSinceEpoch(row['updated'] as int),
          userTranscript: row['user_transcript'] as String?,
          assistantText: row['assistant_text'] as String?,
          playedMs: row['played_ms'] as int,
        ),
    ];
  }

  Future<void> rememberEvidence(LearnerEvidence evidence) async {
    final updated = await _db.update(
      'learner_evidence',
      {
        'retracted_at': null,
        'confirmed_at': evidence.confirmedAt.microsecondsSinceEpoch,
        'learner_text': evidence.learnerText,
        'suggested_span': evidence.suggestedSpan,
        'knowledge_point_label': evidence.knowledgePointLabel,
      },
      where:
          'session_id = ? AND turn_ref = ? AND knowledge_point = ? AND wrong_span = ?',
      whereArgs: [
        evidence.sessionId,
        evidence.turnRef,
        evidence.knowledgePoint,
        evidence.wrongSpan,
      ],
    );
    if (updated > 0) return;
    await _db.insert(
      'learner_evidence',
      evidence.toRow(),
      conflictAlgorithm: ConflictAlgorithm.ignore,
    );
  }

  Future<bool> retractEvidence(String id) async {
    final changed = await _db.update(
      'learner_evidence',
      {'retracted_at': DateTime.now().microsecondsSinceEpoch},
      where: 'id = ? AND retracted_at IS NULL',
      whereArgs: [id],
    );
    return changed == 1;
  }

  Future<List<LearnerEvidence>> loadEvidence({String? sessionId}) async {
    final rows = await _db.query(
      'learner_evidence',
      where: sessionId == null ? null : 'session_id = ?',
      whereArgs: sessionId == null ? null : [sessionId],
      orderBy: 'confirmed_at DESC',
    );
    return [for (final row in rows) LearnerEvidence.fromRow(row)];
  }

  Future<void> setPointResolved(
    String knowledgePoint, {
    required bool resolved,
  }) async {
    await _db.insert('learner_point_state', {
      'knowledge_point': knowledgePoint,
      'status': resolved ? 'resolved' : 'active',
      'updated_at': DateTime.now().microsecondsSinceEpoch,
    }, conflictAlgorithm: ConflictAlgorithm.replace);
  }

  Future<Set<String>> loadResolvedPoints() async {
    final rows = await _db.query(
      'learner_point_state',
      columns: const ['knowledge_point'],
      where: 'status = ?',
      whereArgs: const ['resolved'],
    );
    return {for (final row in rows) row['knowledge_point'] as String};
  }

  Future<LearnerProfile> loadLearnerProfile() async =>
      buildLearnerProfile(await loadEvidence(), await loadResolvedPoints());
}
