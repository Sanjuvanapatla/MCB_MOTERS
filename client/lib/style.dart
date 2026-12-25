import 'package:material_ui/material_ui.dart';
import 'package:flutter/services.dart';
import 'package:flutter_svg/flutter_svg.dart';

import 'domain.dart';

const accent = Color(0xff006b4f);
const ink = Color(0xff132f29);
const muted = Color(0xff546d64);
const mint = Color(0xffe4f6ec);
const soft = Color(0xfff3f7f4);
const stroke = Color(0xffdce6e0);
const danger = Color(0xffa92b35);

ThemeData appTheme() {
  final colors =
      ColorScheme.fromSeed(
        seedColor: accent,
        brightness: Brightness.light,
      ).copyWith(
        primary: accent,
        onPrimary: Colors.white,
        surface: Colors.white,
        onSurface: ink,
        outline: const Color(0xff91a99e),
        onSurfaceVariant: muted,
        outlineVariant: stroke,
        error: danger,
      );
  final base = ThemeData(
    useMaterial3: true,
    colorScheme: colors,
    fontFamily: 'DM Sans',
  );
  const border = OutlineInputBorder(
    borderRadius: BorderRadius.all(Radius.circular(14)),
    borderSide: BorderSide(color: Color(0xffc3d3cb)),
  );
  return base.copyWith(
    scaffoldBackgroundColor: const Color(0xfff4f7f4),
    dividerColor: stroke,
    textTheme: base.textTheme.apply(bodyColor: ink, displayColor: ink),
    inputDecorationTheme: const InputDecorationTheme(
      border: border,
      enabledBorder: border,
      filled: true,
      fillColor: Colors.white,
      focusedBorder: OutlineInputBorder(
        borderRadius: BorderRadius.all(Radius.circular(14)),
        borderSide: BorderSide(color: accent, width: 2),
      ),
      labelStyle: TextStyle(color: muted),
      contentPadding: EdgeInsets.symmetric(horizontal: 16, vertical: 18),
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        minimumSize: const Size(80, 52),
        textStyle: const TextStyle(
          fontFamily: 'DM Sans',
          fontSize: 16,
          fontWeight: FontWeight.w700,
        ),
        padding: const EdgeInsets.symmetric(vertical: 15, horizontal: 21),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
      ),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        minimumSize: const Size(60, 48),
        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 14),
        side: const BorderSide(color: Color(0xffbdd0c7)),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
      ),
    ),
    navigationBarTheme: const NavigationBarThemeData(
      backgroundColor: Colors.white,
      indicatorColor: mint,
      surfaceTintColor: Colors.transparent,
      height: 74,
    ),
    snackBarTheme: const SnackBarThemeData(
      behavior: SnackBarBehavior.floating,
      backgroundColor: ink,
    ),
    dialogTheme: DialogThemeData(
      surfaceTintColor: Colors.transparent,
      backgroundColor: Colors.white,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(25)),
    ),
  );
}

Widget tagged(String id, Widget child) =>
    Semantics(identifier: id, container: true, child: child);
Widget gap([double size = 16]) => SizedBox(height: size);
Widget space([double width = 10]) => SizedBox(width: width);
Widget heading(String text, [double size = 26]) => Semantics(
  header: true,
  child: Text(
    text,
    style: TextStyle(
      fontSize: size,
      fontWeight: FontWeight.w700,
      letterSpacing: -size * .028,
      height: 1.18,
    ),
  ),
);
Widget note(String text, {double size = 15, Color color = muted}) => Text(
  text,
  style: TextStyle(fontSize: size, color: color, height: 1.5),
);

class Logo extends StatelessWidget {
  const Logo({super.key, this.size = 24});
  final double size;
  @override
  Widget build(BuildContext context) => FittedBox(
    fit: BoxFit.scaleDown,
    alignment: Alignment.centerLeft,
    child: Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        SvgPicture.asset(
          'assets/mark.svg',
          width: size * 1.18,
          excludeFromSemantics: true,
        ),
        space(8),
        Text(
          'ShiftPin',
          style: TextStyle(
            fontSize: size,
            fontWeight: FontWeight.w800,
            letterSpacing: -.9,
          ),
        ),
      ],
    ),
  );
}

