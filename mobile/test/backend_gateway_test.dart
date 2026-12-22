import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:speaking_coach/realtime/backend_gateway.dart';
import 'package:speaking_coach/data/learner_memory.dart';

class RecordingHttpClient extends http.BaseClient {
  http.Request? request;
  int statusCode = 200;
  String responseBody = '{}';

  @override
  Future<http.StreamedResponse> send(http.BaseRequest request) async {
    this.request = request as http.Request;
    return http.StreamedResponse(
      Stream<List<int>>.value(utf8.encode(responseBody)),
      statusCode,
      request: request,
      headers: const {'content-type': 'application/json'},
    );
  }
}

void main() {
  test('parses a backend URL and maps HTTPS to WSS', () {
    final config = BackendGatewayConfig.parse('https://coach.example.com');
    expect(
      config.sessionStartUri().toString(),
      'https://coach.example.com/api/session/start',
    );
    expect(
      config.realtimeUri('session id').toString(),
      'wss://coach.example.com/api/realtime/session%20id',
    );
  });

  test('rejects unsafe backend URL forms', () {
    for (final value in [
      'ftp://coach.example.com',
      'https://user:pass@coach.example.com',
      'https://coach.example.com?token=secret',
      'https://coach.example.com/#fragment',
    ]) {
      expect(
        () => BackendGatewayConfig.parse(value),
        throwsA(isA<BackendGatewayException>()),
      );
    }
  });

  test('starts a realtime backend session without exposing a key', () async {
    final client = RecordingHttpClient()
      ..responseBody = jsonEncode({
        'session_id': 'server-session-1',
        'role_label': 'Interviewer',
        'opening_reply': 'Tell me about your work.',
        'opening_audio_base64': '',
        'opening_audio_mime': 'audio/mpeg',
      });
    final gateway = BackendGatewayClient(
      config: BackendGatewayConfig.parse('https://coach.example.com'),
      httpClient: client,
    );

    final session = await gateway.startSession(
      scenarioId: 'interview',
      mode: 'realtime',
    );

    expect(session.id, 'server-session-1');
    expect(
      client.request?.url.toString(),
      'https://coach.example.com/api/session/start',
    );
    expect(client.request?.headers['authorization'], isNull);
    expect(client.request?.body, contains('"scenario_id":"interview"'));
    expect(client.request?.body, contains('"audio_format":"pcm16"'));
    expect(client.request?.body, isNot(contains('api_key')));
    gateway.close();
  });

  test('loads provider-neutral realtime options without a key', () async {
    final client = RecordingHttpClient()
      ..responseBody = jsonEncode({
        'selected_provider': 'qwen_audio',
        'selected_model': 'qwen-audio-3.1-realtime-flash',
        'options': [
          {
            'provider': 'qwen_audio',
            'model': 'qwen-audio-3.1-realtime-flash',
            'label': 'Qwen realtime',
            'configured': true,
          },
        ],
      });
    final gateway = BackendGatewayClient(
      config: BackendGatewayConfig.parse('https://coach.example.com'),
      httpClient: client,
    );

    final options = await gateway.getRealtimeOptions();

    expect(options.selectedProvider, 'qwen_audio');
    expect(options.options.single.model, 'qwen-audio-3.1-realtime-flash');
    expect(
      client.request?.url.toString(),
      'https://coach.example.com/api/realtime/options',
    );
    expect(client.request?.headers['authorization'], isNull);
    gateway.close();
  });

  test('sends an explicit model choice without sending a credential', () async {
    final client = RecordingHttpClient()
      ..responseBody = jsonEncode({
        'session_id': 'server-session-3',
        'role_label': 'Coach',
        'opening_reply': 'Welcome.',
        'opening_audio_base64': '',
        'opening_audio_mime': 'audio/mpeg',
      });
    final gateway = BackendGatewayClient(
      config: BackendGatewayConfig.parse('https://coach.example.com'),
      httpClient: client,
    );

    await gateway.startSession(
      scenarioId: 'interview',
      mode: 'realtime',
      realtimeProvider: 'qwen_audio',
      realtimeModel: 'qwen-audio-3.1-realtime-flash',
    );

    expect(client.request?.body, contains('qwen_audio'));
    expect(client.request?.body, contains('qwen-audio-3.1-realtime-flash'));
    expect(client.request?.body, isNot(contains('api_key')));
    gateway.close();
  });

  test(
    'sends only the confirmed material excerpt when starting a session',
    () async {
      final client = RecordingHttpClient()
        ..responseBody = jsonEncode({
          'session_id': 'server-session-2',
          'role_label': 'Interviewer',
          'opening_reply': 'Tell me more.',
          'opening_audio_base64': '',
          'opening_audio_mime': 'audio/mpeg',
        });
      final gateway = BackendGatewayClient(
        config: BackendGatewayConfig.parse('https://coach.example.com'),
        httpClient: client,
      );

      await gateway.startSession(
        scenarioId: 'interview',
        mode: 'realtime',
        contextText: 'Selected marker only',
        contextFilename: 'resume.txt',
      );

      expect(client.request?.body, contains('Selected marker only'));
      expect(client.request?.body, contains('resume.txt'));
      expect(client.request?.body, isNot(contains('UNSELECTED_MARKER')));
      gateway.close();
    },
  );

  test('requests raw PCM16 audio for the mobile realtime transport', () {
    final gateway = BackendGatewayClient(
      config: BackendGatewayConfig.parse('https://coach.example.com'),
    );

    final transport =
        gateway.transportFor('server-session-1') as BackendRealtimeTransport;
    expect(
      transport.uri.toString(),
      'wss://coach.example.com/api/realtime/server-session-1?audio_format=pcm16',
    );
    gateway.close();
  });

  test(
    'reports backend HTTP failures without returning response data',
    () async {
      final client = RecordingHttpClient()
        ..statusCode = 503
        ..responseBody = '{"detail":"provider key rejected"}';
      final gateway = BackendGatewayClient(
        config: BackendGatewayConfig.parse('https://coach.example.com'),
        httpClient: client,
      );

      await expectLater(
        gateway.startSession(scenarioId: 'interview', mode: 'realtime'),
        throwsA(
          isA<BackendGatewayException>().having(
            (error) => error.message,
            'message',
            contains('HTTP 503'),
          ),
        ),
      );
      gateway.close();
    },
  );

  test('resumes a realtime session without sending a credential', () async {
    final client = RecordingHttpClient()
      ..responseBody = jsonEncode({
        'session_id': 'server-session-1',
        'role_label': 'Interviewer',
        'opening_reply': 'Welcome back.',
        'opening_audio_base64': '',
        'opening_audio_mime': 'audio/mpeg',
      });
    final gateway = BackendGatewayClient(
      config: BackendGatewayConfig.parse('https://coach.example.com'),
      httpClient: client,
    );

    final session = await gateway.resumeSession('server-session-1');

    expect(session.openingReply, 'Welcome back.');
    expect(
      client.request?.url.toString(),
      'https://coach.example.com/api/session/server-session-1/resume',
    );
    expect(client.request?.headers['authorization'], isNull);
    expect(client.request?.body, contains('"audio_format":"pcm16"'));
    gateway.close();
  });

  test('parses a verified suggestion and the learner text it quotes', () async {
    final client = RecordingHttpClient()
      ..responseBody = jsonEncode({
        'session_id': 's1',
        'turns': [
          {'role': 'assistant', 'text': 'Tell me about your work.'},
          {'role': 'user', 'text': 'Yesterday I go to the office.'},
        ],
        'scoring': {
          'status': 'completed',
          'mock': false,
          'turns': [
            {
              'turn_index': 1,
              'feedback': 'Watch the past tense.',
              'correction': 'Yesterday I went to the office.',
              'overall': 6,
              'knowledge_point': 'tense.simple_past',
              'knowledge_point_label': '一般过去时',
              'wrong_span': 'I go to the office',
              'suggested_span': 'I went to the office',
            },
          ],
        },
      });
    final gateway = BackendGatewayClient(
      config: BackendGatewayConfig.parse('https://coach.example.com'),
      httpClient: client,
    );

    final summary = await gateway.getSessionSummary('s1');
    final score = summary.scores.single;
    expect(score.hasSuggestion, isTrue);
    expect(score.knowledgePointLabel, '一般过去时');
    expect(
      summary.learnerTextAt(score.turnIndex),
      'Yesterday I go to the office.',
    );
    expect(summary.learnerTextAt(0), isNull);
    gateway.close();
  });

  test('sends learner focus without any credential', () async {
    final client = RecordingHttpClient()
      ..responseBody = jsonEncode({
        'session_id': 'server-session-4',
        'role_label': 'Interviewer',
        'opening_reply': 'Tell me about your work.',
      });
    final gateway = BackendGatewayClient(
      config: BackendGatewayConfig.parse('https://coach.example.com'),
      httpClient: client,
    );

    await gateway.startSession(
      scenarioId: 'interview',
      mode: 'realtime',
      learnerFocus: const [
        LearnerFocus(
          knowledgePoint: 'tense.simple_past',
          wrongSpan: 'I go to the office',
          suggestedSpan: 'I went to the office',
        ),
      ],
    );

    expect(
      client.request?.body,
      contains('"knowledge_point":"tense.simple_past"'),
    );
    expect(client.request?.body, contains('I went to the office'));
    expect(client.request?.body, isNot(contains('api_key')));
    gateway.close();
  });

  test('omits learner focus when the profile is empty', () async {
    final client = RecordingHttpClient()
      ..responseBody = jsonEncode({
        'session_id': 'server-session-5',
        'role_label': 'Interviewer',
        'opening_reply': 'Tell me about your work.',
      });
    final gateway = BackendGatewayClient(
      config: BackendGatewayConfig.parse('https://coach.example.com'),
      httpClient: client,
    );

    await gateway.startSession(scenarioId: 'interview', mode: 'realtime');

    expect(client.request?.body, isNot(contains('learner_focus')));
    gateway.close();
  });
}
