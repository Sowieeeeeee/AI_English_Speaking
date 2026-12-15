import 'dart:async';
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';

import '../practice/book.dart';
import '../practice/lesson.dart';
import '../practice/reader.dart';
import 'common.dart';

class PracticePage extends StatefulWidget {
  const PracticePage({
    super.key,
    required this.book,
    required this.initial,
    required this.reader,
    required this.rate,
  });
  final PracticeBook book;
  final Practice initial;
  final PromptReader reader;
  final double rate;

  @override
  State<PracticePage> createState() => _PracticePageState();
}

class _PracticePageState extends State<PracticePage>
    with WidgetsBindingObserver {
  late Practice session = widget.initial;
  final notes = TextEditingController();
  final scroll = ScrollController();
  bool saving = false,
      reading = false,
      revealed = false,
      failed = false,
      example = false;
  int generation = 0;
  bool get listening => session.mode == PracticeMode.listening;
  bool inFront = true;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    autoRead();
  }

  void autoRead() {
    if (!listening || session.finished) return;
    final ticket = generation;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted && inFront && ticket == generation) read();
    });
  }

  void silence() {
    generation++;
    unawaited(widget.reader.stop());
    if (mounted && reading) setState(() => reading = false);
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    inFront = state == AppLifecycleState.resumed;
    if (!inFront) silence();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    generation++;
    unawaited(widget.reader.stop());
    notes.dispose();
    scroll.dispose();
    super.dispose();
  }

  Future<void> read() async {
    if (reading) {
      silence();
      return;
    }
    final ticket = ++generation;
    setState(() => reading = true);
    final ok = await widget.reader.read(session.current.line, widget.rate);
    if (!mounted || ticket != generation) return;
    setState(() {
      reading = false;
      failed = !ok;
      if (!ok) revealed = true;
    });
  }

  Future<void> save(Practice next) async {
    if (saving) return;
    silence();
    FocusScope.of(context).unfocus();
    setState(() => saving = true);
    try {
      await widget.book.save(session, next);
      if (!mounted) return;
      setState(() {
        session = next;
        notes.clear();
        revealed = failed = example = false;
      });
      if (scroll.hasClients) scroll.jumpTo(0);
      autoRead();
    } catch (_) {
      if (mounted) showFailure(context);
    } finally {
      if (mounted) setState(() => saving = false);
    }
  }

  Future<void> end() async {
    silence();
    if (!await confirm(context, '提前结束练习？', '结束', '只保留已完成的回答。若想稍后继续，请直接返回。')) {
      return;
    }
    if (mounted) await save(session.finish());
  }

  @override
  Widget build(BuildContext context) => PopScope(
    canPop: !saving,
    child: Scaffold(
      appBar: AppBar(
        title: Text(session.lesson.title, overflow: TextOverflow.ellipsis),
        actions: [
          if (!session.finished)
            TextButton(onPressed: saving ? null : end, child: const Text('结束')),
        ],
      ),
      body: PageBody(
        controller: scroll,
        children: session.finished ? summary() : practice(),
      ),
    ),
  );

  List<Widget> practice() {
    final question = session.current;
    final showText = !listening || revealed;
    final color = Theme.of(context).colorScheme.primary;
    final total = session.lesson.prompts.length;
    return [
      Row(
        children: [
          Expanded(
            child: Text('${session.lesson.role} · ${session.mode.label}'),
          ),
          Text('第 ${session.index + 1} / $total 题'),
        ],
      ),
      const SizedBox(height: 12),
      Row(
        children: [
          for (int i = 0; i < total; i++)
            Expanded(
              child: Container(
                height: 5,
                margin: const EdgeInsets.symmetric(horizontal: 2),
                decoration: BoxDecoration(
                  borderRadius: BorderRadius.circular(4),
                  color: i <= session.index ? color : const Color(0xffd9e2f3),
                ),
              ),
            ),
        ],
      ),
      const SizedBox(height: 26),
      Panel(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                SceneMark(session.lesson.scene),
                const SizedBox(width: 12),
                Expanded(
                  child: Text(
                    session.lesson.scene.en,
                    style: const TextStyle(fontWeight: FontWeight.w600),
                  ),
                ),
                IconButton.filledTonal(
                  tooltip: reading ? '停止朗读' : '朗读问题',
                  onPressed: saving ? null : read,
                  icon: Icon(
                    reading ? Icons.stop_rounded : Icons.volume_up_rounded,
                  ),
                ),
              ],
            ),
            const SizedBox(height: 22),
            if (showText) ...[
              Text(
                question.line,
                style: const TextStyle(
                  fontSize: 25,
                  height: 1.32,
                  letterSpacing: -.45,
                  fontWeight: FontWeight.w600,
                ),
              ),
              const SizedBox(height: 16),
              Text(
                question.tip,
                style: TextStyle(
                  color: Theme.of(context).colorScheme.onSurfaceVariant,
                ),
              ),
            ] else
              Center(
                child: Column(
                  children: [
                    Icon(Icons.graphic_eq_rounded, size: 64, color: color),
                    const SizedBox(height: 8),
                    Text(reading ? '正在朗读问题…' : '听完后试着用英语回答'),
                  ],
                ),
              ),
            if (failed)
              const Padding(
                padding: EdgeInsets.only(top: 12),
                child: Text('无法朗读，请检查系统英语语音包。可继续看题练习。'),
              ),
            if (listening)
              TextButton(
                onPressed: () => setState(() => revealed = !revealed),
                child: Text(revealed ? '隐藏题目' : '查看题目'),
              ),
            const SizedBox(height: 10),
          ],
        ),
      ),
      const SizedBox(height: 18),
      const Text(
        '你的回答',
        style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold),
      ),
      const SizedBox(height: 6),
      const Text('直接开口练习，不录音。也可以记下自己的回答。'),
      const SizedBox(height: 14),
      TextField(
        controller: notes,
        enabled: !saving,
        minLines: 2,
        maxLines: 5,
        maxLength: 1200,
        decoration: const InputDecoration(
          hintText: '写下英文回答（选填）',
          counterText: '',
        ),
      ),
      const SizedBox(height: 8),
      Align(
        alignment: Alignment.centerLeft,
        child: TextButton.icon(
          onPressed: () => setState(() => example = !example),
          icon: const Icon(Icons.lightbulb_outline),
          label: Text(example ? '收起参考表达' : '查看参考表达'),
        ),
      ),
      if (example)
        Panel(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                question.example,
                style: const TextStyle(fontSize: 17, height: 1.45),
              ),
              if (kDebugMode)
                TextButton(
                  onPressed: saving
                      ? null
                      : () => save(
                          session.advance(
                            Answer(question.example, AnswerSource.example),
                          ),
                        ),
                  child: const Text('用示例模拟回答'),
                ),
            ],
          ),
        ),
      const SizedBox(height: 22),
      FilledButton(
        onPressed: saving
            ? null
            : () {
                final text = notes.text.trim();
                save(
                  session.advance(
                    Answer(
                      text,
                      text.isEmpty ? AnswerSource.spoken : AnswerSource.note,
                    ),
                  ),
                );
              },
        child: Text(session.index == total - 1 ? '完成练习' : '我说完了，下一题'),
      ),
    ];
  }

  List<Widget> summary() => [
    const Icon(
      Icons.check_circle_outline_rounded,
      color: Color(0xff147760),
      size: 48,
    ),
    const SizedBox(height: 14),
    Center(
      child: Text(
        '本次完成 ${session.index} 题',
        style: Theme.of(context).textTheme.headlineSmall,
      ),
    ),
    const SizedBox(height: 22),
    for (final (i, answer) in session.answers.indexed) ...[
      Panel(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              '${i + 1}. ${session.lesson.prompts[i].line}',
              style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w600),
            ),
            const SizedBox(height: 12),
            Text(
              switch (answer.source) {
                AnswerSource.note => '我的记录',
                AnswerSource.example => '模拟回答 · 仅示例',
                AnswerSource.spoken => '口述完成 · 无转写',
              },
              style: TextStyle(
                color: Theme.of(context).colorScheme.primary,
                fontWeight: FontWeight.w600,
              ),
            ),
            if (answer.text.isNotEmpty)
              Padding(
                padding: const EdgeInsets.only(top: 6),
                child: Text(answer.text, style: const TextStyle(fontSize: 16)),
              ),
            if (answer.source != AnswerSource.example) ...[
              const Divider(height: 26),
              const Text('参考表达'),
              const SizedBox(height: 6),
              Text(session.lesson.prompts[i].example),
            ],
          ],
        ),
      ),
      const SizedBox(height: 14),
    ],
    FilledButton(
      onPressed: () => Navigator.pop(context),
      child: const Text('返回'),
    ),
  ];
}
