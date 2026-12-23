import 'package:uuid/uuid.dart';

enum Scene {
  interview('求职面试', 'Job interview', '面试官', '介绍项目经历，讲清你的贡献'),
  dining('餐厅点餐', 'At a restaurant', '服务员', '询问菜品，说明口味与忌口'),
  meeting('工作会议', 'Team meeting', '项目经理', '汇报进度，协商下一步安排'),
  custom('自定义场景', 'Your own topic', '对话伙伴', '自己设定角色和英文开场');

  const Scene(this.title, this.en, this.role, this.goal);
  final String title, en, role, goal;
}

enum PracticeMode {
  guided('看题练习'),
  listening('听题练习'),
  realtime('联网对话');

  const PracticeMode(this.label);
  final String label;
}

class Prompt {
  const Prompt(this.line, this.tip, this.example);
  final String line, tip, example;
}

class Lesson {
  const Lesson(this.scene, this.title, this.role, this.prompts);
  final Scene scene;
  final String title, role;
  final List<Prompt> prompts;

  static Lesson forScene(Scene scene) {
    final questions = switch (scene) {
      Scene.interview => const [
        Prompt(
          'Tell me about a project you’re proud of.',
          '用一两句介绍项目目标和你负责的部分。',
          'I built a tool that helped our team review audio faster.',
        ),
        Prompt(
          'What was the hardest part, and how did you handle it?',
          '先描述具体困难，再说你采取的行动。',
          'The files were too large, so I split them into smaller batches.',
        ),
        Prompt(
          'How did you know your solution worked?',
          '用数字或一次具体的反馈说明结果。',
          'We cut the review time from two hours to thirty minutes.',
        ),
      ],
      Scene.dining => const [
        Prompt(
          'Welcome! What would you like to start with?',
          '礼貌地点一份前菜或饮料。',
          'Could I have a bowl of tomato soup, please?',
        ),
        Prompt(
          'Do you have any allergies or dietary restrictions?',
          '说清需要避开的食材。',
          'I can’t have dairy. Could you leave out the cream?',
        ),
        Prompt(
          'Would you like anything else with that?',
          '再点一份配菜，或礼貌地结束点餐。',
          'Just a glass of water, please. That’s all for now.',
        ),
      ],
      Scene.meeting => const [
        Prompt(
          'Could you give us a quick update on your work?',
          '说说这周完成的一件事。',
          'We finished the first round of testing yesterday.',
        ),
        Prompt(
          'Is anything slowing you down?',
          '说明遇到的障碍和需要的帮助。',
          'We’re waiting for two devices from the lab.',
        ),
        Prompt(
          'What can you finish by Friday?',
          '承诺一项具体、可检查的交付。',
          'I can share the final test report by Friday afternoon.',
        ),
      ],
      Scene.custom => throw ArgumentError('Use Lesson.custom'),
    };
    return Lesson(scene, scene.title, scene.role, questions);
  }

  factory Lesson.custom(String title, String role, String opening) {
    if ([title, role, opening].any((s) => s.trim().isEmpty)) {
      throw ArgumentError('Missing custom scene details');
    }
    return Lesson(Scene.custom, title.trim(), role.trim(), [
      Prompt(
        opening.trim(),
        '根据对方的角色，先直接回答，再补一个细节。',
        'Let me give you a little background.',
      ),
      const Prompt(
        'Could you give me a specific example?',
        '说一件与刚才回答相关的具体事情。',
        'For example, last week I tried a different approach.',
      ),
      const Prompt(
        'What would you like to do next?',
        '说清你希望下一步发生什么。',
        'I’d like to agree on a time to follow up.',
      ),
    ]);
  }
}

class MaterialContext {
  const MaterialContext({
    required this.filename,
    required this.excerpt,
    this.preview = '',
    this.outline = '',
    this.pageCount = 0,
    this.extractionMethod = '',
  });

