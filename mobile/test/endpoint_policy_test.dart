import 'package:flutter_test/flutter_test.dart';
import 'package:speaking_coach/security/credential_store.dart';
import 'package:speaking_coach/security/endpoint_policy.dart';

void main() {
  test('builds only fixed provider realtime targets', () {
    expect(
      RealtimeEndpointPolicy.qwen(workspace: 'demo-space').toString(),
      'wss://demo-space.cn-beijing.maas.aliyuncs.com/api-ws/v1/realtime?model=qwen3.8-omni-flash-realtime',
    );
    expect(
      RealtimeEndpointPolicy.boson().toString(),
      'wss://api.boson.ai/v1/realtime?model=higgs-realtime-1.5',
    );
  });

  test('rejects user info, ports, alternate hosts and model parameters', () {
    final validQwen = RealtimeEndpointPolicy.qwen(workspace: 'demo-space');
    expect(
      RealtimeEndpointPolicy.accepts(CredentialProvider.qwen, validQwen),
      isTrue,
    );
    for (final endpoint in [
      validQwen.replace(userInfo: 'leaked:key'),
      validQwen.replace(port: 443),
      validQwen.replace(host: 'evil.example.com'),
      validQwen.replace(queryParameters: const {'model': 'other-model'}),
      validQwen.replace(fragment: 'redirect'),
      Uri.parse(
        'http://demo-space.cn-beijing.maas.aliyuncs.com/api-ws/v1/realtime?model=qwen3.8-omni-flash-realtime',
      ),
    ]) {
      expect(
        RealtimeEndpointPolicy.accepts(CredentialProvider.qwen, endpoint),
        isFalse,
        reason: endpoint.toString(),
      );
    }
    expect(
      RealtimeEndpointPolicy.accepts(
        CredentialProvider.boson,
        Uri.parse('wss://api.boson.ai/v1/realtime?model=other'),
      ),
      isFalse,
    );
  });

  test('rejects malformed workspace labels before building a target', () {
    for (final value in [
      '',
      '-bad',
      'bad-',
      'A-space',
      'bad_space',
      'x' * 64,
    ]) {
      expect(
        () => RealtimeEndpointPolicy.qwen(workspace: value),
        throwsA(isA<EndpointPolicyException>()),
      );
    }
  });

  test('require returns the URI only after policy validation', () {
    final endpoint = RealtimeEndpointPolicy.boson();
    expect(
      RealtimeEndpointPolicy.require(CredentialProvider.boson, endpoint),
      endpoint,
    );
    expect(
      () => RealtimeEndpointPolicy.require(
        CredentialProvider.boson,
        endpoint.replace(host: 'api.example.com'),
      ),
      throwsA(isA<EndpointPolicyException>()),
    );
  });
}
