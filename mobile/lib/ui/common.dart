import 'package:flutter/material.dart';
import '../practice/lesson.dart';

extension SceneStyle on Scene {
  IconData get icon => switch (this) {
    Scene.interview => Icons.work_outline_rounded,
    Scene.dining => Icons.restaurant_rounded,
    Scene.meeting => Icons.groups_outlined,
    Scene.custom => Icons.edit_note_rounded,
  };
  Color get color => switch (this) {
    Scene.interview => const Color(0xff2455d9),
    Scene.dining => const Color(0xffbb5317),
    Scene.meeting => const Color(0xff097865),
    Scene.custom => const Color(0xff7b47bd),
  };
}

class SceneMark extends StatelessWidget {
  const SceneMark(this.scene, {super.key});
  final Scene scene;
  @override
  Widget build(BuildContext context) => Container(
    height: 48,
    width: 48,
    decoration: BoxDecoration(
      color: scene.color.withValues(alpha: .09),
      borderRadius: BorderRadius.circular(15),
    ),
    child: Icon(scene.icon, color: scene.color, size: 25),
  );
}

class Panel extends StatelessWidget {
  const Panel({
    super.key,
    required this.child,
    this.selected = false,
    this.onTap,
  });
  final Widget child;
  final bool selected;
  final VoidCallback? onTap;
  @override
  Widget build(BuildContext context) => Material(
    color: selected ? const Color(0xfff0f5ff) : Colors.white,
    shape: RoundedRectangleBorder(
      borderRadius: BorderRadius.circular(18),
      side: BorderSide(
        color: selected
            ? Theme.of(context).colorScheme.primary
            : const Color(0xffe3e9f3),
        width: selected ? 1.6 : 1,
      ),
    ),
    clipBehavior: Clip.antiAlias,
    child: InkWell(
      onTap: onTap,
      child: Padding(padding: const EdgeInsets.all(16), child: child),
    ),
  );
}

class PageBody extends StatelessWidget {
  const PageBody({super.key, required this.children, this.controller});
  final List<Widget> children;
  final ScrollController? controller;
  @override
  Widget build(BuildContext context) => SafeArea(
    child: Center(
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 620),
        child: SingleChildScrollView(
          controller: controller,
          keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
          padding: const EdgeInsets.fromLTRB(20, 14, 20, 28),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: children,
          ),
        ),
      ),
    ),
  );
}

Future<bool> confirm(
  BuildContext context,
  String question,
  String action,
  String note,
) async {
  return await showDialog<bool>(
        context: context,
        builder: (context) => AlertDialog(
          title: Text(question),
          content: Text(note),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(context, false),
              child: const Text('取消'),
            ),
            TextButton(
              onPressed: () => Navigator.pop(context, true),
              child: Text(action),
            ),
          ],
        ),
      ) ??
      false;
}

void showFailure(BuildContext context) {
  ScaffoldMessenger.of(
    context,
  ).showSnackBar(const SnackBar(content: Text('本机记录未能更新，请重试。')));
}