  final String filename;
  final String excerpt;
  final String preview;
  final String outline;
  final int pageCount;
  final String extractionMethod;

  Map<String, Object?> toMap() => {
    'filename': filename,
    'excerpt': excerpt,
    'preview': preview,
    'outline': outline,
    'pageCount': pageCount,
    'extractionMethod': extractionMethod,
  };

  static MaterialContext? fromMap(Object? value) {
    if (value is! Map) return null;
    final filename = value['filename'];
    final excerpt = value['excerpt'];
    if (filename is! String || excerpt is! String || excerpt.trim().isEmpty) {
      return null;
    }
    return MaterialContext(
      filename: filename,
      excerpt: excerpt,
      preview: value['preview'] as String? ?? '',
      outline: value['outline'] as String? ?? '',
      pageCount: (value['pageCount'] as num?)?.toInt() ?? 0,
      extractionMethod: value['extractionMethod'] as String? ?? '',
    );
  }
}

class RepeatOrigin {
  const RepeatOrigin({
    required this.sourceSessionId,
    required this.sourceTurnIndex,
    required this.target,
    required this.correction,
  });

  final String sourceSessionId;
  final int sourceTurnIndex;
  final String target;
  final String correction;

  Map<String, Object?> toMap() => {
    'sourceSessionId': sourceSessionId,
    'sourceTurnIndex': sourceTurnIndex,
    'target': target,
    'correction': correction,
  };

  static RepeatOrigin? fromMap(Object? value) {
    if (value is! Map) return null;
    final sourceSessionId = value['sourceSessionId'];
    final target = value['target'];
    final correction = value['correction'];
    if (sourceSessionId is! String ||
        target is! String ||
        correction is! String) {
      return null;
    }
    return RepeatOrigin(
      sourceSessionId: sourceSessionId,
      sourceTurnIndex: (value['sourceTurnIndex'] as num?)?.toInt() ?? 0,
      target: target,
      correction: correction,
    );
  }
}

enum AnswerSource { note, spoken, example }

class Answer {
  const Answer(this.text, this.source);
  final String text;
  final AnswerSource source;
}

class Practice {
  const Practice({
    required this.id,
    required this.lesson,
    required this.mode,
    required this.started,
    required this.answers,
    this.ended,
    this.material,
    this.repeatOrigin,
  });

  factory Practice.start(
    Lesson lesson,
    PracticeMode mode, {
    String? id,
    MaterialContext? material,
    RepeatOrigin? repeatOrigin,
  }) => Practice(
    id: id ?? const Uuid().v4(),
    lesson: lesson,
    mode: mode,
    started: DateTime.now(),
    answers: const [],
    material: material,
    repeatOrigin: repeatOrigin,
  );

  final String id;
  final Lesson lesson;
  final PracticeMode mode;
  final DateTime started;
  final DateTime? ended;
  final List<Answer> answers;
  final MaterialContext? material;
  final RepeatOrigin? repeatOrigin;
  bool get finished => ended != null;
  int get index => answers.length;
  Prompt get current => lesson.prompts[index];

  Practice advance(Answer answer) {
    if (finished ||
        (mode != PracticeMode.realtime && index >= lesson.prompts.length)) {
      throw StateError('Practice closed');
    }
    final next = List<Answer>.unmodifiable([...answers, answer]);
    return Practice(
      id: id,
      lesson: lesson,
      mode: mode,
      started: started,
      answers: next,
      ended:
          mode == PracticeMode.realtime || next.length != lesson.prompts.length
          ? null
          : DateTime.now(),
      material: material,
      repeatOrigin: repeatOrigin,
    );
  }

  Practice finish() => finished
      ? this
      : Practice(
          id: id,
          lesson: lesson,
          mode: mode,
          started: started,
          answers: answers,
          ended: DateTime.now(),
          material: material,
          repeatOrigin: repeatOrigin,
        );
}