class Panel extends StatelessWidget {
  const Panel({
    super.key,
    required this.child,
    this.pad = 24,
    this.background = Colors.white,
  });
  final Widget child;
  final double pad;
  final Color background;
  @override
  Widget build(BuildContext context) => Container(
    width: double.infinity,
    clipBehavior: Clip.antiAlias,
    padding: EdgeInsets.all(pad),
    decoration: BoxDecoration(
      color: background,
      borderRadius: BorderRadius.circular(23),
      border: Border.all(color: stroke),
      boxShadow: const [
        BoxShadow(
          color: Color(0x060e372e),
          blurRadius: 16,
          offset: Offset(0, 7),
        ),
      ],
    ),
    child: child,
  );
}

class TokenIcon extends StatelessWidget {
  const TokenIcon(this.icon, {super.key, this.size = 52, this.warning = false});
  final IconData icon;
  final double size;
  final bool warning;
  @override
  Widget build(BuildContext context) => Container(
    height: size,
    width: size,
    alignment: Alignment.center,
    decoration: BoxDecoration(
      color: warning ? const Color(0xfffff0d8) : mint,
      borderRadius: BorderRadius.circular(size * .31),
    ),
    child: Icon(
      icon,
      size: size * .52,
      color: warning ? const Color(0xff935000) : accent,
    ),
  );
}

class BadgeText extends StatelessWidget {
  const BadgeText(
    this.text, {
    super.key,
    this.active = true,
    this.warning = false,
  });
  final String text;
  final bool active, warning;
  @override
  Widget build(BuildContext context) {
    final color = warning
        ? const Color(0xff844500)
        : active
        ? accent
        : muted;
    return Container(
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(40),
        color: warning
            ? const Color(0xfffff1d7)
            : active
            ? mint
            : soft,
      ),
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 7),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(Icons.circle, size: 8, color: color),
          space(6),
          Flexible(
            child: Text(
              text,
              style: TextStyle(
                fontWeight: FontWeight.w600,
                color: color,
                fontSize: 13,
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class Notice extends StatelessWidget {
  const Notice(this.text, {super.key, this.error = false, this.icon});
  final String text;
  final bool error;
  final IconData? icon;
  @override
  Widget build(BuildContext context) => Semantics(
    liveRegion: true,
    child: Container(
      width: double.infinity,
      padding: const EdgeInsets.all(15),
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(15),
        color: error ? const Color(0xfffff0eb) : soft,
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(
            icon ?? (error ? Icons.error_outline : Icons.info_outline),
            size: 20,
            color: error ? danger : accent,
          ),
          space(10),
          Expanded(child: note(text, size: 14, color: error ? danger : muted)),
        ],
      ),
    ),
  );
}

class Detail extends StatelessWidget {
  const Detail(this.name, this.value, {super.key});
  final String name, value;
  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.symmetric(vertical: 12),
    decoration: const BoxDecoration(
      border: Border(bottom: BorderSide(color: stroke)),
    ),
    child: Row(
      children: [
        Expanded(flex: 4, child: note(name, size: 14)),
        space(8),
        Expanded(
          flex: 6,
          child: Text(
            value,
            textAlign: TextAlign.end,
            style: const TextStyle(fontSize: 15, fontWeight: FontWeight.w600),
          ),
        ),
      ],
    ),
  );
}

class SecretField extends StatefulWidget {
  const SecretField(
    this.controller,
    this.label, {
    super.key,
    this.id = 'password',
    this.submit,
    this.fresh = false,
  });
  final TextEditingController controller;
  final String label, id;
  final bool fresh;
  final VoidCallback? submit;
  @override
  State<SecretField> createState() => _SecretFieldState();
}

class _SecretFieldState extends State<SecretField> {
  bool hidden = true;
  @override
  Widget build(BuildContext context) => tagged(
    widget.id,
    TextFormField(
      controller: widget.controller,
      obscureText: hidden,
      autocorrect: false,
      enableSuggestions: false,
      autofillHints: [
        widget.fresh ? AutofillHints.newPassword : AutofillHints.password,
      ],
      maxLength: 128,
      decoration: InputDecoration(
        labelText: widget.label,
        counterText: '',
        prefixIcon: const Icon(Icons.lock_outline, size: 21),
        suffixIcon: IconButton(
          tooltip: hidden ? 'Show password' : 'Hide password',
          icon: Icon(
            hidden ? Icons.visibility_outlined : Icons.visibility_off_outlined,
          ),
          onPressed: () => setState(() => hidden = !hidden),
        ),
      ),
      onFieldSubmitted: widget.submit == null ? null : (_) => widget.submit!(),
      validator: (s) => s == null || s.isEmpty
          ? 'Enter your password'
          : widget.fresh && s.length < 12
          ? 'Use at least 12 characters'
          : null,
    ),
  );
}

Widget primary(
  String id,
  String label,
  IconData icon,
  VoidCallback? onTap, {
  bool busy = false,
}) => tagged(
  id,
  SizedBox(
    width: double.infinity,
    child: FilledButton.icon(
      onPressed: busy ? null : onTap,
      icon: busy
          ? const SizedBox.square(
              dimension: 20,
              child: CircularProgressIndicator(strokeWidth: 2),
            )
          : Icon(icon, size: 21),
      label: Text(label, textAlign: TextAlign.center),
    ),
  ),
);

class Popup extends StatelessWidget {
  const Popup({
    super.key,
    required this.child,
    this.width = 474,
    this.close,
    this.showClose = true,
  });
  final Widget child;
  final double width;
  final bool showClose;
  final VoidCallback? close;
  @override
  Widget build(BuildContext context) => Dialog(
    insetPadding: const EdgeInsets.symmetric(horizontal: 14, vertical: 18),
    clipBehavior: Clip.antiAlias,
    child: ConstrainedBox(
      constraints: BoxConstraints(maxWidth: width),
      child: Stack(
        children: [
          SingleChildScrollView(
            primary: false,
            padding: EdgeInsets.all(
              MediaQuery.sizeOf(context).width > 520 ? 30 : 20,
            ),
            child: SizedBox(width: double.infinity, child: child),
          ),
          if (showClose)
            Positioned(
              top: 6,
              right: 6,
              child: IconButton(
                tooltip: 'Close',
                onPressed: close ?? () => Navigator.pop(context),
                icon: const Icon(Icons.close, size: 22),
              ),
            ),
        ],
      ),
    ),
  );
}

Future<bool> confirm(
  BuildContext c,
  String title,
  String message,
  String ok,
) async =>
    await showDialog<bool>(
      context: c,
      builder: (ctx) => AlertDialog(
        title: Text(title),
        content: Text(message),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(ctx, true),
            child: Text(ok),
          ),
        ],
      ),
    ) ??
    false;

