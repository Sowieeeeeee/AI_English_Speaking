import 'package:flutter/foundation.dart';
import 'package:flutter_tts/flutter_tts.dart';

abstract interface class PromptReader {
  Future<bool> read(String text, double rate);
  Future<void> stop();
}

class DeviceReader implements PromptReader {
  final FlutterTts _tts = FlutterTts();
  int _generation = 0;

  @override
  Future<bool> read(String text, double rate) async {
    final id = ++_generation;
    try {
      await _tts.stop();
      if (id != _generation) return false;
      final voices = (await _tts.getVoices as List).whereType<Map>().where((v) {
        final locale = v['locale']?.toString().replaceAll('_', '-');
        return v['name'] is String &&
            locale == 'en-US' &&
            (defaultTargetPlatform != TargetPlatform.android ||
                v['network_required'] == '0');
      });
      if (voices.isEmpty || id != _generation) return false;
      final chosen = voices.first;
      final selected = await _tts.setVoice({
        'name': chosen['name'] as String,
        'locale': chosen['locale'] as String,
      });
      if (selected != 1 || id != _generation) return false;
      await _tts.setSpeechRate(rate);
      await _tts.awaitSpeakCompletion(true);
      if (id != _generation) return false;
      return await _tts
              .speak(text, focus: true)
              .timeout(const Duration(seconds: 35)) ==
          1;
    } catch (_) {
      if (id == _generation) await stop();
      return false;
    }
  }

  @override
  Future<void> stop() async {
    _generation++;
    try {
      await _tts.stop();
    } catch (_) {
      // No voice service is installed on some devices.
    }
  }
}
