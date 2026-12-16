import 'dart:async';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:speaking_coach/practice/voice.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  const channel = MethodChannel('speaking_coach/audio');
  final messenger =
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;

  tearDown(() => messenger.setMockMethodCallHandler(channel, null));

  test('permission rejection leaves the recorder idle', () async {
    messenger.setMockMethodCallHandler(channel, (call) async {
      expect(call.method, 'startRecording');
      return false;
    });
    final input = DeviceVoiceInput();

    expect(await input.startRecording(), isFalse);
    expect(input.recording, isFalse);
  });

  test(
    'a late permission result cannot restart a cancelled recording',
    () async {
      final started = Completer<bool>();
      var cancels = 0;
      messenger.setMockMethodCallHandler(channel, (call) async {
        if (call.method == 'startRecording') return started.future;
        if (call.method == 'cancelRecording') {
          cancels++;
          return null;
        }
        return null;
      });
      final input = DeviceVoiceInput();
      final pending = input.startRecording();
      await input.cancelRecording();
      started.complete(true);

      expect(await pending, isFalse);
      expect(input.recording, isFalse);
      expect(cancels, 2);
    },
  );

  test('stopping playback invalidates a late playback response', () async {
    final played = Completer<bool>();
    var stops = 0;
    messenger.setMockMethodCallHandler(channel, (call) async {
      if (call.method == 'playRecording') return played.future;
      if (call.method == 'stopPlayback') {
        stops++;
        return null;
      }
      return null;
    });
    final input = DeviceVoiceInput();
    final pending = input.play(Uint8List.fromList([0, 0]));
    await input.stopPlayback();
    played.complete(true);

    expect(await pending, isFalse);
    expect(input.playing, isFalse);
    expect(stops, 2);
  });

  test('stopAll stops both local states', () async {
    messenger.setMockMethodCallHandler(channel, (call) async {
      return switch (call.method) {
        'startRecording' => true,
        'stopRecording' => Uint8List.fromList([1, 2]),
        'cancelRecording' => null,
        'playRecording' => true,
        'stopPlayback' => null,
        _ => null,
      };
    });
    final input = DeviceVoiceInput();

    expect(await input.startRecording(), isTrue);
    await input.cancelRecording();
    expect(input.recording, isFalse);
    expect(await input.play(Uint8List.fromList([1, 2])), isTrue);
    await input.stopAll();
    expect(input.playing, isFalse);
  });
}
