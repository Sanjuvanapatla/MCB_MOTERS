import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:material_ui/material_ui.dart';
import 'package:flutter/semantics.dart';
import 'package:flutter_svg/flutter_svg.dart';
import 'package:intl/date_symbol_data_local.dart';
import 'package:timezone/data/latest.dart' as zones;

import 'api.dart';
import 'app_access.dart';
import 'device.dart' as device;
import 'domain.dart';
import 'employee.dart';
import 'manager.dart';
import 'style.dart';

SemanticsHandle? accessibility;
Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  if (kIsWeb) accessibility = SemanticsBinding.instance.ensureSemantics();
  await initializeStoreFormats();
  runApp(kIsWeb ? const ShiftPin() : const AppAccess(child: ShiftPin()));
}

Future<void> initializeStoreFormats() async {
  await initializeDateFormatting('en');
  zones.initializeTimeZones();
}

class ShiftPin extends StatelessWidget {
  const ShiftPin({super.key});
  @override
  Widget build(BuildContext context) => MaterialApp(
    title: 'ShiftPin',
    debugShowCheckedModeBanner: false,
    theme: appTheme(),
    home: const Workspace(),
  );
}

class Workspace extends StatefulWidget {
  const Workspace({super.key});
  @override
  State<Workspace> createState() => _WorkspaceState();
}

