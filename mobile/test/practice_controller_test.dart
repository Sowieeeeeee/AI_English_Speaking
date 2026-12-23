import 'dart:async';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:path/path.dart' as p;
import 'package:speaking_coach/data/practice_database.dart';
import 'package:speaking_coach/practice/lesson.dart';
import 'package:speaking_coach/practice/voice.dart';
import 'package:speaking_coach/realtime/practice_controller.dart';
import 'package:speaking_coach/realtime/realtime_client.dart';
import 'package:speaking_coach/realtime/turn_coordinator.dart';
import 'package:sqflite_common_ffi/sqflite_ffi.dart';

class FakeTransport implements RealtimeTransport {
  final sent = <Uint8List>[];
  final commits = <int>[];
  final interrupts = <int>[];

  @override
  Future<void> connect({
    required String sessionId,
    required int generation,
  }) async {}

  @override
  Future<void> sendAudio(Uint8List pcm16) async => sent.add(pcm16);

  @override
  Future<void> commit({required int turnId}) async => commits.add(turnId);

  @override
  Future<void> interrupt({required int turnId}) async => interrupts.add(turnId);

  @override
  Future<void> close() async {}
}

class FakeVoiceInput extends VoiceInput {
  bool available = true;
  bool _recording = false;
  bool _playing = false;
  Uint8List? nextClip = Uint8List.fromList([1, 2, 3, 4]);
  int starts = 0;
  int stops = 0;
  int cancels = 0;
  int playbackStops = 0;
  int streamingStarts = 0;
  int streamingStops = 0;
  final frames = StreamController<Uint8List>.broadcast();

  @override
  bool get recording => _recording;

  @override
  bool get playing => _playing;

  @override
  Stream<Uint8List> get audioFrames => frames.stream;

  @override
  Future<bool> startRecording() async {
    starts++;
    _recording = available;
    notifyListeners();
    return available;
  }

  @override
  Future<Uint8List?> stopRecording() async {
    stops++;
    _recording = false;
    notifyListeners();
    return nextClip;
  }

  @override
  Future<void> cancelRecording() async {
    cancels++;
    _recording = false;
    notifyListeners();
  }

  @override
  Future<bool> startStreaming() async {
    streamingStarts++;
    _recording = available;
    notifyListeners();
    return available;
  }

  @override
  Future<void> stopStreaming() async {
    streamingStops++;
    _recording = false;
    notifyListeners();
  }

  @override
  Future<bool> play(Uint8List pcm16) async {
    _playing = true;
    notifyListeners();
    return true;
  }

  @override
  Future<void> stopPlayback() async {
    playbackStops++;
    _playing = false;
    notifyListeners();
  }
}

void main() {
  sqfliteFfiInit();
  final factory = databaseFactoryFfi;
  late Directory dir;
  late PracticeDatabase database;
  late String sessionId;

  setUp(() async {
    dir = await Directory.systemTemp.createTemp('speaking-controller-');
    database = await PracticeDatabase.open(
      factory: factory,
      path: p.join(dir.path, 'practice.db'),
    );
    final session = Practice.start(
      Lesson.forScene(Scene.interview),
      PracticeMode.guided,
    );
    sessionId = session.id;
    await database.create(session);
  });

  tearDown(() async {
    await database.close();
    await dir.delete(recursive: true);
  });

  RealtimePracticeController createController(
    FakeTransport transport,
    FakeVoiceInput input, {
    RealtimePracticeMode mode = RealtimePracticeMode.pushToTalk,
  }) {
    final client = RealtimeClient(sessionId: sessionId, transport: transport);
    final coordinator = RealtimeTurnCoordinator(
      client: client,
      database: database,
    );
    return RealtimePracticeController(
      sessionId: sessionId,
      coordinator: coordinator,
      input: input,
      mode: mode,
    );
  }

  test(
    'runs a turn through response playback and persists played time',
    () async {
      final transport = FakeTransport();
      final input = FakeVoiceInput();
      final controller = createController(transport, input);
      await controller.startTurn();
      expect(controller.state, RealtimePracticeState.recording);

      await controller.finishTurn();
      expect(controller.state, RealtimePracticeState.awaitingResponse);
      expect(transport.sent.single, [1, 2, 3, 4]);
      expect(transport.commits, [1]);

      final clientEvents = RealtimeEvent(
        sessionId: sessionId,
        generation: 1,
        turnId: 1,
        eventId: 'audio-1',
        type: RealtimeEventType.audioDelta,
        audio: Uint8List.fromList(List.filled(3_200, 5)),
      );
      controller.accept(clientEvents);
      await Future<void>.delayed(Duration.zero);
      expect(controller.state, RealtimePracticeState.playing);
      expect(controller.takeAssistantAudio(), isNull);

      controller.accept(
        RealtimeEvent(
          sessionId: sessionId,
          generation: 1,
          turnId: 1,
          eventId: 'done-1',
          type: RealtimeEventType.completed,
          text: 'Tell me more.',
        ),
      );
      await Future<void>.delayed(Duration.zero);
      expect(controller.completedTurnId, 1);
      expect(input.playing, isTrue);
      await controller.finishPlayback(640);
      expect(controller.state, RealtimePracticeState.idle);
      expect(
        (await database.loadRealtimeTurns(sessionId)).single.playedMs,
        640,
      );
      await controller.close();
    },
  );

  test('empty audio and cancellation do not submit a turn', () async {
    final transport = FakeTransport();
    final input = FakeVoiceInput()..nextClip = null;
    final controller = createController(transport, input);
    await controller.startTurn();
    await controller.finishTurn();
    expect(controller.state, RealtimePracticeState.failed);
    expect(transport.sent, isEmpty);
    expect(transport.commits, isEmpty);
    controller.resetFailure();
    input.nextClip = Uint8List.fromList([9, 8]);
    await controller.startTurn();
    await controller.cancelTurn();
    expect(controller.state, RealtimePracticeState.idle);
    expect(transport.interrupts, [2]);
    expect(input.cancels, 1);
    await controller.close();
  });

  test('stops an opening reply before starting the microphone', () async {
    final transport = FakeTransport();
    final input = FakeVoiceInput();
    await input.play(Uint8List.fromList([1, 2, 3, 4]));
    final controller = createController(transport, input);

    await controller.startTurn();

    expect(input.playbackStops, 1);
    expect(input.playing, isFalse);
    expect(controller.state, RealtimePracticeState.recording);
    await controller.close();
  });

  test(
    'continuous mode streams PCM and commits after a real silence window',
    () async {
      final transport = FakeTransport();
      final input = FakeVoiceInput();
      final controller = createController(
        transport,
        input,
        mode: RealtimePracticeMode.continuous,
      );
      await controller.startTurn();
      expect(input.streamingStarts, 1);
      expect(controller.recording, isTrue);

      final voiced = Uint8List.fromList([
        for (var i = 0; i < 4096; i++) i.isEven ? 0xff : 0x7f,
      ]);
      final quiet = Uint8List(4096);
      for (var i = 0; i < 3; i++) {
        input.frames.add(voiced);
      }
      for (var i = 0; i < 8; i++) {
        input.frames.add(quiet);
      }
      await Future<void>.delayed(Duration.zero);
      await Future<void>.delayed(Duration.zero);
      await Future<void>.delayed(const Duration(milliseconds: 20));

      expect(input.streamingStops, 0);
      expect(transport.sent.length, 11);
      expect(transport.commits, [1]);
      expect(controller.state, RealtimePracticeState.awaitingResponse);
      await controller.close();
      await input.frames.close();
    },
  );
}
