enum RealtimeTurnStatus {
  recording,
  waiting,
  partial,
  completed,
  cancelled,
  failed;

  bool get terminal => switch (this) {
    completed || cancelled || failed => true,
    recording || waiting || partial => false,
  };
}

class RealtimeTurn {
  const RealtimeTurn({
    required this.sessionId,
    required this.turnId,
    required this.generation,
    required this.lastEventId,
    required this.status,
    required this.started,
    required this.updated,
    this.userTranscript,
    this.assistantText,
    this.playedMs = 0,
  });

  final String sessionId;
  final int turnId;
  final int generation;
  final String lastEventId;
  final RealtimeTurnStatus status;
  final DateTime started;
  final DateTime updated;
  final String? userTranscript;
  final String? assistantText;
  final int playedMs;
}
