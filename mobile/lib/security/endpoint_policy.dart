import 'credential_store.dart';

class RealtimeEndpointPolicy {
  const RealtimeEndpointPolicy._();

  static Uri qwen({required String workspace}) {
    _validateWorkspace(workspace);
    return Uri(
      scheme: 'wss',
      host: '$workspace.cn-beijing.maas.aliyuncs.com',
      path: '/api-ws/v1/realtime',
      queryParameters: const {'model': 'qwen3.8-omni-flash-realtime'},
    );
  }

  static Uri boson() => Uri(
    scheme: 'wss',
    host: 'api.boson.ai',
    path: '/v1/realtime',
    queryParameters: const {'model': 'higgs-realtime-1.5'},
  );

  static bool accepts(CredentialProvider provider, Uri endpoint) {
    try {
      switch (provider) {
        case CredentialProvider.boson:
          return endpoint == boson();
        case CredentialProvider.qwen:
          final host = endpoint.host;
          if (endpoint.scheme != 'wss' ||
              endpoint.userInfo.isNotEmpty ||
              endpoint.port != 0 ||
              endpoint.fragment.isNotEmpty ||
              endpoint.path != '/api-ws/v1/realtime' ||
              endpoint.queryParameters.length != 1 ||
              endpoint.queryParameters['model'] !=
                  'qwen3.8-omni-flash-realtime' ||
              !host.endsWith('.cn-beijing.maas.aliyuncs.com')) {
            return false;
          }
          final workspace = host.substring(
            0,
            host.length - '.cn-beijing.maas.aliyuncs.com'.length,
          );
          _validateWorkspace(workspace);
          return true;
      }
    } on EndpointPolicyException {
      return false;
    }
  }

  static Uri require(CredentialProvider provider, Uri endpoint) {
    if (!accepts(provider, endpoint)) {
      throw EndpointPolicyException('供应商地址不在允许范围内');
    }
    return endpoint;
  }

  static void _validateWorkspace(String workspace) {
    if (!RegExp(
      r'^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$',
    ).hasMatch(workspace)) {
      throw const EndpointPolicyException('业务空间标识格式无效');
    }
  }
}

class EndpointPolicyException implements Exception {
  const EndpointPolicyException(this.message);
  final String message;

  @override
  String toString() => message;
}
