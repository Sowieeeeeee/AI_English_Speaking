import 'package:flutter/foundation.dart';

import 'lesson.dart';

class PracticeBook extends ChangeNotifier {
  final _sessions = <String, Practice>{};

  List<Practice> get sessions => _sessions.values.toList().reversed.toList();
  Practice? find(String id) => _sessions[id];

  Future<Practice> start(Lesson lesson, PracticeMode mode) async {
    final session = Practice.start(lesson, mode);
    _sessions[session.id] = session;
    notifyListeners();
    return session;
  }

  Future<void> save(Practice previous, Practice next) async {
    if (find(previous.id) != previous || previous.id != next.id) {
      throw StateError('Practice changed');
    }
    _sessions[next.id] = next;
    notifyListeners();
  }

  Future<void> remove(String id) async {
    _sessions.remove(id);
    notifyListeners();
  }

  Future<void> clear() async {
    _sessions.clear();
    notifyListeners();
  }
}
