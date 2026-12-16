import 'package:flutter/services.dart';

enum CredentialProvider {
  qwen('qwen', '千问'),
  boson('boson', 'BosonAI');

  const CredentialProvider(this.id, this.label);
  final String id;
  final String label;
}

abstract class CredentialStore {
  String? get activeKey;
  CredentialProvider? get activeProvider;

  Future<void> useForSession(CredentialProvider provider, String key);
  Future<bool> hasSaved(CredentialProvider provider);
  Future<String?> loadSaved(CredentialProvider provider);
  Future<void> save(CredentialProvider provider, String key);
  Future<void> delete(CredentialProvider provider);
  void clearSession();
}

class DeviceCredentialStore implements CredentialStore {
  DeviceCredentialStore()
    : _channel = const MethodChannel('speaking_coach/credentials');

  final MethodChannel _channel;
  String? _activeKey;
  CredentialProvider? _activeProvider;

  @override
  String? get activeKey => _activeKey;

  @override
  CredentialProvider? get activeProvider => _activeProvider;

  @override
  Future<void> useForSession(CredentialProvider provider, String key) async {
    _validate(key);
    _activeProvider = provider;
    _activeKey = key;
  }

  @override
  Future<bool> hasSaved(CredentialProvider provider) async {
    try {
      return await _channel.invokeMethod<bool>('hasCredential', {
            'provider': provider.id,
          }) ??
          false;
    } on MissingPluginException {
      return false;
    } on PlatformException {
      return false;
    }
  }

  @override
  Future<String?> loadSaved(CredentialProvider provider) async {
    clearSession();
    try {
      final key = await _channel.invokeMethod<String>('loadCredential', {
        'provider': provider.id,
      });
      if (key == null || key.isEmpty) return null;
      await useForSession(provider, key);
      return key;
    } on MissingPluginException {
      return null;
    } on PlatformException catch (error) {
      throw CredentialStoreException(error.message ?? '读取安全凭证失败');
    }
  }

  @override
  Future<void> save(CredentialProvider provider, String key) async {
    _validate(key);
    try {
      final ok = await _channel.invokeMethod<bool>('saveCredential', {
        'provider': provider.id,
        'key': key,
      });
      if (ok != true) throw const CredentialStoreException('安全存储不可用');
    } on MissingPluginException {
      throw const CredentialStoreException('当前平台没有安全存储实现');
    } on PlatformException catch (error) {
      throw CredentialStoreException(error.message ?? '安全存储不可用');
    }
    await useForSession(provider, key);
  }

  @override
  Future<void> delete(CredentialProvider provider) async {
    try {
      await _channel.invokeMethod<void>('deleteCredential', {
        'provider': provider.id,
      });
    } on MissingPluginException {
      // Deleting an absent credential is still idempotent on unsupported hosts.
    } on PlatformException catch (error) {
      throw CredentialStoreException(error.message ?? '删除凭证失败');
    }
    if (_activeProvider == provider) clearSession();
  }

  @override
  void clearSession() {
    _activeKey = null;
    _activeProvider = null;
  }

  static void _validate(String key) {
    if (key.trim().isEmpty || key.length > 4096) {
      throw const CredentialStoreException('密钥不能为空或过长');
    }
  }
}

class MemoryCredentialStore implements CredentialStore {
  String? _activeKey;
  CredentialProvider? _activeProvider;
  final Set<CredentialProvider> saved = {};

  @override
  String? get activeKey => _activeKey;

  @override
  CredentialProvider? get activeProvider => _activeProvider;

  @override
  Future<void> useForSession(CredentialProvider provider, String key) async {
    DeviceCredentialStore._validate(key);
    _activeProvider = provider;
    _activeKey = key;
  }

  @override
  Future<bool> hasSaved(CredentialProvider provider) async =>
      saved.contains(provider);

  @override
  Future<String?> loadSaved(CredentialProvider provider) async {
    clearSession();
    if (!saved.contains(provider)) return null;
    return null;
  }

  @override
  Future<void> save(CredentialProvider provider, String key) async {
    await useForSession(provider, key);
    saved.add(provider);
  }

  @override
  Future<void> delete(CredentialProvider provider) async {
    saved.remove(provider);
    if (_activeProvider == provider) clearSession();
  }

  @override
  void clearSession() {
    _activeKey = null;
    _activeProvider = null;
  }
}

class CredentialStoreException implements Exception {
  const CredentialStoreException(this.message);
  final String message;

  @override
  String toString() => message;
}