void snack(BuildContext context, String text) {
  final host = ScaffoldMessenger.of(context);
  host.clearSnackBars();
  host.showSnackBar(SnackBar(content: Text(text)));
}

Future<void> showSecret(BuildContext c, Json data, StoreClock clock) async {
  final isCode = data.containsKey('code');
  final value = (data['code'] ?? data['temporary']) as String;
  await showDialog<void>(
    context: c,
    barrierDismissible: false,
    builder: (ctx) => Popup(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const TokenIcon(Icons.lock_outline),
          gap(),
          heading(isCode ? 'Enrollment code' : 'Temporary password'),
          gap(10),
          note(
            isCode
                ? 'Give this to the employee in front of you. Stay until they finish enrollment.'
                : 'Give this to ${data['login']} privately. It is displayed once.',
          ),
          gap(),
          Container(
            padding: const EdgeInsets.fromLTRB(14, 5, 4, 5),
            decoration: BoxDecoration(
              color: soft,
              borderRadius: BorderRadius.circular(12),
            ),
            child: Row(
              children: [
                Expanded(
                  child: tagged(
                    'secret-value',
                    SelectableText(
                      value,
                      style: const TextStyle(
                        fontSize: 18,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  ),
                ),
                IconButton(
                  tooltip: 'Copy',
                  onPressed: () async {
                    await Clipboard.setData(ClipboardData(text: value));
                    if (ctx.mounted) snack(ctx, 'Copied.');
                  },
                  icon: const Icon(Icons.copy_rounded),
                ),
              ],
            ),
          ),
          gap(),
          note(
            'Expires at ${clock.time(data['expires'])} in store time.',
            size: 14,
          ),
          gap(22),
          primary('secret-done', 'Done', Icons.check, () => Navigator.pop(ctx)),
        ],
      ),
    ),
  );
}
