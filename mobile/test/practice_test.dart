import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:speaking_coach/main.dart';
import 'package:speaking_coach/practice/book.dart';
import 'package:speaking_coach/practice/lesson.dart';
import 'package:speaking_coach/practice/reader.dart';

class Reader implements PromptReader {
  bool available = true;
  final played = <String>[];
  int stops = 0;

  @override
  Future<bool> read(String text, double rate) async {
    played.add(text);
    return available;
  }

  @override
  Future<void> stop() async {
    stops++;
  }
}

Future<void> tap(WidgetTester t, String label) async {
  final target = find.text(label).last;
  await t.ensureVisible(target);
  await t.pumpAndSettle();
  await t.tap(target);
  await t.pumpAndSettle();
}

Future<void> launch(WidgetTester t, PracticeBook book, Reader reader) async {
  await t.binding.setSurfaceSize(const Size(390, 844));
  addTearDown(() => t.binding.setSurfaceSize(null));
  await t.pumpWidget(CoachApp(book: book, reader: reader));
  await t.pumpAndSettle();
}

void main() {
  for (final scene in Scene.values) {
    for (final mode in [PracticeMode.guided, PracticeMode.listening]) {
      testWidgets(
        '${scene.name} ${mode.name} reaches review without invented learner text',
        (t) async {
          final book = PracticeBook.inMemory();
          final reader = Reader();
          await launch(t, book, reader);
          await tap(t, scene.title);
          if (scene == Scene.custom) {
            await tap(t, '开始练习');
            expect(book.sessions, isEmpty);
            for (final (i, text) in [
              '入住',
              '前台',
              'Do you have a reservation?',
            ].indexed) {
              await t.enterText(find.byType(TextFormField).at(i), text);
            }
            t.testTextInput.hide();
            await t.pumpAndSettle();
          }
          await tap(t, mode.label);
          await tap(t, '开始练习');
          final lesson = book.sessions.single.lesson;
          expect(lesson.scene, scene);
          if (mode == PracticeMode.listening) {
            expect(find.text(lesson.prompts.first.line), findsNothing);
            expect(find.text('听完后试着用英语回答'), findsOneWidget);
            expect(reader.played.single, lesson.prompts.first.line);
            await tap(t, '查看题目');
          }
          expect(find.text(lesson.prompts.first.line), findsOneWidget);
          await t.enterText(find.byType(TextField), 'My actual note.');
          t.testTextInput.hide();
          await t.pumpAndSettle();
          await tap(t, '我说完了，下一题');
          await tap(t, '我说完了，下一题');
          await tap(t, '完成练习');
          expect(find.text('本次完成 3 题'), findsOneWidget);
          expect(find.text('My actual note.'), findsOneWidget);
          expect(book.sessions.single.answers.last.text, isEmpty);
          expect(book.sessions.single.finished, isTrue);
          expect(reader.played.length, mode == PracticeMode.listening ? 3 : 0);
        },
      );
    }
  }

  testWidgets(
    'listening mode stays text-hidden after reopening a paused session',
    (t) async {
      final book = PracticeBook.inMemory();
      final reader = Reader();
      await launch(t, book, reader);
      await tap(t, '听题练习');
      await tap(t, '开始练习');

      final line = book.sessions.single.current.line;
      expect(find.text(line), findsNothing);
      await t.binding.handlePopRoute();
      await t.pumpAndSettle();
      await tap(t, '继续练习 · 求职面试');

      expect(find.text(line), findsNothing);
      expect(find.text('听完后试着用英语回答'), findsOneWidget);
      await tap(t, '查看题目');
      expect(find.text(line), findsOneWidget);
    },
  );

  testWidgets(
    'small phone resumes a paused exercise and deletes only on confirmation',
    (t) async {
      final book = PracticeBook.inMemory();
      await launch(t, book, Reader());
      await t.binding.setSurfaceSize(const Size(320, 568));
      await t.pumpAndSettle();
      await tap(t, '开始练习');
      await tap(t, '查看参考表达');
      await tap(t, '用示例模拟回答');
      expect(book.sessions.single.answers.single.source, AnswerSource.example);
      await t.binding.handlePopRoute();
      await t.pumpAndSettle();
      await tap(t, '继续练习 · 求职面试');
      expect(find.text('第 2 / 3 题'), findsOneWidget);
      await tap(t, '结束');
      await tap(t, '结束');
      expect(find.text('模拟回答 · 仅示例'), findsOneWidget);
      await tap(t, '返回');
      await tap(t, '记录');
      await t.tap(find.byTooltip('删除练习'));
      await t.pumpAndSettle();
      await tap(t, '取消');
      expect(book.sessions, hasLength(1));
      await t.tap(find.byTooltip('删除练习'));
      await t.pumpAndSettle();
      await tap(t, '删除');
      expect(book.sessions, isEmpty);
    },
  );

  testWidgets(
    'missing local voice reveals the prompt and background stops speech',
    (t) async {
      final reader = Reader()..available = false;
      final book = PracticeBook.inMemory();
      await launch(t, book, reader);
      await tap(t, '听题练习');
      await tap(t, '开始练习');
      expect(find.textContaining('无法朗读'), findsOneWidget);
      expect(find.text(book.sessions.single.current.line), findsOneWidget);
      t.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
      await t.pump();
      expect(reader.stops, greaterThan(0));
      t.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
      await t.pumpAndSettle();
      expect(reader.played, hasLength(1));
    },
  );
}
