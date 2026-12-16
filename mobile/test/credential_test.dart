import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:speaking_coach/security/credential_store.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  test('memory store keeps session and saved credentials separate', () async {
    final store = MemoryCredentialStore();
    await store.useForSession(CredentialProvider.qwen, 'session-only');
    expect(await store.hasSaved(CredentialProvider.qwen), isFalse);
    expect(store.activeKey, 'session-only');

    await store.save(CredentialProvider.qwen, 'saved-key');
    store.clearSession();
    expect(await store.hasSaved(CredentialProvider.qwen), isTrue);
    expect(await store.loadSaved(CredentialProvider.qwen), isNull);

    await store.useForSession(CredentialProvider.qwen, 'saved-key');
    await store.delete(CredentialProvider.qwen);
    expect(store.activeKey, isNull);
    expect(await store.hasSaved(CredentialProvider.qwen), isFalse);
  });

  test(
    'device store sends provider-specific operations through the channel',
    () async {
      const channel = MethodChannel('speaking_coach/credentials');
      final messenger =
          TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
      final calls = <String>[];
      messenger.setMockMethodCallHandler(channel, (call) async {
        calls.add(call.method);
        return switch (call.method) {
          'hasCredential' => true,
          'loadCredential' => 'loaded-key',
          'saveCredential' => true,
          'deleteCredential' => null,
          _ => null,
        };
      });
      addTearDown(() => messenger.setMockMethodCallHandler(channel, null));

      final store = DeviceCredentialStore();
      expect(await store.hasSaved(CredentialProvider.boson), isTrue);
      expect(await store.loadSaved(CredentialProvider.boson), 'loaded-key');
      await store.save(CredentialProvider.boson, 'new-key');
      await store.delete(CredentialProvider.boson);

      expect(calls, [
        'hasCredential',
        'loadCredential',
        'saveCredential',
        'deleteCredential',
      ]);
      expect(store.activeKey, isNull);
    },
  );

  test('empty or oversized keys never reach the platform channel', () async {
    const channel = MethodChannel('speaking_coach/credentials');
    final messenger =
        TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
    var calls = 0;
    messenger.setMockMethodCallHandler(channel, (call) async {
      calls++;
      return true;
    });
    addTearDown(() => messenger.setMockMethodCallHandler(channel, null));
    final store = DeviceCredentialStore();

    await expectLater(
      store.save(CredentialProvider.qwen, ''),
      throwsA(isA<CredentialStoreException>()),
    );
    await expectLater(
      store.save(CredentialProvider.qwen, 'x' * 4097),
      throwsA(isA<CredentialStoreException>()),
    );
    expect(calls, 0);
  });
}