class _WorkspaceState extends State<Workspace> with WidgetsBindingObserver {
  final api = Api();
  Json? data;
  String? failure;
  StreamSubscription<String>? sub;
  Timer? retry, clockTick;
  int page = 0, serial = 0;
  bool live = false, blocked = false, foreground = true;
  TestPosition position = TestPosition.inside;
  final scroll = ScrollController();
  late StoreClock clock;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    refresh(initial: true);
    clockTick = Timer.periodic(const Duration(seconds: 15), (_) {
      if (!foreground || data == null || data?['user'] == null) return;
      if (!live || clock.day(data!['time']) != clock.today) {
        refresh();
      } else if (mounted) {
        setState(() {});
      }
    });
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) {
      foreground = true;
      refresh();
    } else if (state == AppLifecycleState.paused ||
        state == AppLifecycleState.hidden) {
      foreground = false;
      disconnect();
    }
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    clockTick?.cancel();
    disconnect();
    api.close();
    scroll.dispose();
    super.dispose();
  }

  void disconnect() {
    retry?.cancel();
    sub?.cancel();
    sub = null;
    live = false;
  }

  void connect() {
    if (!foreground ||
        sub != null ||
        data?['user'] == null ||
        data?['change_password'] == true) {
      return;
    }
    sub = api.events().listen(
      (event) {
        if (!mounted) return;
        if (event == 'ready') {
          setState(() => live = true);
          refresh();
        }
        if (event == 'refresh') refresh();
        if (event == 'expired') {
          disconnect();
          refresh();
        }
        if (event == 'error') setState(() => live = false);
      },
      onDone: () {
        if (!mounted) return;
        sub = null;
        setState(() => live = false);
        retry?.cancel();
        retry = Timer(const Duration(seconds: 4), connect);
      },
    );
  }

  Future<void> refresh({bool initial = false, bool reset = false}) async {
    final call = ++serial;
    try {
      var next = await api.call('state');
      if (!mounted || serial != call) return;
      if (trialBuild &&
          initial &&
          next['laptop'] == true &&
          next['mode'] == 'demo' &&
          next['user'] == null) {
        await api.call('demo', {'role': 'employee'});
        next = await api.call('state');
      }
      if (!mounted || serial != call) return;
      final was = data?['user']?['id'];
      final changed = was != next['user']?['id'];
      if (reset || changed) {
        disconnect();
        if (was != null && ModalRoute.of(context)?.isCurrent != true) {
          Navigator.of(context).popUntil((r) => r.isFirst);
        }
        page = 0;
        if (scroll.hasClients) scroll.jumpTo(0);
      }
      clock = StoreClock(next['timezone'], next['time']);
      setState(() {
        data = next;
        failure = null;
      });
      connect();
    } catch (e) {
      if (mounted && serial == call) {
        setState(() {
          failure = reason(e);
          live = false;
        });
      }
    }
  }

  Future<void> account(String path, Json body) async {
    if (blocked) return;
    setState(() => blocked = true);
    try {
      ++serial;
      await api.call(path, body);
      if (!mounted) return;
      disconnect();
      await refresh(reset: true);
    } finally {
      if (mounted) setState(() => blocked = false);
    }
  }

  Future<void> switchRole(String role) async {
    try {
      await account('demo', {'role': role});
    } catch (e) {
      if (mounted) snack(context, reason(e));
    }
  }

  Future<void> signOut() async {
    try {
      await account('logout', {});
    } catch (e) {
      if (mounted) snack(context, reason(e));
    }
  }

  void navigate(int index) {
    setState(() => page = index);
    if (scroll.hasClients) scroll.jumpTo(0);
  }

  Future<void> end() async {
    if (!await confirm(
      context,
      'End this laptop test?',
      'The temporary face template and all practice shifts will be deleted. This ends the test for every local tab.',
      'End test',
    )) {
      return;
    }
    try {
      await api.call('laptop/end', {});
      disconnect();
      device.endTest();
    } catch (e) {
      if (mounted) snack(context, reason(e));
    }
  }

  Future<void> profile() async {
    await showDialog<void>(
      context: context,
      builder: (ctx) => Popup(
        child: Profile(
          data: data!,
          clock: clock,
          logout: () {
            Navigator.pop(ctx);
            signOut();
          },
          change: () {
            Navigator.pop(ctx);
            password();
          },
        ),
      ),
    );
  }

  Future<void> password() async => showDialog<void>(
    context: context,
    builder: (ctx) => Popup(
      child: PasswordForm(
        submit: (b) async {
          await api.call('password', b);
          if (ctx.mounted) Navigator.pop(ctx);
          await refresh();
          if (mounted) snack(context, 'Your password was updated.');
        },
      ),
    ),
  );
  @override
  Widget build(BuildContext context) {
    final state = data;
    if (state == null) {
      return Scaffold(
        body: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(24),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                const Logo(size: 32),
                gap(28),
                if (failure == null)
                  const CircularProgressIndicator()
                else ...[
                  Text(failure!, textAlign: TextAlign.center),
                  gap(),
                  FilledButton(
                    onPressed: () => refresh(initial: true),
                    child: const Text('Retry'),
                  ),
                ],
              ],
            ),
          ),
        ),
      );
    }
    final user = state['user'];
    final laptop =
        trialBuild && state['laptop'] == true && state['mode'] == 'demo';
    final isManager = user?['role'] == 'manager';
    final wide =
        MediaQuery.sizeOf(context).width > 855 &&
        MediaQuery.textScalerOf(context).scale(14) < 19;
    final links = isManager
        ? const [
            ('Overview', Icons.grid_view_rounded),
            ('Team', Icons.people_outline),
            ('Stores', Icons.storefront_outlined),
            ('Reports', Icons.receipt_long_outlined),
          ]
        : const [
            ('Today', Icons.home_outlined),
            ('History', Icons.history_rounded),
            ('Profile', Icons.person_outline),
          ];
    if (user == null) {
      return Scaffold(
        body: SafeArea(
          child: Login(
            demo: trialBuild && state['mode'] == 'demo',
            onLogin: account,
          ),
        ),
      );
    }
    if (state['change_password'] == true) {
      return Scaffold(
        body: SafeArea(
          child: Center(
            child: SingleChildScrollView(
              padding: const EdgeInsets.all(18),
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 448),
                child: Panel(
                  child: PasswordForm(
                    submit: (b) => account('password', b),
                    logout: signOut,
                  ),
                ),
              ),
            ),
          ),
        ),
      );
    }
    final navigation = Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        for (int i = 0; i < links.length; i++)
          tagged(
            'nav-$i',
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 2),
              child: TextButton.icon(
                style: TextButton.styleFrom(
                  foregroundColor: page == i ? accent : muted,
                  backgroundColor: page == i ? mint : null,
                  minimumSize: const Size(0, 46),
                  shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(12),
                  ),
                ),
                onPressed: () => navigate(i),
                icon: Icon(links[i].$2, size: 19),
                label: Text(links[i].$1),
              ),
            ),
          ),
      ],
    );
    final top = Container(
      decoration: const BoxDecoration(
        color: Colors.white,
        border: Border(bottom: BorderSide(color: stroke)),
      ),
      child: Frame(
        child: Padding(
          padding: EdgeInsets.symmetric(vertical: wide ? 14 : 8),
          child: Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              Flexible(
                child: FittedBox(
                  fit: BoxFit.scaleDown,
                  alignment: Alignment.centerLeft,
                  child: Logo(size: wide ? 24 : 21),
                ),
              ),
              if (wide) navigation,
              Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  if (trialBuild && state['mode'] == 'demo')
                    tagged(
                      'switch-role',
                      TextButton.icon(
                        onPressed: blocked
                            ? null
                            : () => switchRole(
                                isManager ? 'employee' : 'manager',
                              ),
                        icon: const Icon(Icons.swap_horiz, size: 19),
                        label: Text(
                          wide
                              ? '${isManager ? 'Employee' : 'Manager'} demo'
                              : isManager
                              ? 'Employee'
                              : 'Manager',
                        ),
                      ),
                    ),
                  tagged(
                    'account',
                    IconButton(
                      onPressed: profile,
                      tooltip: 'Account for ${user['name']}',
                      icon: CircleAvatar(
                        radius: 19,
                        backgroundColor: mint,
                        child: Text(
                          initials(user['name']),
                          style: const TextStyle(
                            fontWeight: FontWeight.w700,
                            fontSize: 14,
                            color: accent,
                          ),
                        ),
                      ),
                    ),
                  ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
    final content = isManager
        ? ManagerPage(
            state: state,
            clock: clock,
            api: api,
            page: page,
            live: live,
            reload: refresh,
            navigate: navigate,
          )
        : EmployeePage(
            state: state,
            page: page,
            api: api,
            clock: clock,
            position: laptop ? position : null,
            logout: signOut,
            change: password,
            reload: refresh,
            navigate: navigate,
          );
    return Scaffold(
      bottomNavigationBar: wide
          ? null
          : NavigationBar(
              selectedIndex: page,
              onDestinationSelected: navigate,
              destinations: [
                for (int i = 0; i < links.length; i++)
                  NavigationDestination(
                    icon: Icon(links[i].$2),
                    label: links[i].$1,
                  ),
              ],
            ),
      body: SafeArea(
        bottom: wide,
        child: RefreshIndicator(
          onRefresh: refresh,
          child: SingleChildScrollView(
            controller: scroll,
            physics: const AlwaysScrollableScrollPhysics(),
            child: Column(
              children: [
                if (laptop)
                  TestBar(
                    selected: position,
                    change: (p) => setState(() => position = p),
                    end: end,
                  ),
                top,
                Frame(
                  child: Padding(
                    padding: EdgeInsets.only(top: wide ? 32 : 22, bottom: 44),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        if (failure != null) ...[
                          Notice(failure!, error: true),
                          TextButton(
                            onPressed: () => refresh(),
                            child: const Text('Reconnect'),
                          ),
                        ],
                        content,
                      ],
                    ),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class Frame extends StatelessWidget {
  const Frame({required this.child, super.key});
  final Widget child;
  @override
  Widget build(BuildContext context) => Center(
    child: ConstrainedBox(
      constraints: const BoxConstraints(maxWidth: 1184),
      child: Padding(
        padding: EdgeInsets.symmetric(
          horizontal: MediaQuery.sizeOf(context).width > 820 ? 40 : 16,
        ),
        child: child,
      ),
    ),
  );
}

class TestBar extends StatelessWidget {
  const TestBar({
    required this.selected,
    required this.change,
    required this.end,
    super.key,
  });
  final TestPosition selected;
  final ValueChanged<TestPosition> change;
  final VoidCallback end;
  @override
  Widget build(BuildContext context) {
    final wide =
        MediaQuery.sizeOf(context).width >= 1040 &&
        MediaQuery.textScalerOf(context).scale(14) < 16;
    final title = Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(Icons.my_location_rounded, size: 18, color: Color(0xff9beac1)),
            SizedBox(width: 7),
            Text(
              'Laptop test',
              style: TextStyle(
                color: Colors.white,
                fontSize: 16,
                fontWeight: FontWeight.w700,
              ),
            ),
          ],
        ),
        gap(3),
        Semantics(
          liveRegion: true,
          child: note(
            selected.notice,
            size: 13,
            color: const Color(0xffcfece3),
          ),
        ),
      ],
    );
    final stop = tagged(
      'end-test',
      TextButton.icon(
        onPressed: end,
        style: TextButton.styleFrom(foregroundColor: Colors.white),
        icon: const Icon(Icons.exit_to_app, size: 17),
        label: const Text('End test'),
      ),
    );
    final positions = Wrap(
      spacing: 3,
      runSpacing: 1,
      children: [
        for (final p in TestPosition.values)
          tagged(
            'test-${p.name}',
            Semantics(
              selected: p == selected,
              child: TextButton(
                style: TextButton.styleFrom(
                  minimumSize: const Size(0, 44),
                  padding: EdgeInsets.symmetric(horizontal: wide ? 15 : 10),
                  shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(11),
                  ),
                  backgroundColor: selected == p
                      ? ([TestPosition.weak, TestPosition.outside].contains(p)
                            ? const Color(0xffffdaa5)
                            : const Color(0xff9fefc7))
                      : null,
                  foregroundColor: selected == p ? ink : Colors.white,
                ),
                onPressed: () => change(p),
                child: Text(
                  p.label,
                  style: TextStyle(
                    fontSize: wide ? 14 : 13,
                    fontWeight: FontWeight.w600,
                  ),
                ),
              ),
            ),
          ),
      ],
    );
    return ColoredBox(
      color: const Color(0xff133c33),
      child: Frame(
        child: Padding(
          padding: const EdgeInsets.symmetric(vertical: 11),
          child: wide
              ? Row(
                  mainAxisAlignment: MainAxisAlignment.spaceBetween,
                  children: [title, positions, stop],
                )
              : Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        Expanded(child: title),
                        stop,
                      ],
                    ),
                    gap(6),
                    positions,
                  ],
                ),
        ),
      ),
    );
  }
}

class Login extends StatefulWidget {
  const Login({super.key, required this.demo, required this.onLogin});
  final bool demo;
  final Future<void> Function(String, Json) onLogin;
  @override
  State<Login> createState() => _LoginState();
}

class _LoginState extends State<Login> {
  final id = TextEditingController(), pass = TextEditingController();
  final form = GlobalKey<FormState>();
  bool loading = false;
  String? error;
  @override
  void dispose() {
    id.dispose();
    pass.dispose();
    super.dispose();
  }

  Future<void> go([String? role]) async {
    if (loading || (role == null && !form.currentState!.validate())) return;
    setState(() {
      loading = true;
      error = null;
    });
    try {
      await widget.onLogin(
        role == null ? 'login' : 'demo',
        role == null
            ? {'login': id.text.trim(), 'password': pass.text}
            : {'role': role},
      );
    } catch (e) {
      if (mounted) setState(() => error = reason(e));
    } finally {
      if (mounted) setState(() => loading = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final width = MediaQuery.sizeOf(context).width;
    final scale = MediaQuery.textScalerOf(context).scale(14) / 14;
    final wide = width >= 850 && scale <= 1.35;
    final artWidth = ((width - 76).clamp(0.0, 1040.0) - 2) / 2;
    final fieldWidth = wide
        ? artWidth - 104
        : (width - 32).clamp(0.0, 480.0) - 46;
    final stackRoles = fieldWidth < 295 * scale;
    Widget roleButton(String role) => tagged(
      'demo-${role.toLowerCase()}',
      OutlinedButton.icon(
        onPressed: loading ? null : () => go(role.toLowerCase()),
        icon: Icon(
          role == 'Employee' ? Icons.person_outline : Icons.store_outlined,
          size: 18,
        ),
        label: Text(role),
      ),
    );
    final content = Form(
      key: form,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          if (!wide) ...[const Logo(), gap(26)],
          heading('Welcome back', wide ? 32 : 28),
          gap(8),
          note('Sign in to manage your attendance.'),
          gap(30),
          tagged(
            'login-id',
            TextFormField(
              controller: id,
              autofillHints: const [AutofillHints.username],
              autocorrect: false,
              validator: (v) => v == null || v.trim().isEmpty
                  ? 'Enter your employee ID'
                  : null,
              decoration: const InputDecoration(
                labelText: 'Employee ID',
                prefixIcon: Icon(Icons.person_outline),
              ),
              textInputAction: TextInputAction.next,
            ),
          ),
          gap(),
          SecretField(pass, 'Password', submit: go),
          gap(20),
          if (error != null) ...[Notice(error!, error: true), gap()],
          primary('sign-in', 'Sign in', Icons.arrow_forward, go, busy: loading),
          if (widget.demo) ...[
            gap(22),
            Row(
              children: [
                const Expanded(child: Divider()),
                space(),
                ConstrainedBox(
                  constraints: BoxConstraints(
                    maxWidth: fieldWidth.clamp(100.0, 600.0) * .7,
                  ),
                  child: note('Local demo', size: 13),
                ),
                space(),
                const Expanded(child: Divider()),
              ],
            ),
            gap(12),
            if (stackRoles)
              Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  roleButton('Employee'),
                  gap(8),
                  roleButton('Manager'),
                ],
              )
            else
              Row(
                children: [
                  Expanded(child: roleButton('Employee')),
                  space(12),
                  Expanded(child: roleButton('Manager')),
                ],
              ),
          ],
          gap(24),
          note(
            'Need access? Ask your store manager for your sign-in details.',
            size: 13,
          ),
        ],
      ),
    );
    return Center(
      child: SingleChildScrollView(
        padding: EdgeInsets.all(wide ? 38 : 16),
        child: ConstrainedBox(
          constraints: BoxConstraints(maxWidth: wide ? 1040 : 480),
          child: Panel(
            pad: 0,
            child: wide
                ? IntrinsicHeight(
                    child: Row(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        Expanded(
                          child: ColoredBox(
                            color: const Color(0xffdef4e8),
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.stretch,
                              children: [
                                const Padding(
                                  padding: EdgeInsets.fromLTRB(44, 40, 44, 0),
                                  child: Logo(size: 26),
                                ),
                                Padding(
                                  padding: const EdgeInsets.fromLTRB(
                                    44,
                                    50,
                                    24,
                                    12,
                                  ),
                                  child: heading(
                                    'Every shift\nstarts here.',
                                    52,
                                  ),
                                ),
                                const Spacer(),
                                SizedBox(
                                  height: artWidth * 512 / 760,
                                  child: SvgPicture.asset(
                                    'assets/store.svg',
                                    fit: BoxFit.cover,
                                    excludeFromSemantics: true,
                                  ),
                                ),
                              ],
                            ),
                          ),
                        ),
                        Expanded(
                          child: Padding(
                            padding: const EdgeInsets.all(52),
                            child: Center(child: content),
                          ),
                        ),
                      ],
                    ),
                  )
                : Padding(padding: const EdgeInsets.all(22), child: content),
          ),
        ),
      ),
    );
  }
}

