class LearnerEvidence {
  const LearnerEvidence({
    required this.id,
    required this.sessionId,
    required this.sourceKind,
    required this.turnRef,
    required this.knowledgePoint,
    required this.knowledgePointLabel,
    required this.learnerText,
    required this.wrongSpan,
    required this.suggestedSpan,
    required this.confirmedAt,
    this.retractedAt,
  });

  final String id;
  final String sessionId;
  final String sourceKind;
  final int turnRef;
  final String knowledgePoint;
  final String knowledgePointLabel;
  final String learnerText;
  final String wrongSpan;
  final String suggestedSpan;
  final DateTime confirmedAt;
  final DateTime? retractedAt;

  bool get retracted => retractedAt != null;

  Map<String, Object?> toRow() => {
    'id': id,
    'session_id': sessionId,
    'source_kind': sourceKind,
    'turn_ref': turnRef,
    'knowledge_point': knowledgePoint,
    'knowledge_point_label': knowledgePointLabel,
    'learner_text': learnerText,
    'wrong_span': wrongSpan,
    'suggested_span': suggestedSpan,
    'confirmed_at': confirmedAt.microsecondsSinceEpoch,
    'retracted_at': retractedAt?.microsecondsSinceEpoch,
  };

  factory LearnerEvidence.fromRow(Map<String, Object?> row) => LearnerEvidence(
    id: row['id'] as String,
    sessionId: row['session_id'] as String,
    sourceKind: row['source_kind'] as String,
    turnRef: row['turn_ref'] as int,
    knowledgePoint: row['knowledge_point'] as String,
    knowledgePointLabel: row['knowledge_point_label'] as String,
    learnerText: row['learner_text'] as String,
    wrongSpan: row['wrong_span'] as String,
    suggestedSpan: row['suggested_span'] as String,
    confirmedAt: DateTime.fromMicrosecondsSinceEpoch(
      row['confirmed_at'] as int,
    ),
    retractedAt: row['retracted_at'] == null
        ? null
        : DateTime.fromMicrosecondsSinceEpoch(row['retracted_at'] as int),
  );
}

class LearnerFocus {
  const LearnerFocus({
    required this.knowledgePoint,
    required this.wrongSpan,
    required this.suggestedSpan,
  });

  final String knowledgePoint;
  final String wrongSpan;
  final String suggestedSpan;

  Map<String, String> toJson() => {
    'knowledge_point': knowledgePoint,
    'wrong_span': wrongSpan,
    'suggested_span': suggestedSpan,
  };
}

class LearnerPointSummary {
  const LearnerPointSummary({
    required this.knowledgePoint,
    required this.label,
    required this.evidenceCount,
    required this.lastConfirmedAt,
    required this.resolved,
    required this.latestWrongSpan,
    required this.latestSuggestedSpan,
    required this.evidence,
  });

  final String knowledgePoint;
  final String label;
  final int evidenceCount;
  final DateTime lastConfirmedAt;
  final bool resolved;
  final String latestWrongSpan;
  final String latestSuggestedSpan;
  final List<LearnerEvidence> evidence;
}

class LearnerProfile {
  const LearnerProfile(this.points);

  final List<LearnerPointSummary> points;

  bool get isEmpty => points.isEmpty;

  List<LearnerFocus> focus({int limit = 3}) => [
    for (final point in points.where((p) => !p.resolved).take(limit))
      LearnerFocus(
        knowledgePoint: point.knowledgePoint,
        wrongSpan: point.latestWrongSpan,
        suggestedSpan: point.latestSuggestedSpan,
      ),
  ];
}

LearnerProfile buildLearnerProfile(
  List<LearnerEvidence> evidence,
  Set<String> resolvedPoints,
) {
  final grouped = <String, List<LearnerEvidence>>{};
  for (final row in evidence.where((row) => !row.retracted)) {
    grouped.putIfAbsent(row.knowledgePoint, () => []).add(row);
  }
  final points = <LearnerPointSummary>[];
  for (final entry in grouped.entries) {
    final rows = entry.value
      ..sort((a, b) => b.confirmedAt.compareTo(a.confirmedAt));
    points.add(
      LearnerPointSummary(
        knowledgePoint: entry.key,
        label: rows.first.knowledgePointLabel,
        evidenceCount: rows.length,
        lastConfirmedAt: rows.first.confirmedAt,
        resolved: resolvedPoints.contains(entry.key),
        latestWrongSpan: rows.first.wrongSpan,
        latestSuggestedSpan: rows.first.suggestedSpan,
        evidence: List.unmodifiable(rows),
      ),
    );
  }
  points.sort((a, b) {
    if (a.resolved != b.resolved) return a.resolved ? 1 : -1;
    final byCount = b.evidenceCount.compareTo(a.evidenceCount);
    if (byCount != 0) return byCount;
    return b.lastConfirmedAt.compareTo(a.lastConfirmedAt);
  });
  return LearnerProfile(List.unmodifiable(points));
}
