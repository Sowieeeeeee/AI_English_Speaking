import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:http/http.dart' as http;
import 'package:web_socket_channel/web_socket_channel.dart';

import '../data/learner_memory.dart';
import 'realtime_client.dart';

class BackendGatewayConfig {
  const BackendGatewayConfig({
    required this.httpBase,
    this.requestTimeout = const Duration(seconds: 30),
  });

  final Uri httpBase;
  final Duration requestTimeout;

  Uri sessionStartUri() => httpBase.resolve('/api/session/start');

  Uri realtimeOptionsUri() => httpBase.resolve('/api/realtime/options');

  Uri contextPreviewUri() => httpBase.resolve('/api/context/preview');

  Uri sessionSummaryUri(String sessionId) => httpBase.resolve(
    '/api/session/${Uri.encodeComponent(sessionId)}/summary',
  );

  Uri sessionRescoreUri(String sessionId) => httpBase.resolve(
    '/api/session/${Uri.encodeComponent(sessionId)}/rescore',
  );

  Uri realtimeUri(String sessionId, {String? audioFormat}) {
    final scheme = switch (httpBase.scheme) {
      'https' => 'wss',
      'http' => 'ws',
      _ => throw const BackendGatewayException('后端地址必须使用 HTTP 或 HTTPS'),
    };
    final uri = Uri(
      scheme: scheme,
      host: httpBase.host,
      port: httpBase.hasPort ? httpBase.port : null,
      pathSegments: const ['api', 'realtime'],
    ).replace(pathSegments: ['api', 'realtime', sessionId]);
    return audioFormat == null
        ? uri
        : uri.replace(queryParameters: {'audio_format': audioFormat});
  }

  static BackendGatewayConfig parse(String value) {
    final uri = Uri.tryParse(value.trim());
    if (uri == null ||
        uri.host.isEmpty ||
        !{'http', 'https'}.contains(uri.scheme)) {
      throw const BackendGatewayException('后端地址必须是完整的 HTTP 或 HTTPS 地址');
    }
    if (uri.userInfo.isNotEmpty ||
        uri.queryParameters.isNotEmpty ||
        uri.fragment.isNotEmpty) {
      throw const BackendGatewayException('后端地址不能包含用户信息、查询参数或片段');
    }
    return BackendGatewayConfig(httpBase: uri);
  }
}

class BackendGatewayClient {
  BackendGatewayClient({required this.config, http.Client? httpClient})
    : _http = httpClient ?? http.Client();

  final BackendGatewayConfig config;
  final http.Client _http;

