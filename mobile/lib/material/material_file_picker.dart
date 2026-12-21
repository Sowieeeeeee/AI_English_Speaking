import 'package:flutter/services.dart';

class PickedMaterialFile {
  const PickedMaterialFile({required this.name, required this.bytes});

  final String name;
  final Uint8List bytes;
}

class MaterialFilePicker {
  static const _channel = MethodChannel('speaking_coach/files');

  Future<PickedMaterialFile?> pick() async {
    final raw = await _channel.invokeMethod<Object?>('pickMaterial');
    if (raw is! Map) return null;
    final name = raw['name'];
    final bytes = raw['bytes'];
    if (name is! String || bytes is! Uint8List || bytes.isEmpty) return null;
    return PickedMaterialFile(name: name, bytes: bytes);
  }
}
