import 'package:flutter/material.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_localizations/flutter_localizations.dart';

import 'data/practice_database.dart';
import 'practice/book.dart';
import 'practice/reader.dart';
import 'practice/voice.dart';
import 'security/credential_store.dart';
import 'realtime/backend_gateway.dart';
import 'ui/home.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(const Startup());
}

BackendGatewayClient? _createBackendGateway() {
  const raw = String.fromEnvironment('COACH_BACKEND_URL');
  if (raw.trim().isEmpty) return null;
  try {
    return BackendGatewayClient(config: BackendGatewayConfig.parse(raw));
  } on BackendGatewayException {
    return null;
  }
}

class Startup extends StatefulWidget {
  const Startup({super.key});
  @override
  State<Startup> createState() => _StartupState();
}

class _StartupState extends State<Startup> {
  late Future<PracticeBook> _book = _open();
  late final reader = DeviceReader();
  late final VoiceInput? voice =
      defaultTargetPlatform == TargetPlatform.android ||
          defaultTargetPlatform == TargetPlatform.iOS
      ? DeviceVoiceInput()
      : null;
  late final CredentialStore? credentials =
      defaultTargetPlatform == TargetPlatform.android ||
          defaultTargetPlatform == TargetPlatform.iOS
      ? DeviceCredentialStore()
      : null;
  late final BackendGatewayClient? backend = _createBackendGateway();

  Future<PracticeBook> _open() async {
    final db = await PracticeDatabase.open();
    try {
      return await PracticeBook.restore(db);
    } catch (_) {
      await db.close();
      rethrow;
    }
  }

  @override
  Widget build(BuildContext context) => FutureBuilder(
    future: _book,
    builder: (context, snapshot) {
      if (snapshot.hasData) {
        return CoachApp(
          book: snapshot.requireData,
          reader: reader,
          voice: voice,
          credentials: credentials,
          backend: backend,
        );
      }
      return MaterialApp(
        debugShowCheckedModeBanner: false,
        home: Scaffold(
          body: Center(
            child: snapshot.hasError
                ? Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      const Text('本机练习记录暂时无法读取。'),
                      TextButton(
                        onPressed: () => setState(() => _book = _open()),
                        child: const Text('重试'),
                      ),
                    ],
                  )
                : const CircularProgressIndicator(),
          ),
        ),
      );
    },
  );
}

class CoachApp extends StatelessWidget {
  const CoachApp({
    super.key,
    required this.book,
    required this.reader,
    this.voice,
    this.credentials,
    this.backend,
  });
  final PracticeBook book;
  final PromptReader reader;
  final VoiceInput? voice;
  final CredentialStore? credentials;
  final BackendGatewayClient? backend;

  @override
  Widget build(BuildContext context) {
    const blue = Color(0xff2358dc);
    const ink = Color(0xff172542);
    const canvas = Color(0xfff5f7fb);
    final theme = ThemeData(
      colorScheme: ColorScheme.fromSeed(
        seedColor: blue,
        primary: blue,
        surface: Colors.white,
        onSurface: ink,
        onSurfaceVariant: const Color(0xff56627a),
      ),
      scaffoldBackgroundColor: canvas,
      appBarTheme: const AppBarTheme(
        backgroundColor: canvas,
        surfaceTintColor: canvas,
        foregroundColor: ink,
        centerTitle: false,
      ),
      filledButtonTheme: FilledButtonThemeData(
        style: FilledButton.styleFrom(
          minimumSize: const Size(44, 54),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(16),
          ),
          textStyle: const TextStyle(fontWeight: FontWeight.w600, fontSize: 16),
        ),
      ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: Colors.white,
        border: OutlineInputBorder(borderRadius: BorderRadius.circular(14)),
      ),
    );
    return MaterialApp(
      debugShowCheckedModeBanner: false,
      title: '英语口语陪练',
      locale: const Locale('zh', 'CN'),
      supportedLocales: const [Locale('zh', 'CN'), Locale('en', 'US')],
      localizationsDelegates: GlobalMaterialLocalizations.delegates,
      theme: theme,
      home: Home(
        book: book,
        reader: reader,
        voice: voice,
        credentials: credentials,
        backend: backend,
      ),
    );
  }
}