  Future<BackendSession> startSession({
    required String scenarioId,
    required String mode,
    String customSceneDescription = '',
    String customAiRole = '',
    String customUserRole = '',
    String contextText = '',
    String contextFilename = '',
    String realtimeProvider = '',
    String realtimeModel = '',
    List<LearnerFocus> learnerFocus = const [],
  }) async {
    final response = await _http
        .post(
          config.sessionStartUri(),
          headers: const {'Content-Type': 'application/json'},
          body: jsonEncode({
            'scenario_id': scenarioId,
            'mode': mode,
            if (mode == 'realtime') 'audio_format': 'pcm16',
            if (customSceneDescription.trim().isNotEmpty)
              'custom_scene_description': customSceneDescription.trim(),
            if (customAiRole.trim().isNotEmpty)
              'custom_ai_role': customAiRole.trim(),
            if (customUserRole.trim().isNotEmpty)
              'custom_user_role': customUserRole.trim(),
            if (contextText.trim().isNotEmpty)
              'context_text': contextText.trim(),
            if (contextFilename.trim().isNotEmpty)
              'context_filename': contextFilename.trim(),
            if (realtimeProvider.trim().isNotEmpty)
              'realtime_provider': realtimeProvider.trim(),
            if (realtimeModel.trim().isNotEmpty)
              'realtime_model': realtimeModel.trim(),
            if (learnerFocus.isNotEmpty)
              'learner_focus': [for (final item in learnerFocus) item.toJson()],
          }),
        )
        .timeout(config.requestTimeout);
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw BackendGatewayException('练习会话创建失败（HTTP ${response.statusCode}）');
    }
    return _parseSession(_decodeObject(response.body));
  }

  Future<BackendRealtimeOptions> getRealtimeOptions() async {
    final response = await _http
        .get(config.realtimeOptionsUri())
        .timeout(config.requestTimeout);
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw BackendGatewayException('实时模型列表读取失败（HTTP ${response.statusCode}）');
    }
    return BackendRealtimeOptions.fromJson(_decodeObject(response.body));
  }

  Future<BackendMaterialPreview> previewMaterial({
    required String scenarioId,
    required String filename,
    required Uint8List bytes,
  }) async {
    if (bytes.isEmpty) {
      throw const BackendGatewayException('资料文件为空');
    }
    final request = http.MultipartRequest('POST', config.contextPreviewUri())
      ..fields['scenario_id'] = scenarioId
      ..files.add(
        http.MultipartFile.fromBytes('context_file', bytes, filename: filename),
      );
    final streamed = await _http.send(request).timeout(config.requestTimeout);
    final body = await streamed.stream.bytesToString();
    if (streamed.statusCode < 200 || streamed.statusCode >= 300) {
      throw BackendGatewayException('资料预览失败（HTTP ${streamed.statusCode}）');
    }
    return BackendMaterialPreview.fromJson(_decodeObject(body));
  }

  RealtimeTransport transportFor(String sessionId) {
    return BackendRealtimeTransport(
      config.realtimeUri(sessionId, audioFormat: 'pcm16'),
    );
  }

  Future<void> endSession(String sessionId) async {
    final response = await _http
        .post(
          config.httpBase.resolve('/api/session/end'),
          headers: const {'Content-Type': 'application/json'},
          body: jsonEncode({'session_id': sessionId}),
        )
        .timeout(config.requestTimeout);
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw BackendGatewayException('练习会话结束失败（HTTP ${response.statusCode}）');
    }
  }

  Future<BackendSession> resumeSession(String sessionId) async {
    final response = await _http
        .post(
          config.httpBase.resolve(
            '/api/session/${Uri.encodeComponent(sessionId)}/resume',
          ),
          headers: const {'Content-Type': 'application/json'},
          body: jsonEncode({'audio_format': 'pcm16'}),
        )
        .timeout(config.requestTimeout);
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw BackendGatewayException('练习会话恢复失败（HTTP ${response.statusCode}）');
    }
    return _parseSession(_decodeObject(response.body));
  }

  Future<BackendSessionSummary> getSessionSummary(String sessionId) async {
    final response = await _http
        .get(config.sessionSummaryUri(sessionId))
        .timeout(config.requestTimeout);
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw BackendGatewayException('复盘读取失败（HTTP ${response.statusCode}）');
    }
    return BackendSessionSummary.fromJson(_decodeObject(response.body));
  }

  Future<BackendSessionSummary> rescoreSession(String sessionId) async {
    final response = await _http
        .post(config.sessionRescoreUri(sessionId))
        .timeout(config.requestTimeout);
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw BackendGatewayException('重新评估失败（HTTP ${response.statusCode}）');
    }
    return BackendSessionSummary.fromJson(_decodeObject(response.body));
  }

  void close() => _http.close();

  static Map<String, dynamic> _decodeObject(String value) {
    final decoded = jsonDecode(value);
    if (decoded is! Map<String, dynamic>) {
      throw const BackendGatewayException('后端返回格式错误');
    }
    return decoded;
  }

  static BackendSession _parseSession(Map<String, dynamic> body) {
    final sessionId = body['session_id'];
    if (sessionId is! String || sessionId.trim().isEmpty) {
      throw const BackendGatewayException('后端没有返回会话标识');
    }
    return BackendSession(
      id: sessionId,
      roleLabel: body['role_label'] as String? ?? '',
      openingReply: body['opening_reply'] as String? ?? '',
      openingAudioBase64: body['opening_audio_base64'] as String? ?? '',
      openingAudioMime: body['opening_audio_mime'] as String? ?? 'audio/mpeg',
      material: BackendMaterialPreview.fromJson(body),
      realtimeProvider: body['realtime_provider'] as String? ?? 'pipeline',
      realtimeModel:
          body['realtime_model'] as String? ?? 'pipeline-asr-llm-tts',
    );
  }
}

