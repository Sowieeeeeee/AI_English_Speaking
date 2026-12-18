import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:http/http.dart' as http;
import 'package:web_socket_channel/web_socket_channel.dart';

import 'realtime_client.dart';

class BackendGatewayConfig {
  const BackendGatewayConfig({
    required this.httpBase,
    this.requestTimeout = const Duration(seconds: 30),
  });

  final Uri httpBase;
  final Duration requestTimeout;

  Uri sessionStartUri() => httpBase.resolve('/api/session/start');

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
          }),
        )
        .timeout(config.requestTimeout);
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw BackendGatewayException('练习会话创建失败（HTTP ${response.statusCode}）');
    }
    return _parseSession(_decodeObject(response.body));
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
  });

  final String id;
  final String roleLabel;
  final String openingReply;
  final String openingAudioBase64;
  final String openingAudioMime;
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
