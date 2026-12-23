import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';

import '../data/learner_memory.dart';
import '../practice/book.dart';
import '../practice/lesson.dart';
import '../material/material_file_picker.dart';
import '../practice/reader.dart';
import '../practice/voice.dart';
import '../security/credential_store.dart';
import '../realtime/backend_gateway.dart';
import 'common.dart';
import 'practice_page.dart';

class Home extends StatefulWidget {
  const Home({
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
  State<Home> createState() => _HomeState();
}

class _HomeState extends State<Home> {
  int tab = 0;
  double rate = .48;
  Scene? filter;
  Scene scene = Scene.interview;
  PracticeMode mode = PracticeMode.guided;
  bool saving = false;
  final form = GlobalKey<FormState>();
  final title = TextEditingController();
  final role = TextEditingController();
  final opening = TextEditingController();
  final apiKey = TextEditingController();
  final materialSelection = TextEditingController();
  final materialPicker = MaterialFilePicker();
  CredentialProvider provider = CredentialProvider.qwen;
  bool rememberKey = false;
  bool credentialBusy = false;
  bool credentialSaved = false;
  String? credentialMessage;
  String materialFilename = '';
  BackendMaterialPreview? materialPreview;
  bool materialBusy = false;
  String? materialMessage;
  List<BackendRealtimeOption> realtimeOptions = const [];
  String realtimeChoice = '';
  bool realtimeOptionsBusy = false;
  String? realtimeOptionsMessage;
  LearnerProfile profile = const LearnerProfile([]);
  bool profileBusy = false;

  @override
  void initState() {
    super.initState();
    apiKey.addListener(_credentialInputChanged);
    unawaited(refreshCredential());
    unawaited(loadRealtimeOptions());
    unawaited(loadProfile());
  }

  void _credentialInputChanged() {
    if (mounted) setState(() {});
  }

  @override
  void dispose() {
    title.dispose();
    role.dispose();
    opening.dispose();
    apiKey.removeListener(_credentialInputChanged);
    apiKey.dispose();
    materialSelection.dispose();
    super.dispose();
  }

  String _scenarioId() => switch (scene) {
    Scene.dining => 'ordering',
    _ => scene.name,
  };

  Future<void> loadRealtimeOptions() async {
    final backend = widget.backend;
    if (backend == null || realtimeOptionsBusy) return;
    setState(() => realtimeOptionsBusy = true);
    try {
      final result = await backend.getRealtimeOptions();
      if (!mounted) return;
      setState(() {
        realtimeOptions = result.options;
        realtimeChoice = '${result.selectedProvider}::${result.selectedModel}';
        realtimeOptionsMessage = null;
      });
    } on BackendGatewayException catch (error) {
      if (mounted) setState(() => realtimeOptionsMessage = error.message);
    } finally {
      if (mounted) setState(() => realtimeOptionsBusy = false);
    }
  }

  Future<void> loadProfile() async {
    final database = widget.book.database;
    if (database == null) return;
    if (mounted) setState(() => profileBusy = true);
    try {
      final result = await database.loadLearnerProfile();
      if (mounted) setState(() => profile = result);
    } finally {
      if (mounted) setState(() => profileBusy = false);
    }
  }

  Future<void> retract(String evidenceId) async {
    final database = widget.book.database;
    if (database == null) return;
    try {
      await database.retractEvidence(evidenceId);
      await loadProfile();
    } catch (_) {
      if (mounted) showFailure(context);
    }
  }

  Future<void> toggleResolved(LearnerPointSummary point) async {
    final database = widget.book.database;
    if (database == null) return;
    try {
      await database.setPointResolved(
        point.knowledgePoint,
        resolved: !point.resolved,
      );
      await loadProfile();
    } catch (_) {
      if (mounted) showFailure(context);
    }
  }

  BackendRealtimeOption? get selectedRealtimeOption {
    for (final option in realtimeOptions) {
      if ('${option.provider}::${option.model}' == realtimeChoice) {
        return option;
      }
    }
    return null;
  }

  Future<void> chooseMaterial() async {
    if (materialBusy || widget.backend == null) return;
    setState(() {
      materialBusy = true;
      materialMessage = null;
    });
    try {
      final file = await materialPicker.pick();
      if (file == null) return;
      final bytes = file.bytes;
      if (bytes.isEmpty) {
        throw const BackendGatewayException('无法读取资料文件');
      }
      if (bytes.length > 10 * 1024 * 1024) {
        throw const BackendGatewayException('资料文件不能超过 10 MiB');
      }
      final filename = file.name.trim().isEmpty
          ? 'selected-material'
          : file.name;
      final extension = filename.toLowerCase().split('.').last;
      BackendMaterialPreview preview;
      if (extension == 'txt' || extension == 'md') {
        final text = utf8.decode(bytes, allowMalformed: true).trim();
        if (text.isEmpty) throw const BackendGatewayException('资料没有可读文字');
        preview = BackendMaterialPreview(
          filename: filename,
          excerpt: text.length > 8000 ? '${text.substring(0, 7997)}...' : text,
          preview: text.length > 220 ? '${text.substring(0, 217)}...' : text,
          extractionMethod: 'local-text',
          contextLoaded: true,
          pageCount: 1,
        );
      } else {
        preview = await widget.backend!.previewMaterial(
          scenarioId: _scenarioId(),
          filename: filename,
          bytes: bytes,
        );
      }
      if (!mounted) return;
      materialSelection.text = preview.excerpt;
      setState(() {
        materialFilename = filename;
        materialPreview = preview;
        materialMessage = '已生成预览。请删除不希望发送的段落，再开始练习。';
      });
    } on BackendGatewayException catch (error) {
      if (mounted) setState(() => materialMessage = error.message);
    } catch (_) {
      if (mounted) {
        setState(() => materialMessage = '资料读取失败，请换一个 TXT、MD 或 PDF 文件。');
      }
    } finally {
      if (mounted) setState(() => materialBusy = false);
    }
  }

  void clearMaterial() {
    materialSelection.clear();
    setState(() {
      materialFilename = '';
      materialPreview = null;
      materialMessage = null;
    });
  }

  Widget materialPanel() {
    if (widget.backend == null) return const SizedBox.shrink();
    return Panel(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Text(
            '资料驱动追问',
            style: TextStyle(fontSize: 17, fontWeight: FontWeight.bold),
          ),
          const SizedBox(height: 6),
          const Text('先预览，再确认要发送的选段。未保留的文字不会进入练习会话。'),
          const SizedBox(height: 12),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              FilledButton.tonalIcon(
                onPressed: materialBusy ? null : chooseMaterial,
                icon: materialBusy
                    ? const SizedBox(
                        width: 18,
                        height: 18,
                        child: CircularProgressIndicator(strokeWidth: 2),
                      )
                    : const Icon(Icons.attach_file),
                label: Text(materialBusy ? '正在读取…' : '选择 TXT / MD / PDF'),
              ),
              if (materialPreview != null)
                TextButton(
                  onPressed: materialBusy ? null : clearMaterial,
                  child: const Text('移除资料'),
                ),
            ],
          ),
          if (materialPreview != null) ...[
            const SizedBox(height: 10),
            Text(
              '$materialFilename · ${materialPreview!.extractionMethod} · ${materialPreview!.pageCount} 页',
              style: Theme.of(context).textTheme.bodySmall,
            ),
            if (materialPreview!.outline.isNotEmpty) ...[
              const SizedBox(height: 6),
              Text(
                materialPreview!.outline,
                style: Theme.of(context).textTheme.bodySmall,
              ),
            ],
            const SizedBox(height: 8),
            TextField(
              controller: materialSelection,
              minLines: 4,
              maxLines: 10,
              maxLength: 8000,
              decoration: const InputDecoration(
                labelText: '确认发送的选段',
                counterText: '',
              ),
            ),
          ],
          if (materialMessage != null) ...[
            const SizedBox(height: 8),
            Text(
              materialMessage!,
              style: Theme.of(context).textTheme.bodySmall,
            ),
          ],
        ],
      ),
    );
  }

  Widget realtimeModelPanel() {
    if (widget.backend == null || mode != PracticeMode.realtime) {
      return const SizedBox.shrink();
    }
    final selected = selectedRealtimeOption;
    return Panel(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Text(
            '实时模型',
            style: TextStyle(fontSize: 17, fontWeight: FontWeight.bold),
          ),
          const SizedBox(height: 6),
          const Text('选择只影响本次联网会话。供应商密钥仍由后端保存。'),
          const SizedBox(height: 10),
          if (realtimeOptionsBusy)
            const LinearProgressIndicator()
          else if (realtimeOptions.isNotEmpty)
            DropdownButtonFormField<String>(
              key: ValueKey(realtimeChoice),
              initialValue: selected == null ? null : realtimeChoice,
              isExpanded: true,
              decoration: const InputDecoration(labelText: '对话引擎'),
              items: [
                for (final option in realtimeOptions)
                  DropdownMenuItem(
                    value: '${option.provider}::${option.model}',
                    child: Text(
                      option.configured ? option.label : '${option.label}（未配置）',
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                    ),
                  ),
              ],
              onChanged: (value) =>
                  setState(() => realtimeChoice = value ?? ''),
            )
          else
            Text(
              realtimeOptionsMessage ?? '暂时无法读取模型列表，将使用后端默认选项。',
              style: Theme.of(context).textTheme.bodySmall,
            ),
        ],
      ),
    );
  }

  Future<void> refreshCredential() async {
    final store = widget.credentials;
    if (store == null) return;
    try {
      final saved = await store.hasSaved(provider);
      if (mounted) setState(() => credentialSaved = saved);
    } on CredentialStoreException catch (error) {
      if (mounted) setState(() => credentialMessage = error.message);
    }
  }

  Future<void> saveCredential() async {
    final store = widget.credentials;
    final key = apiKey.text.trim();
    if (store == null || key.isEmpty || credentialBusy) return;
    setState(() {
      credentialBusy = true;
      credentialMessage = null;
    });
    try {
      if (rememberKey) {
        await store.save(provider, key);
      } else {
        await store.useForSession(provider, key);
      }
      if (!mounted) return;
      setState(() {
        credentialSaved = rememberKey;
        credentialMessage = rememberKey ? '已加密保存到本机。' : '仅本次打开应用可用。';
        apiKey.clear();
      });
    } on CredentialStoreException catch (error) {
      if (mounted) setState(() => credentialMessage = error.message);
    } finally {
      if (mounted) setState(() => credentialBusy = false);
    }
  }

  Future<void> deleteCredential() async {
    final store = widget.credentials;
    if (store == null || credentialBusy) return;
    setState(() => credentialBusy = true);
    try {
      await store.delete(provider);
      if (mounted) {
        setState(() {
          credentialSaved = false;
          credentialMessage = '已删除本机密钥。';
        });
      }
    } on CredentialStoreException catch (error) {
      if (mounted) setState(() => credentialMessage = error.message);
    } finally {
      if (mounted) setState(() => credentialBusy = false);
    }
  }

  Widget credentialSettings() {
    final store = widget.credentials;
    if (store == null) return const SizedBox.shrink();
    return Panel(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Text(
            '模型密钥',
            style: TextStyle(fontSize: 17, fontWeight: FontWeight.bold),
          ),
          const SizedBox(height: 8),
          const Text('密钥只用于本机后续接入。默认只在本次打开应用期间保留。'),
          const SizedBox(height: 12),
          DropdownButtonFormField<CredentialProvider>(
            key: ValueKey(provider),
            initialValue: provider,
            decoration: const InputDecoration(labelText: '供应商'),
            items: [
              for (final item in CredentialProvider.values)
                DropdownMenuItem(value: item, child: Text(item.label)),
            ],
            onChanged: credentialBusy
                ? null
                : (value) async {
                    if (value == null) return;
                    setState(() {
                      provider = value;
                      credentialSaved = false;
                      credentialMessage = null;
                    });
                    await refreshCredential();
                  },
          ),
          const SizedBox(height: 10),
          TextField(
            controller: apiKey,
            obscureText: true,
            autocorrect: false,
            enableSuggestions: false,
            enabled: !credentialBusy,
            decoration: const InputDecoration(
              labelText: 'API Key',
              hintText: '在手机上输入，不要粘贴到聊天或日志',
            ),
          ),
          CheckboxListTile(
            contentPadding: EdgeInsets.zero,
            value: rememberKey,
            onChanged: credentialBusy
                ? null
                : (value) => setState(() => rememberKey = value ?? false),
            title: const Text('使用 Android Keystore 加密保存到本机'),
            subtitle: const Text('取消勾选则只在本次打开应用期间使用'),
            controlAffinity: ListTileControlAffinity.leading,
          ),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              FilledButton.tonal(
                onPressed: credentialBusy || apiKey.text.trim().isEmpty
                    ? null
                    : saveCredential,
                child: const Text('保存密钥'),
              ),
              if (credentialSaved)
                TextButton(
                  onPressed: credentialBusy ? null : deleteCredential,
                  child: const Text('删除本机密钥'),
                ),
            ],
          ),
          if (credentialMessage != null) ...[
            const SizedBox(height: 8),
            Text(
              credentialMessage!,
              style: TextStyle(
                color: Theme.of(context).colorScheme.onSurfaceVariant,
              ),
            ),
          ],
        ],
      ),
    );
  }

  Future<void> open(
    Practice session, {
    String openingReply = '',
    String openingAudioBase64 = '',
  }) async {
    if (openingReply.isEmpty &&
        session.mode == PracticeMode.realtime &&
        widget.backend != null) {
      try {
        final remote = await widget.backend!.resumeSession(session.id);
        openingReply = remote.openingReply;
        openingAudioBase64 = remote.openingAudioBase64;
      } on BackendGatewayException catch (error) {
        if (mounted) setState(() => credentialMessage = error.message);
      }
    }
    if (!mounted) return;
    await Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (_) => PracticePage(
          book: widget.book,
          reader: widget.reader,
          voice: widget.voice,
          rate: rate,
          initial: session,
          backend: widget.backend,
          openingReply: openingReply,
          openingAudioBase64: openingAudioBase64,
        ),
      ),
    );
    await loadProfile();
  }

  Future<void> start() async {
    if (saving ||
        (scene == Scene.custom && !(form.currentState?.validate() ?? false))) {
      return;
    }
    FocusScope.of(context).unfocus();
    setState(() => saving = true);
    try {
      final lesson = scene == Scene.custom
          ? Lesson.custom(title.text, role.text, opening.text)
          : Lesson.forScene(scene);
      var openingReply = '';
      var openingAudioBase64 = '';
      String? remoteId;
      MaterialContext? material;
      if (mode == PracticeMode.realtime) {
        final backend = widget.backend;
        if (backend == null || widget.voice == null) {
          throw const BackendGatewayException('请先配置后端地址并使用支持录音的平台');
        }
        final selectedMaterial = materialSelection.text.trim();
        final focus =
            (await widget.book.database?.loadLearnerProfile())?.focus() ??
            const <LearnerFocus>[];
        final remote = await backend.startSession(
          scenarioId: _scenarioId(),
          mode: 'realtime',
          customSceneDescription: scene == Scene.custom ? opening.text : '',
          customAiRole: scene == Scene.custom ? role.text : '',
          contextText: selectedMaterial,
          contextFilename: materialFilename,
          realtimeProvider: selectedRealtimeOption?.provider ?? '',
          realtimeModel: selectedRealtimeOption?.model ?? '',
          learnerFocus: focus,
        );
        remoteId = remote.id;
        openingReply = remote.openingReply;
        openingAudioBase64 = remote.openingAudioBase64;
        final remoteMaterial = remote.material;
        if (selectedMaterial.isNotEmpty) {
          material = MaterialContext(
            filename: remoteMaterial?.filename.isNotEmpty == true
                ? remoteMaterial!.filename
                : materialFilename,
            excerpt: selectedMaterial,
            preview: remoteMaterial?.preview ?? '',
            outline: remoteMaterial?.outline ?? '',
            pageCount: remoteMaterial?.pageCount ?? 1,
            extractionMethod:
                remoteMaterial?.extractionMethod ?? 'selected-text',
          );
        }
      }
      final session = await widget.book.start(
        lesson,
        mode,
        id: remoteId,
        material: material,
      );
      if (mounted) {
        await open(
          session,
          openingReply: openingReply,
          openingAudioBase64: openingAudioBase64,
        );
      }
    } catch (_) {
      if (mounted) showFailure(context);
    } finally {
      if (mounted) setState(() => saving = false);
    }
  }

  Future<void> remove([Practice? session]) async {
    final all = session == null;
    if (!await confirm(
      context,
      all ? '清空所有练习？' : '删除这次练习？',
      all ? '清空' : '删除',
      '相关题目和回答将从本机移除，无法撤销。',
    )) {
      return;
    }
    try {
      if (all) {
        await widget.book.clear();
      } else {
        await widget.book.remove(session.id);
      }
      await loadProfile();
    } catch (_) {
      if (mounted) showFailure(context);
    }
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: widget.book,
    builder: (context, _) => Scaffold(
      body: switch (tab) {
        0 => setup(),
        1 => history(),
        2 => profileTab(),
        _ => settings(),
      },
      bottomNavigationBar: NavigationBar(
        backgroundColor: Colors.white,
        indicatorColor: const Color(0xffdfebff),
        selectedIndex: tab,
        onDestinationSelected: (i) => setState(() => tab = i),
        destinations: const [
          NavigationDestination(
            icon: Icon(Icons.graphic_eq_rounded),
            label: '练习',
          ),
          NavigationDestination(icon: Icon(Icons.history_rounded), label: '记录'),
          NavigationDestination(
            icon: Icon(Icons.fact_check_outlined),
            label: '档案',
          ),
          NavigationDestination(icon: Icon(Icons.tune_rounded), label: '设置'),
        ],
      ),
    ),
  );

  Widget heading(String text) => Padding(
    padding: const EdgeInsets.only(top: 4, bottom: 16),
    child: Text(
      text,
      style: const TextStyle(fontSize: 26, fontWeight: FontWeight.bold),
    ),
  );

  Widget setup() {
    final pending = widget.book.sessions.where((p) => !p.finished).firstOrNull;
    final theme = Theme.of(context);
    return Column(
      children: [
        Expanded(
          child: PageBody(
            key: const ValueKey('scenes'),
            children: [
              Row(
                children: [
                  Icon(
                    Icons.graphic_eq_rounded,
                    color: theme.colorScheme.primary,
                    size: 30,
                  ),
                  const SizedBox(width: 8),
                  const Expanded(
                    child: Text(
                      'Speaking Coach',
                      style: TextStyle(
                        fontWeight: FontWeight.bold,
                        fontSize: 18,
                        letterSpacing: -.4,
                      ),
                    ),
                  ),
                  const Text(
                    '本机练习',
                    style: TextStyle(color: Color(0xff56627a), fontSize: 13),
                  ),
                ],
              ),
              const SizedBox(height: 22),
              heading('今天想练什么？'),
              if (pending != null) ...[
                Panel(
                  onTap: () => open(pending),
                  child: Row(
                    children: [
                      Icon(
                        Icons.play_circle_fill_rounded,
                        color: theme.colorScheme.primary,
                      ),
                      const SizedBox(width: 10),
                      Expanded(
                        child: Text(
                          '继续练习 · ${pending.lesson.title}',
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                        ),
                      ),
                      Text(
                        pending.mode == PracticeMode.realtime
                            ? '${pending.index} 轮'
                            : '${pending.index}/${pending.lesson.prompts.length}',
                      ),
                      const Icon(Icons.chevron_right_rounded),
                    ],
                  ),
                ),
                const SizedBox(height: 16),
              ],
              for (final s in Scene.values) ...[
                Semantics(
                  selected: s == scene,
                  button: true,
                  child: Panel(
                    selected: s == scene,
                    onTap: () => setState(() => scene = s),
                    child: Row(
                      children: [
                        SceneMark(s),
                        const SizedBox(width: 14),
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                s.title,
                                style: const TextStyle(
                                  fontWeight: FontWeight.bold,
                                  fontSize: 17,
                                ),
                              ),
                              const SizedBox(height: 4),
                              Text(
                                s.goal,
                                style: theme.textTheme.bodyMedium?.copyWith(
                                  color: theme.colorScheme.onSurfaceVariant,
                                ),
                              ),
                            ],
                          ),
                        ),
                        const SizedBox(width: 6),
                        Icon(
                          s == scene
                              ? Icons.check_circle
                              : Icons.circle_outlined,
                          color: s == scene
                              ? theme.colorScheme.primary
                              : const Color(0xffbcc7d9),
                          size: 21,
                        ),
                      ],
                    ),
                  ),
                ),
                const SizedBox(height: 10),
              ],
              if (scene == Scene.custom)
                Form(
                  key: form,
                  child: Column(
                    children: [
                      customField(title, '场景名称', '例如，酒店入住', 30),
                      customField(role, '对方角色', '例如，前台接待员', 30),
                      customField(
                        opening,
                        '英文开场',
                        'How can I help you today?',
                        240,
                      ),
                    ],
                  ),
                ),
              const SizedBox(height: 10),
              if (widget.backend != null) ...[
                materialPanel(),
                const SizedBox(height: 10),
              ],
              const Text(
                '练习方式',
                style: TextStyle(fontSize: 18, fontWeight: FontWeight.w700),
              ),
              const SizedBox(height: 10),
              SegmentedButton<PracticeMode>(
                showSelectedIcon: false,
                expandedInsets: EdgeInsets.zero,
                segments: [
                  ButtonSegment(
                    value: PracticeMode.guided,
                    icon: Icon(Icons.article_outlined),
                    label: Text('看题练习'),
                  ),
                  ButtonSegment(
                    value: PracticeMode.listening,
                    icon: Icon(Icons.headphones_rounded),
                    label: Text('听题练习'),
                  ),
                  if (widget.backend != null && widget.voice != null)
                    const ButtonSegment(
                      value: PracticeMode.realtime,
                      icon: Icon(Icons.wifi_tethering_rounded),
                      label: Text('联网对话'),
                    ),
                ],
                selected: {mode},
                onSelectionChanged: (v) => setState(() => mode = v.single),
              ),
              const SizedBox(height: 10),
              Text(
                mode == PracticeMode.guided
                    ? '每次 3 题，先开口回答，再看参考表达。'
                    : '先听英文问题，默认隐藏文字，可随时查看。',
                style: theme.textTheme.bodyMedium?.copyWith(
                  color: theme.colorScheme.onSurfaceVariant,
                ),
              ),
              if (mode == PracticeMode.realtime) ...[
                const SizedBox(height: 10),
                realtimeModelPanel(),
              ],
            ],
          ),
        ),
        ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 620),
          child: Padding(
            padding: const EdgeInsets.fromLTRB(20, 10, 20, 14),
            child: SizedBox(
              width: double.infinity,
              child: FilledButton.icon(
                onPressed: saving ? null : start,
                icon: const Icon(Icons.play_arrow_rounded),
                label: const Text('开始练习'),
              ),
            ),
          ),
        ),
      ],
    );
  }

  Widget customField(
    TextEditingController controller,
    String label,
    String hint,
    int max,
  ) => Padding(
    padding: const EdgeInsets.symmetric(vertical: 6),
    child: TextFormField(
      controller: controller,
      maxLength: max,
      minLines: 1,
      maxLines: max > 40 ? 3 : 1,
      decoration: InputDecoration(
        labelText: label,
        hintText: hint,
        counterText: '',
      ),
      validator: (s) => s == null || s.trim().isEmpty ? '请填写$label' : null,
    ),
  );

  Widget history() {
    final rows = widget.book.sessions.where(
      (s) => filter == null || s.lesson.scene == filter,
    );
    return PageBody(
      key: const ValueKey('history'),
      children: [
        heading('练习记录'),
        Wrap(
          spacing: 8,
          children: [
            for (final item in <Scene?>[null, ...Scene.values])
              ChoiceChip(
                label: Text(item?.title ?? '全部'),
                selected: filter == item,
                showCheckmark: false,
                onSelected: (_) => setState(() => filter = item),
              ),
          ],
        ),
        const SizedBox(height: 18),
        if (rows.isEmpty) ...[
          const SizedBox(height: 54),
          const Icon(Icons.forum_outlined, size: 52, color: Color(0xff8092ad)),
          const SizedBox(height: 18),
          const Center(
            child: Text(
              '还没有练习记录',
              style: TextStyle(fontSize: 18, fontWeight: FontWeight.w600),
            ),
          ),
          Center(
            child: TextButton(
              onPressed: () => setState(() => tab = 0),
              child: const Text('去练习'),
            ),
          ),
        ],
        for (final r in rows) ...[
          Panel(
            onTap: () => open(r),
            child: Row(
              children: [
                SceneMark(r.lesson.scene),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        r.lesson.title,
                        style: const TextStyle(
                          fontWeight: FontWeight.bold,
                          fontSize: 16,
                        ),
                      ),
                      const SizedBox(height: 4),
                      Text(
                        '${r.finished ? '已结束' : '可继续'} · ${r.index} 题 · ${r.mode.label}',
                      ),
                      Text(
                        r.started.toLocal().toString().substring(0, 16),
                        style: Theme.of(context).textTheme.bodySmall,
                      ),
                    ],
                  ),
                ),
                IconButton(
                  tooltip: '删除练习',
                  onPressed: () => remove(r),
                  icon: const Icon(Icons.delete_outline),
                ),
              ],
            ),
          ),
          const SizedBox(height: 12),
        ],
      ],
    );
  }

  Widget profileTab() => PageBody(
    key: const ValueKey('profile'),
    children: [
      heading('学习档案'),
      if (profileBusy) const LinearProgressIndicator(),
      if (profile.isEmpty)
        const Panel(child: Text('还没有记住的要点。完成一次联网练习后，在复盘里点“记住这个点”。')),
      for (final point in profile.points) ...[
        Panel(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                '${point.label} · 出现 ${point.evidenceCount} 次${point.resolved ? ' · 已掌握' : ''}',
                style: const TextStyle(fontWeight: FontWeight.bold),
              ),
              const SizedBox(height: 6),
              Text('${point.latestWrongSpan} → ${point.latestSuggestedSpan}'),
              const Divider(height: 22),
              for (final row in point.evidence)
                Row(
                  children: [
                    Expanded(
                      child: Text(
                        row.learnerText,
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                      ),
                    ),
                    TextButton(
                      onPressed: profileBusy ? null : () => retract(row.id),
                      child: const Text('撤回'),
                    ),
                  ],
                ),
              TextButton(
                onPressed: profileBusy ? null : () => toggleResolved(point),
                child: Text(point.resolved ? '重新关注' : '标记已掌握'),
              ),
            ],
          ),
        ),
        const SizedBox(height: 12),
      ],
    ],
  );

  Widget settings() => PageBody(
    key: const ValueKey('settings'),
    children: [
      heading('设置'),
      Panel(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text(
              '英文朗读语速',
              style: TextStyle(fontSize: 17, fontWeight: FontWeight.bold),
            ),
            const SizedBox(height: 12),
            SegmentedButton<double>(
              expandedInsets: EdgeInsets.zero,
              showSelectedIcon: false,
              segments: const [
                ButtonSegment(value: .36, label: Text('慢速')),
                ButtonSegment(value: .48, label: Text('标准')),
                ButtonSegment(value: .60, label: Text('快速')),
              ],
              selected: {rate},
              onSelectionChanged: (v) => setState(() => rate = v.single),
            ),
            const SizedBox(height: 10),
            const Text('本次打开应用期间生效。听题需要系统英语语音包。'),
          ],
        ),
      ),
      const SizedBox(height: 18),
      credentialSettings(),
      if (widget.credentials != null) const SizedBox(height: 18),
      const Panel(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              '本机练习',
              style: TextStyle(fontSize: 17, fontWeight: FontWeight.bold),
            ),
            SizedBox(height: 8),
            Text('使用固定题目和系统朗读。按住说话可在本机临时录音和回听，应用不上传、不评分。'),
            SizedBox(height: 8),
            Text('题目和已提交的回答保存在本机，重启后可以继续练习。未提交的草稿不会保存。'),
          ],
        ),
      ),
      const SizedBox(height: 12),
      TextButton.icon(
        onPressed: widget.book.sessions.isEmpty ? null : () => remove(),
        icon: const Icon(Icons.delete_outline),
        label: const Text('清空练习记录'),
      ),
    ],
  );
}