class BackendSession {
  const BackendSession({
    required this.id,
    required this.roleLabel,
    required this.openingReply,
    required this.openingAudioBase64,
    required this.openingAudioMime,
    this.material,
    this.realtimeProvider = 'pipeline',
    this.realtimeModel = 'pipeline-asr-llm-tts',
  });

  final String id;
  final String roleLabel;
  final String openingReply;
  final String openingAudioBase64;
  final String openingAudioMime;
  final BackendMaterialPreview? material;
  final String realtimeProvider;
  final String realtimeModel;
}

class BackendRealtimeOptions {
  const BackendRealtimeOptions({
    required this.selectedProvider,
    required this.selectedModel,
    required this.options,
  });

  final String selectedProvider;
  final String selectedModel;
  final List<BackendRealtimeOption> options;

  factory BackendRealtimeOptions.fromJson(Map<String, dynamic> body) {
    final raw = body['options'];
    return BackendRealtimeOptions(
      selectedProvider: body['selected_provider'] as String? ?? 'pipeline',
      selectedModel:
          body['selected_model'] as String? ?? 'pipeline-asr-llm-tts',
      options: raw is List
          ? raw
                .whereType<Map>()
                .map(
                  (item) => BackendRealtimeOption.fromJson(
                    Map<String, dynamic>.from(item),
                  ),
                )
                .where(
                  (item) => item.provider.isNotEmpty && item.model.isNotEmpty,
                )
                .toList()
          : const [],
    );
  }
}

class BackendRealtimeOption {
  const BackendRealtimeOption({
    required this.provider,
    required this.model,
    required this.label,
    required this.configured,
  });

  final String provider;
  final String model;
  final String label;
  final bool configured;

  factory BackendRealtimeOption.fromJson(Map<String, dynamic> body) =>
      BackendRealtimeOption(
        provider: body['provider'] as String? ?? '',
        model: body['model'] as String? ?? '',
        label: body['label'] as String? ?? '',
        configured: body['configured'] as bool? ?? false,
      );
}

class BackendMaterialPreview {
  const BackendMaterialPreview({
    this.filename = '',
    this.excerpt = '',
    this.preview = '',
    this.outline = '',
    this.pageCount = 0,
    this.extractionMethod = '',
    this.contextLoaded = false,
    this.sections = const [],
  });

  final String filename;
  final String excerpt;
  final String preview;
  final String outline;
  final int pageCount;
  final String extractionMethod;
  final bool contextLoaded;
  final List<Map<String, dynamic>> sections;

  factory BackendMaterialPreview.fromJson(Map<String, dynamic> body) {
    final rawSections = body['sections'];
    return BackendMaterialPreview(
      filename:
          body['context_filename'] as String? ??
          body['filename'] as String? ??
          '',
      excerpt:
          body['context_excerpt'] as String? ??
          body['excerpt'] as String? ??
          '',
      preview:
          body['context_preview'] as String? ??
          body['preview'] as String? ??
          '',
      outline:
          body['context_outline'] as String? ??
          body['outline_text'] as String? ??
          '',
      pageCount:
          (body['context_page_count'] as num?)?.toInt() ??
          (body['page_count'] as num?)?.toInt() ??
          0,
      extractionMethod: body['extraction_method'] as String? ?? '',
      contextLoaded: body['context_loaded'] as bool? ?? false,
      sections: rawSections is List
          ? rawSections
                .whereType<Map>()
                .map((item) => Map<String, dynamic>.from(item))
                .toList()
          : const [],
    );
  }
}

