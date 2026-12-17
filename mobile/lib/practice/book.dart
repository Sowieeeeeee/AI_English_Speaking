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

  Future<Practice> start(Lesson lesson, PracticeMode mode, {String? id}) async {
    final session = Practice.start(lesson, mode, id: id);
    if (_sessions.containsKey(session.id)) {
      throw StateError('Practice already exists');
    }
    await _storage?.create(session);
    _sessions[session.id] = session;
    notifyListeners();
    return session;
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
