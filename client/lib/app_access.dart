import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:material_ui/material_ui.dart';

import 'domain.dart';
import 'phone_channel.dart';
import 'style.dart';

/// Owns the entire mobile navigator. Denial removes every route, including
/// dialogs, and disposes the workspace's in-memory session and live connection.
class AppAccess extends StatefulWidget {
  const AppAccess({super.key, required this.child});
  final Widget child;

  @override
  State<AppAccess> createState() => _AppAccessState();
}

class _AppAccessState extends State<AppAccess> with WidgetsBindingObserver {
  bool _allowed = false, _checking = true;
  int _attempt = 0;
  Timer? _next;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    accessEpoch.addListener(_deny);
    listenForRevocation(true);
    unawaited(_check());
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    accessEpoch.removeListener(_deny);
    listenForRevocation(false);
    _next?.cancel();
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    // Keep the workspace mounted behind the native camera or permission sheet,
    // but hide it from input and accessibility until a fresh check succeeds.
    _next?.cancel();
    _attempt++;
    setState(() => _checking = true);
    if (state == AppLifecycleState.resumed) unawaited(_check());
  }

  void _deny() {
    _next?.cancel();
    ++_attempt;
    if (!_allowed && !_checking) return;
    setState(() {
      _allowed = false;
      _checking = false;
    });
    unawaited(stopCheck());
  }

  Future<void> _check() async {
    final attempt = ++_attempt;
    try {
      await checkAccess();
    } on Failure {
      if (mounted && attempt == _attempt) _deny();
      return;
    }
    if (!mounted || attempt != _attempt) return;
    if (_checking || !_allowed) {
      setState(() {
        _allowed = true;
        _checking = false;
      });
    }
    _next = Timer(const Duration(seconds: 3), _check);
  }

  @override
  Widget build(BuildContext context) {
    if (!_allowed) {
      return MaterialApp(
        title: 'ShiftPin',
        debugShowCheckedModeBanner: false,
        theme: appTheme(),
        home: _checking
            ? const _Checking()
            : _SignInNotice(
                notice: accessEpoch.value.notice,
                onRetry: () {
                  if (_checking) return;
                  setState(() => _checking = true);
                  unawaited(_check());
                },
              ),
      );
    }
    return Stack(
      textDirection: TextDirection.ltr,
      fit: StackFit.expand,
      children: [
        Visibility(
          visible: !_checking,
          maintainState: true,
          child: widget.child,
        ),
        if (_checking) const ColoredBox(color: soft),
      ],
    );
  }
}

class _Checking extends StatelessWidget {
  const _Checking();

  @override
  Widget build(BuildContext context) => const Scaffold(
    body: Center(
      child: CircularProgressIndicator(
        semanticsLabel: 'Checking device access',
      ),
    ),
  );
}

class _SignInNotice extends StatefulWidget {
  const _SignInNotice({required this.notice, required this.onRetry});
  final AccessNotice notice;
  final VoidCallback onRetry;

  @override
  State<_SignInNotice> createState() => _SignInNoticeState();
}

class _SignInNoticeState extends State<_SignInNotice> {
  bool _opening = false, _manual = false;

  Future<void> _open() async {
    if (_opening) return;
    setState(() => _opening = true);
    final opened = await openDeveloperSettings();
    if (!mounted) return;
    setState(() {
      _opening = false;
      _manual = !opened;
    });
  }

  @override
  Widget build(BuildContext context) {
    final android = defaultTargetPlatform == TargetPlatform.android;
    final settings = android && widget.notice == AccessNotice.developerOptions;
    final (title, message) = switch (widget.notice) {
      _ when defaultTargetPlatform == TargetPlatform.iOS => (
        'Check your iPhone',
        'Stop screen recording or sharing and try again. Use the approved ShiftPin app on a supported iPhone.',
      ),
      AccessNotice.developerOptions when android => (
        'Turn off Developer Options to sign in',
        'Open Settings and turn off the main Developer Options switch. We’ll check again automatically when you return to ShiftPin.',
      ),
      AccessNotice.unverified => (
        'We can’t verify this setting',
        'This phone doesn’t share its Developer Options status. Ask your administrator for a phone with debugging disabled by policy.',
      ),
      AccessNotice.profile => (
        'Use your main profile',
        'Open ShiftPin in the main profile on your phone. If you need help, contact your administrator.',
      ),
      AccessNotice.release => (
        'Use the approved app',
        'Close any connected debugger and open the release version of ShiftPin to sign in.',
      ),
      AccessNotice.changed => (
        'Your phone settings changed',
        'Check your settings again to start a new sign-in. Your account is unchanged.',
      ),
      _ => (
        'Check your phone settings',
        'We couldn’t finish checking this phone. Try again or contact your administrator if this continues.',
      ),
    };
    return Scaffold(
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(20),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 425),
              child: Panel(
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const Logo(),
                    gap(28),
                    TokenIcon(
                      settings
                          ? Icons.settings_outlined
                          : Icons.info_outline_rounded,
                    ),
                    gap(),
                    Semantics(liveRegion: true, child: heading(title, 25)),
                    gap(12),
                    note(message),
                    if (_manual) ...[
                      gap(12),
                      Semantics(
                        liveRegion: true,
                        child: note(
                          'Open Settings on your phone and search for “Developer options”. Turn it off, then return here.',
                          color: ink,
                        ),
                      ),
                    ],
                    gap(24),
                    if (settings) ...[
                      SizedBox(
                        width: double.infinity,
                        child: FilledButton(
                          onPressed: _opening ? null : _open,
                          child: const Text('Open settings'),
                        ),
                      ),
                      gap(10),
                    ],
                    SizedBox(
                      width: double.infinity,
                      child: settings
                          ? OutlinedButton(
                              onPressed: _opening ? null : widget.onRetry,
                              child: const Text('Check again'),
                            )
                          : FilledButton(
                              onPressed: widget.onRetry,
                              child: const Text('Check again'),
                            ),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}