class BackendSessionSummary {
  const BackendSessionSummary({
    required this.sessionId,
    required this.turns,
    this.scoringStatus = 'unavailable',
    this.scoringError = '',
    this.scoringMock = true,
    this.scores = const [],
    this.contextFilename = '',
  });

  final String sessionId;
  final List<BackendTranscriptTurn> turns;
  final String scoringStatus;
  final String scoringError;
  final bool scoringMock;
  final List<BackendScoreDetail> scores;
  final String contextFilename;

  bool get assessed => scoringStatus == 'completed' || scoringStatus == 'mock';

  String? learnerTextAt(int turnIndex) {
    if (turnIndex < 0 || turnIndex >= turns.length) return null;
    final turn = turns[turnIndex];
    return turn.role == 'user' ? turn.text : null;
  }

  factory BackendSessionSummary.fromJson(Map<String, dynamic> body) {
    final rawTurns = body['turns'];
    final rawScoring = body['scoring'];
    final scoring = rawScoring is Map<String, dynamic> ? rawScoring : null;
    final rawScores = scoring?['turns'];
    return BackendSessionSummary(
      sessionId: body['session_id'] as String? ?? '',
      turns: rawTurns is List
          ? rawTurns
                .whereType<Map>()
                .map(
                  (item) => BackendTranscriptTurn.fromJson(
                    Map<String, dynamic>.from(item),
                  ),
                )
                .toList()
          : const [],
      scoringStatus: scoring?['status'] as String? ?? 'unavailable',
      scoringError: scoring?['error'] as String? ?? '',
      scoringMock: scoring?['mock'] as bool? ?? true,
      scores: rawScores is List
          ? rawScores
                .whereType<Map>()
                .map(
                  (item) => BackendScoreDetail.fromJson(
                    Map<String, dynamic>.from(item),
                  ),
                )
                .toList()
                .toList()
          : const [],
      contextFilename: body['context_filename'] as String? ?? '',
    );
  }
}

class BackendTranscriptTurn {
  const BackendTranscriptTurn({
    required this.role,
    required this.text,
    this.kind,
  });
  final String role;
  final String text;
  final String? kind;
  factory BackendTranscriptTurn.fromJson(Map<String, dynamic> body) =>
      BackendTranscriptTurn(
        role: body['role'] as String? ?? '',
        text: body['text'] as String? ?? '',
        kind: body['kind'] as String?,
      );
}

class BackendScoreDetail {
  const BackendScoreDetail({
    required this.turnIndex,
    this.feedback = '',
    this.correction = '',
    this.overall = 0,
    this.hasChinese = false,
    this.knowledgePoint = '',
    this.knowledgePointLabel = '',
    this.wrongSpan = '',
    this.suggestedSpan = '',
  });
  final int turnIndex;
  final String feedback;
  final String correction;
  final int overall;
  final bool hasChinese;
  final String knowledgePoint;
  final String knowledgePointLabel;
  final String wrongSpan;
  final String suggestedSpan;

  bool get hasSuggestion =>
      knowledgePoint.isNotEmpty &&
      wrongSpan.isNotEmpty &&
      suggestedSpan.isNotEmpty;
  factory BackendScoreDetail.fromJson(Map<String, dynamic> body) =>
      BackendScoreDetail(
        turnIndex: (body['turn_index'] as num?)?.toInt() ?? 0,
        feedback: body['feedback'] as String? ?? '',
        correction: body['correction'] as String? ?? '',
        overall: (body['overall'] as num?)?.toInt() ?? 0,
        hasChinese: body['has_chinese'] as bool? ?? false,
        knowledgePoint: body['knowledge_point'] as String? ?? '',
        knowledgePointLabel: body['knowledge_point_label'] as String? ?? '',
        wrongSpan: body['wrong_span'] as String? ?? '',
        suggestedSpan: body['suggested_span'] as String? ?? '',
      );
}