class PasswordForm extends StatefulWidget {
  const PasswordForm({super.key, required this.submit, this.logout});
  final Future<void> Function(Json) submit;
  final VoidCallback? logout;
  @override
  State<PasswordForm> createState() => _PasswordState();
}

class _PasswordState extends State<PasswordForm> {
  final old = TextEditingController(),
      fresh = TextEditingController(),
      repeat = TextEditingController();
  final form = GlobalKey<FormState>();
  String? error;
  bool busy = false;
  @override
  void dispose() {
    old.dispose();
    fresh.dispose();
    repeat.dispose();
    super.dispose();
  }

  Future<void> save() async {
    if (busy || !form.currentState!.validate()) return;
    if (repeat.text != fresh.text) {
      setState(() => error = 'The passwords don’t match.');
      return;
    }
    setState(() {
      busy = true;
      error = null;
    });
    try {
      await widget.submit({'current': old.text, 'password': fresh.text});
    } catch (e) {
      if (mounted) setState(() => error = reason(e));
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => Form(
    key: form,
    child: Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const TokenIcon(Icons.lock_outline),
        gap(),
        heading(
          widget.logout == null
              ? 'Change password'
              : 'Create a private password',
        ),
        gap(8),
        note('Use at least 12 characters. Keep your password private.'),
        gap(22),
        SecretField(
          old,
          widget.logout == null ? 'Current password' : 'Temporary password',
          id: 'current',
        ),
        gap(),
        SecretField(fresh, 'New password', id: 'new', fresh: true),
        gap(),
        SecretField(repeat, 'Confirm password', id: 'repeat', submit: save),
        gap(),
        if (error != null) ...[Notice(error!, error: true), gap()],
        primary(
          'save-password',
          'Save password',
          Icons.check,
          save,
          busy: busy,
        ),
        if (widget.logout != null)
          Center(
            child: TextButton(
              onPressed: widget.logout,
              child: const Text('Sign out'),
            ),
          ),
      ],
    ),
  );
}
