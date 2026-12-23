import 'dart:async';
import 'dart:convert';
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:uuid/uuid.dart';

import '../data/learner_memory.dart';
import '../practice/book.dart';
import '../practice/lesson.dart';
import '../practice/reader.dart';
import '../practice/voice.dart';
import '../realtime/backend_gateway.dart';
import '../realtime/practice_controller.dart';
import '../realtime/realtime_client.dart';
import '../realtime/turn_coordinator.dart';
import 'common.dart';

class PracticePage extends StatefulWidget {
  const PracticePage({
    super.key,
    required this.book,
    required this.initial,
    required this.reader,
    this.voice,
    required this.rate,
    this.backend,
    this.openingReply = '',
    this.openingAudioBase64 = '',
  });
  final PracticeBook book;
  final Practice initial;
  final PromptReader reader;
  final VoiceInput? voice;
  final double rate;
  final BackendGatewayClient? backend;
  final String openingReply;
  final String openingAudioBase64;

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
  bool get realtime => session.mode == PracticeMode.realtime;
  bool inFront = true;
  Uint8List? voiceClip;
  bool voiceBusy = false;
  String? voiceMessage;
  int voiceGesture = 0;
  RealtimePracticeController? realtimeController;
  String? realtimeMessage;
  bool continuousRealtime = false;
  BackendSessionSummary? review;
  bool reviewBusy = false;
  String? reviewMessage;
  final dismissedReviews = <int>{};
  List<LearnerEvidence> remembered = const [];
  final repeatWithRemember = <int>{};
  int? autoSavedContinuousTurn;
  Future<void> continuousSaveQueue = Future<void>.value();

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    widget.voice?.addListener(onVoiceChanged);
    _initRealtime();
    if (realtime && widget.openingAudioBase64.isNotEmpty) {
      unawaited(_playOpeningAudio());
    }
    if (session.finished && realtime) {
      unawaited(loadReview());
    }
    autoRead();
  }

  void _initRealtime() {
    if (!realtime || widget.backend == null || widget.voice == null) return;
    final database = widget.book.database;
    if (database == null) return;
    final client = RealtimeClient(
      sessionId: session.id,
      transport: widget.backend!.transportFor(session.id),
    );
    final coordinator = RealtimeTurnCoordinator(
      client: client,
      database: database,
    );
    realtimeController = RealtimePracticeController(
      sessionId: session.id,
      coordinator: coordinator,
      input: widget.voice!,
      mode: RealtimePracticeMode.pushToTalk,
    )..addListener(onRealtimeChanged);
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
    unawaited(stopVoice());
    if (realtime) {
      unawaited(realtimeController?.cancelTurn() ?? Future<void>.value());
    }
  }

  void onRealtimeChanged() {
    if (mounted) {
      setState(() => realtimeMessage = realtimeController?.failureMessage);
    }
    if (continuousRealtime) unawaited(autoSaveContinuousTurn());
  }

  Future<void> autoSaveContinuousTurn() async {
    final controller = realtimeController;
    final turnId = controller?.completedTurnId;
    if (controller == null || turnId == null || session.finished) return;
    if (autoSavedContinuousTurn == turnId) return;
    autoSavedContinuousTurn = turnId;
    final transcript = controller.transcript?.trim() ?? '';
    continuousSaveQueue = continuousSaveQueue.then((_) async {
      if (session.finished) return;
      final previous = session;
      final next = previous.advance(Answer(transcript, AnswerSource.spoken));
      try {
        await widget.book.save(previous, next);
      } catch (_) {
        if (autoSavedContinuousTurn == turnId) {
          autoSavedContinuousTurn = null;
        }
        if (mounted) {
          setState(() => realtimeMessage = '本轮已结束，但自动保存失败，请结束后重试。');
        }
        return;
      }
      session = next;
      if (mounted) {
        setState(() {
          notes.clear();
          voiceClip = null;
          voiceMessage = null;
          voiceBusy = false;
        });
      }
    });
    await continuousSaveQueue;
  }

  Future<void> stopVoice() async {
    voiceGesture++;
    final input = widget.voice;
    if (input == null) return;
    await input.stopAll();
    if (mounted && voiceBusy) setState(() => voiceBusy = false);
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
    widget.voice?.removeListener(onVoiceChanged);
    unawaited(widget.voice?.stopAll() ?? Future<void>.value());
    final controller = realtimeController;
    if (controller != null) {
      controller.removeListener(onRealtimeChanged);
      unawaited(controller.close());
    }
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
      if (realtime && next.finished && widget.backend != null) {
        try {
          await widget.backend!.endSession(session.id);
        } catch (_) {
          // Keep the local completed session when remote scoring is delayed.
        }
      }
      if (!mounted) return;
      setState(() {
        session = next;
        notes.clear();
        revealed = failed = example = false;
        voiceClip = null;
        voiceMessage = null;
        voiceBusy = false;
      });
      if (scroll.hasClients) scroll.jumpTo(0);
      autoRead();
      if (realtime && next.finished) unawaited(loadReview());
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
    await continuousSaveQueue;
    if (mounted) await save(session.finish());
    if (realtime) await loadReview();
  }

  Future<void> loadReview() async {
    final backend = widget.backend;
    if (!realtime || backend == null || reviewBusy) return;
    setState(() {
      reviewBusy = true;
      reviewMessage = null;
    });
    try {
      final result = await backend.getSessionSummary(session.id);
      final rows = await widget.book.database?.loadEvidence(
        sessionId: session.id,
      );
      if (!mounted) return;
      setState(() {
        review = result;
        remembered = rows ?? const [];
      });
    } on BackendGatewayException catch (error) {
      if (mounted) setState(() => reviewMessage = error.message);
    } finally {
      if (mounted) setState(() => reviewBusy = false);
    }
  }

  Future<void> retryReview() async {
    final backend = widget.backend;
    if (backend == null || reviewBusy) return;
    setState(() {
      reviewBusy = true;
      reviewMessage = null;
    });
    try {
      final result = await backend.rescoreSession(session.id);
      if (mounted) setState(() => review = result);
    } on BackendGatewayException catch (error) {
      if (mounted) setState(() => reviewMessage = error.message);
    } finally {
      if (mounted) setState(() => reviewBusy = false);
    }
  }

  Future<void> createRepeat(BackendScoreDetail score) async {
    final correction = score.correction.trim();
    final feedback = score.feedback.trim();
    if (correction.isEmpty && feedback.isEmpty) return;
    try {
      final repeat = await widget.book.startRepeat(
        source: session,
        turnIndex: score.turnIndex,
        target: feedback.isEmpty ? '更准确的表达' : feedback,
        correction: correction.isEmpty ? '请保留原意并让句子更准确。' : correction,
      );
      if (!mounted) return;
      await Navigator.of(context).push(
        MaterialPageRoute<void>(
          builder: (_) => PracticePage(
            book: widget.book,
            initial: repeat,
            reader: widget.reader,
            voice: widget.voice,
            rate: widget.rate,
          ),
        ),
      );
    } catch (_) {
      if (mounted) showFailure(context);
    }
  }

  bool isRemembered(BackendScoreDetail score) => remembered.any(
    (row) =>
        !row.retracted &&
        row.turnRef == score.turnIndex &&
        row.knowledgePoint == score.knowledgePoint &&
        row.wrongSpan == score.wrongSpan,
  );

  bool canRemember(BackendScoreDetail score) =>
      score.hasSuggestion &&
      review?.learnerTextAt(score.turnIndex)?.contains(score.wrongSpan) == true;

  Future<void> rememberPoint(
    BackendScoreDetail score, {
    required bool withRepeat,
  }) async {
    final database = widget.book.database;
    final learnerText = review?.learnerTextAt(score.turnIndex);
    if (database == null || !canRemember(score) || learnerText == null) return;
    try {
      await database.rememberEvidence(
        LearnerEvidence(
          id: const Uuid().v4(),
          sessionId: session.id,
          sourceKind: 'realtime',
          turnRef: score.turnIndex,
          knowledgePoint: score.knowledgePoint,
          knowledgePointLabel: score.knowledgePointLabel,
          learnerText: learnerText,
          wrongSpan: score.wrongSpan,
          suggestedSpan: score.suggestedSpan,
          confirmedAt: DateTime.now(),
        ),
      );
      final rows = await database.loadEvidence(sessionId: session.id);
      if (!mounted) return;
      setState(() => remembered = rows);
      if (withRepeat) await createRepeat(score);
    } catch (_) {
      if (mounted) showFailure(context);
    }
  }

  Future<void> beginVoice() async {
    final input = widget.voice;
    if (input == null || saving || voiceBusy || reading || input.playing) {
      return;
    }
    final gesture = ++voiceGesture;
    await widget.reader.stop();
    if (!mounted || gesture != voiceGesture) return;
    setState(() {
      voiceBusy = true;
      voiceMessage = null;
    });
    final ok = await input.startRecording();
    if (!mounted || gesture != voiceGesture) {
      if (ok) await input.cancelRecording();
      return;
    }
    if (!ok) {
      setState(() {
        voiceBusy = false;
        voiceMessage = '无法使用麦克风。请允许本应用使用麦克风，或继续填写文字。';
      });
    }
  }

  Future<void> finishVoice() async {
    final input = widget.voice;
    if (input == null) return;
    voiceGesture++;
    if (!input.recording) {
      await input.cancelRecording();
      if (mounted) {
        setState(() {
          voiceBusy = false;
          voiceMessage = '已取消录音。';
        });
      }
      return;
    }
    final clip = await input.stopRecording();
    if (!mounted) return;
    setState(() {
      voiceBusy = false;
      voiceClip = clip;
      voiceMessage = clip == null ? '没有录到声音，请再试一次。' : '已录好，可回听后提交。';
    });
  }

  Future<void> cancelVoice() async {
    final input = widget.voice;
    if (input == null) return;
    voiceGesture++;
    await input.cancelRecording();
    if (!mounted) return;
    setState(() {
      voiceBusy = false;
      voiceMessage = '已取消录音。';
    });
  }

  Future<void> playVoice() async {
    final input = widget.voice;
    final clip = voiceClip;
    if (input == null || clip == null || voiceBusy) return;
    if (input.playing) {
      await input.stopPlayback();
      if (mounted) setState(() {});
      return;
    }
    setState(() => voiceBusy = true);
    final ok = await input.play(clip);
    if (!mounted) return;
    setState(() {
      voiceBusy = false;
      if (!ok) voiceMessage = '回听失败，请重录。';
    });
  }

  void onVoiceChanged() {
    if (mounted) setState(() {});
  }

  Future<void> _playOpeningAudio() async {
    final input = widget.voice;
    if (input == null) return;
    try {
      final pcm = Uint8List.fromList(base64Decode(widget.openingAudioBase64));
      if (pcm.isEmpty || !await input.play(pcm)) {
        return;
      }
      if (mounted) setState(() {});
    } on FormatException {
      // The spoken opening remains available as text when audio is malformed.
    }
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
        children: session.finished
            ? summary()
            : realtime
            ? realtimePractice()
            : practice(),
      ),
    ),
  );

  List<Widget> realtimePractice() {
    final controller = realtimeController;
    final theme = Theme.of(context);
    if (controller == null) {
      return [const Text('联网对话暂不可用，请检查后端地址和录音权限。')];
    }
    final state = controller.state;
    final canCommit = controller.responseReady;
    return [
      Text('${session.lesson.role} · 联网对话'),
      const SizedBox(height: 12),
      if (session.material != null) ...[
        Panel(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                '已确认资料 · ${session.material!.filename}',
                style: const TextStyle(fontWeight: FontWeight.w700),
              ),
              if (session.material!.outline.isNotEmpty) ...[
                const SizedBox(height: 5),
                Text(session.material!.outline),
              ],
              const SizedBox(height: 5),
              Text(
                session.material!.preview.isEmpty
                    ? session.material!.excerpt
                    : session.material!.preview,
                maxLines: 4,
                overflow: TextOverflow.ellipsis,
              ),
            ],
          ),
        ),
        const SizedBox(height: 12),
      ],
      SegmentedButton<RealtimePracticeMode>(
        showSelectedIcon: false,
        segments: const [
          ButtonSegment(
            value: RealtimePracticeMode.pushToTalk,
            icon: Icon(Icons.touch_app_outlined),
            label: Text('按住说话'),
          ),
          ButtonSegment(
            value: RealtimePracticeMode.continuous,
            icon: Icon(Icons.graphic_eq_rounded),
            label: Text('连续对话'),
          ),
        ],
        selected: {
          continuousRealtime
              ? RealtimePracticeMode.continuous
              : RealtimePracticeMode.pushToTalk,
        },
        onSelectionChanged: (selection) {
          final next = selection.single;
          try {
            controller.setMode(next);
            setState(
              () =>
                  continuousRealtime = next == RealtimePracticeMode.continuous,
            );
          } on RealtimePracticeControllerException catch (error) {
            setState(() => realtimeMessage = error.toString());
          }
        },
      ),
      const SizedBox(height: 10),
      Text(
        continuousRealtime
            ? '已完成 ${session.index} 轮'
            : '第 ${session.index + 1} / ${session.lesson.prompts.length} 轮',
      ),
      const SizedBox(height: 22),
      Panel(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text('AI 回复', style: TextStyle(fontWeight: FontWeight.w700)),
            const SizedBox(height: 10),
            Text(
              controller.assistantText ??
                  (session.index == 0 && widget.openingReply.isNotEmpty
                      ? widget.openingReply
                      : '等待你的回答。'),
              style: const TextStyle(fontSize: 20, height: 1.35),
            ),
            if (controller.transcript != null) ...[
              const SizedBox(height: 14),
              const Text('本轮转写'),
              const SizedBox(height: 5),
              Text(controller.transcript!),
            ],
          ],
        ),
      ),
      const SizedBox(height: 18),
      if (continuousRealtime)
        FilledButton.icon(
          onPressed: state == RealtimePracticeState.idle
              ? () => controller.startTurn()
              : controller.recording
              ? () => controller.cancelTurn()
              : null,
          icon: Icon(
            controller.recording
                ? Icons.stop_circle_outlined
                : Icons.graphic_eq_rounded,
          ),
          label: Text(controller.recording ? '正在听，停顿后提交' : '开始连续对话'),
        )
      else
        GestureDetector(
          onLongPressStart: (_) async {
            if (state == RealtimePracticeState.idle) {
              await controller.startTurn();
            }
          },
          onLongPressEnd: (_) async {
            if (controller.recording) await controller.finishTurn();
          },
          onLongPressCancel: () => unawaited(controller.cancelTurn()),
          child: Container(
            constraints: const BoxConstraints(minHeight: 70),
            decoration: BoxDecoration(
              color: controller.recording
                  ? const Color(0xffffe5e5)
                  : const Color(0xffedf3ff),
              borderRadius: BorderRadius.circular(18),
              border: Border.all(
                color: controller.recording
                    ? const Color(0xffd84a4a)
                    : theme.colorScheme.primary,
              ),
            ),
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
            child: Row(
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                Icon(
                  controller.recording
                      ? Icons.mic_rounded
                      : Icons.mic_none_rounded,
                  color: controller.recording
                      ? const Color(0xffc12d2d)
                      : theme.colorScheme.primary,
                ),
                const SizedBox(width: 9),
                Text(controller.recording ? '松手提交本轮' : '按住说话'),
              ],
            ),
          ),
        ),
      if (realtimeMessage != null) ...[
        const SizedBox(height: 8),
        Text(realtimeMessage!),
      ],
      if (canCommit && !continuousRealtime) ...[
        const SizedBox(height: 16),
        FilledButton(
          onPressed: () async {
            if (controller.state != RealtimePracticeState.idle) {
              await controller.finishPlayback(0);
            }
            if (!mounted) return;
            final text = controller.transcript?.trim() ?? '';
            await save(session.advance(Answer(text, AnswerSource.spoken)));
          },
          child: Text('保存本轮，继续'),
        ),
      ],
    ];
  }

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
      const Text('按住说话可在本机临时录音和回听，也可以记下自己的回答。'),
      if (widget.voice != null) ...[
        const SizedBox(height: 14),
        voiceControls(),
      ],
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

  Widget voiceControls() {
    final input = widget.voice!;
    final active = input.recording;
    final playback = input.playing;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        GestureDetector(
          onLongPressStart: (_) => beginVoice(),
          onLongPressEnd: (_) => finishVoice(),
          onLongPressCancel: cancelVoice,
          child: Container(
            constraints: const BoxConstraints(minHeight: 64),
            decoration: BoxDecoration(
              color: active ? const Color(0xffffe5e5) : const Color(0xffedf3ff),
              borderRadius: BorderRadius.circular(18),
              border: Border.all(
                color: active
                    ? const Color(0xffd84a4a)
                    : Theme.of(context).colorScheme.primary,
              ),
            ),
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
            child: Row(
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                Icon(
                  active ? Icons.mic_rounded : Icons.mic_none_rounded,
                  color: active
                      ? const Color(0xffc12d2d)
                      : Theme.of(context).colorScheme.primary,
                ),
                const SizedBox(width: 9),
                Text(active ? '松手结束录音' : '按住说话，松手结束'),
              ],
            ),
          ),
        ),
        if (voiceClip != null || playback)
          Padding(
            padding: const EdgeInsets.only(top: 8),
            child: OutlinedButton.icon(
              onPressed: voiceBusy ? null : playVoice,
              icon: Icon(playback ? Icons.stop_rounded : Icons.replay_rounded),
              label: Text(playback ? '停止回听' : '回听这次录音'),
            ),
          ),
        if (voiceMessage != null)
          Padding(
            padding: const EdgeInsets.only(top: 5),
            child: Text(
              voiceMessage!,
              style: TextStyle(
                color: Theme.of(context).colorScheme.onSurfaceVariant,
              ),
            ),
          ),
      ],
    );
  }

  List<Widget> reviewSummary() {
    final current = review;
    if (reviewBusy && current == null) {
      return [
        const Panel(child: Center(child: CircularProgressIndicator())),
        const SizedBox(height: 14),
      ];
    }
    if (current == null || !current.assessed || current.scores.isEmpty) {
      return [
        Panel(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const Text(
                '复盘',
                style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold),
              ),
              const SizedBox(height: 8),
              Text(
                current?.scoringError.isNotEmpty == true
                    ? '当前未完成评估：${current!.scoringError}'
                    : '当前没有可展示的评估。缺少可靠转写或模型失败时不会填入随机分数。',
              ),
              if (widget.backend != null)
                Align(
                  alignment: Alignment.centerLeft,
                  child: TextButton(
                    onPressed: reviewBusy ? null : retryReview,
                    child: Text(reviewBusy ? '评估中…' : '重新评估'),
                  ),
                ),
            ],
          ),
        ),
        const SizedBox(height: 14),
      ];
    }
    return [
      Panel(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              '复盘${current.scoringMock ? ' · 模拟结果' : ''}',
              style: const TextStyle(fontSize: 18, fontWeight: FontWeight.bold),
            ),
            const SizedBox(height: 10),
            for (final score in current.scores)
              if (!dismissedReviews.contains(score.turnIndex)) ...[
                Text(
                  '第 ${score.turnIndex + 1} 条',
                  style: const TextStyle(fontWeight: FontWeight.w600),
                ),
                if (score.feedback.isNotEmpty) ...[
                  const SizedBox(height: 4),
                  Text(score.feedback),
                ],
                if (score.correction.isNotEmpty) ...[
                  const SizedBox(height: 6),
                  Text('建议表达：${score.correction}'),
                ],
                if (canRemember(score)) ...[
                  const SizedBox(height: 6),
                  Text(
                    '${score.knowledgePointLabel}：${score.wrongSpan} → ${score.suggestedSpan}',
                  ),
                  Row(
                    children: [
                      Checkbox(
                        value: repeatWithRemember.contains(score.turnIndex),
                        onChanged: (value) => setState(() {
                          if (value ?? false) {
                            repeatWithRemember.add(score.turnIndex);
                          } else {
                            repeatWithRemember.remove(score.turnIndex);
                          }
                        }),
                      ),
                      const Text('顺便加入重练'),
                      const SizedBox(width: 8),
                      FilledButton.tonal(
                        onPressed: isRemembered(score)
                            ? null
                            : () => rememberPoint(
                                score,
                                withRepeat: repeatWithRemember.contains(
                                  score.turnIndex,
                                ),
                              ),
                        child: Text(isRemembered(score) ? '已记住' : '记住这个点'),
                      ),
                    ],
                  ),
                ],
                Row(
                  children: [
                    TextButton(
                      onPressed: () => createRepeat(score),
                      child: const Text('加入重练'),
                    ),
                    TextButton(
                      onPressed: () =>
                          setState(() => dismissedReviews.add(score.turnIndex)),
                      child: const Text('忽略'),
                    ),
                  ],
                ),
                const Divider(),
              ],
          ],
        ),
      ),
      const SizedBox(height: 14),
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
    if (realtime && widget.backend != null) ...reviewSummary(),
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