class BackendRealtimeTransport
    implements RealtimeTransport, RealtimeEventSource {
  BackendRealtimeTransport(this.uri);

  final Uri uri;
  WebSocketChannel? _channel;
  StreamSubscription<Object?>? _subscription;
  void Function(RealtimeEvent event)? _onEvent;
  String? _sessionId;
  int _generation = 0;
  int _turnId = 0;
  bool _closing = false;

  @override
  void bind(void Function(RealtimeEvent event) onEvent) {
    _onEvent = onEvent;
  }

  @override
  Future<void> connect({
    required String sessionId,
    required int generation,
  }) async {
    _closing = false;
    _sessionId = sessionId;
    _generation = generation;
    final channel = WebSocketChannel.connect(uri);
    _channel = channel;
    await channel.ready;
    _subscription = channel.stream.listen(
      _handleMessage,
      onError: (Object error, StackTrace stack) {
        _markDisconnected(channel, 'realtime_transport');
      },
      onDone: () => _markDisconnected(channel, 'realtime_closed'),
    );
  }

  @override
  Future<void> sendAudio(Uint8List pcm16) async {
    final channel = _channel;
    if (channel == null) throw const BackendGatewayException('实时连接尚未建立');
    channel.sink.add(pcm16);
  }

  @override
  Future<void> commit({required int turnId}) async {
    _turnId = turnId;
    _sendCommand('commit');
  }

  @override
  Future<void> interrupt({required int turnId}) async {
    _sendCommand('speech_started');
  }

  @override
  Future<void> close() async {
    _closing = true;
    await _subscription?.cancel();
    _subscription = null;
    final channel = _channel;
    _channel = null;
    await channel?.sink.close();
    _closing = false;
  }

  void _markDisconnected(WebSocketChannel channel, String code) {
    if (_closing || !identical(channel, _channel)) return;
    _channel = null;
    _subscription = null;
    _onEvent?.call(
      RealtimeEvent(
        sessionId: _sessionId ?? '',
        generation: _generation,
        turnId: _turnId,
        eventId: '$code:${DateTime.now().microsecondsSinceEpoch}',
        type: RealtimeEventType.error,
        code: code,
      ),
    );
  }

  void _sendCommand(String type) {
    final channel = _channel;
    if (channel == null) throw const BackendGatewayException('实时连接尚未建立');
    channel.sink.add(jsonEncode({'type': type}));
  }

  void _handleMessage(Object? message) {
    if (message is! String) return;
    final body = jsonDecode(message);
    if (body is! Map<String, dynamic>) return;
    final event = body['event'];
    final type = switch (event) {
      'ready' => RealtimeEventType.ready,
      'transcription_final' => RealtimeEventType.transcript,
      'reply_text' => RealtimeEventType.assistantText,
      'reply_audio' => RealtimeEventType.audioDelta,
      'turn_complete' => RealtimeEventType.completed,
      'turn_cancelled' ||
      'cancelled' ||
      'interrupted' => RealtimeEventType.cancelled,
      'error' => RealtimeEventType.error,
      _ => null,
    };
    if (type == null) return;
    final serverTurnId = (body['generation'] as num?)?.toInt() ?? _turnId;
    final turnId = serverTurnId > 0 ? serverTurnId : _turnId;
    final audio = type == RealtimeEventType.audioDelta
        ? _decodeAudio(body['audio_base64'])
        : null;
    _onEvent?.call(
      RealtimeEvent(
        sessionId: _sessionId ?? '',
        generation: _generation,
        turnId: turnId,
        eventId:
            '${event ?? 'unknown'}:$_generation:$turnId:${DateTime.now().microsecondsSinceEpoch}',
        type: type,
        text: body['text'] as String? ?? body['role_label'] as String?,
        audio: audio,
        code: body['code'] as String?,
      ),
    );
  }

  Uint8List? _decodeAudio(Object? value) {
    if (value is! String || value.isEmpty) return null;
    try {
      return Uint8List.fromList(base64Decode(value));
    } on FormatException {
      return null;
    }
  }
}

class BackendGatewayException implements Exception {
  const BackendGatewayException(this.message);
  final String message;

  @override
  String toString() => message;
}
