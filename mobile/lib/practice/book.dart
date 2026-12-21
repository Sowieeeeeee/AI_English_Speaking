import 'package:flutter/foundation.dart';

import '../data/practice_database.dart';
import 'lesson.dart';

class PracticeBook extends ChangeNotifier {
  PracticeBook._(this._storage);
  @visibleForTesting
  PracticeBook.inMemory() : this._(null);
  final PracticeDatabase? _storage;
  PracticeDatabase? get database => _storage;
  final _sessions = <String, Practice>{};

  static Future<PracticeBook> restore(PracticeDatabase db) async {
    final book = PracticeBook._(db);
    for (final session in await db.load()) {
      book._sessions[session.id] = session;
    }
    return book;
  }

  List<Practice> get sessions => _sessions.values.toList().reversed.toList();
  Practice? find(String id) => _sessions[id];

  Future<Practice> start(
    Lesson lesson,
    PracticeMode mode, {
    String? id,
    MaterialContext? material,
    RepeatOrigin? repeatOrigin,
  }) async {
    final session = Practice.start(
      lesson,
      mode,
      id: id,
      material: material,
      repeatOrigin: repeatOrigin,
    );
    if (_sessions.containsKey(session.id)) {
      throw StateError('Practice already exists');
    }
    await _storage?.create(session);
    _sessions[session.id] = session;
    notifyListeners();
    return session;
  }

  Future<Practice> startRepeat({
    required Practice source,
    required int turnIndex,
    required String target,
    required String correction,
  }) async {
    final prompt = source.lesson.prompts.isEmpty
        ? const Prompt(
            'Tell me about a recent experience.',
            'Use the target expression in a complete answer.',
            '',
          )
        : source.lesson.prompts[(turnIndex ~/ 2).clamp(
            0,
            source.lesson.prompts.length - 1,
          )];
    final lesson = Lesson(
      source.lesson.scene,
      '重练 · ${target.isEmpty ? source.lesson.title : target}',
      source.lesson.role,
      [
        Prompt(
          prompt.line,
          '这次请使用目标表达：${target.isEmpty ? '更准确的时态和句型' : target}',
          correction,
        ),
        Prompt(
          'Can you give one more specific detail?',
          '补充一个具体细节，并保持句子完整。',
          correction,
        ),
      ],
    );
    return start(
      lesson,
      PracticeMode.guided,
      repeatOrigin: RepeatOrigin(
        sourceSessionId: source.id,
        sourceTurnIndex: turnIndex,
        target: target,
        correction: correction,
      ),
    );
  }

  Future<void> save(Practice previous, Practice next) async {
    if (previous.finished &&
        identical(previous, next) &&
        identical(find(previous.id), previous)) {
      return;
    }
    if (find(previous.id) != previous || previous.id != next.id) {
      throw StateError('Practice changed');
    }
    await _storage?.save(previous, next);
    if (find(previous.id) != previous) throw StateError('Practice changed');
    _sessions[next.id] = next;
    notifyListeners();
  }

  Future<void> remove(String id) async {
    await _storage?.delete(id);
    _sessions.remove(id);
    notifyListeners();
  }

  Future<void> clear() async {
    await _storage?.delete(null);
    _sessions.clear();
    notifyListeners();
  }
}
