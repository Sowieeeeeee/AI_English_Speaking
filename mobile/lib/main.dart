import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';

import 'practice/book.dart';
import 'practice/reader.dart';
import 'ui/home.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(CoachApp(book: PracticeBook(), reader: DeviceReader()));
}

class CoachApp extends StatelessWidget {
  const CoachApp({super.key, required this.book, required this.reader});
  final PracticeBook book;
  final PromptReader reader;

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
      home: Home(book: book, reader: reader),
    );
  }
}
