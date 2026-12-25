import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:material_ui/material_ui.dart';
import 'package:flutter_svg/flutter_svg.dart';

import 'api.dart';
import 'capture.dart';
import 'domain.dart';
import 'style.dart';
import 'device.dart' as device;

class EmployeePage extends StatelessWidget {
  const EmployeePage({
    super.key,
    required this.state,
    required this.page,
    required this.api,
    required this.clock,
    required this.position,
    required this.logout,
    required this.change,
    required this.reload,
    required this.navigate,
  });
  final Json state;
  final int page;
  final Api api;
  final StoreClock clock;
  final TestPosition? position;
  final VoidCallback logout, change;
  final Future<void> Function() reload;
  final ValueChanged<int> navigate;

  @override
  Widget build(BuildContext context) {
    final user = state['user'] as Json;
    final store = state['store'] as Json;
    final shifts = rows(state['shifts']);
    if (page == 1) {
      return Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          heading('Shift history', 32),
          gap(6),
          note('Your last 90 shifts · ${state['timezone']}'),
          gap(22),
          ShiftList(shifts: shifts, clock: clock),
        ],
      );
    }
    if (page == 2) {
      return Align(
        alignment: Alignment.topCenter,
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 580),
          child: Panel(
            child: Profile(
              data: state,
              clock: clock,
              logout: logout,
              change: change,
            ),
          ),
        ),
      );
    }
    final setup = state['next'] == 'enroll', active = state['next'] == 'out';
    final strict = !trialBuild || state['attendance'] == 'managed';
    final allowed =
        !strict ||
        (!kIsWeb &&
            state['attendance'] == 'managed' &&
            (state['platforms'] as List).contains(device.phonePlatform));
    final simulated = position != null && position != TestPosition.device;
    final compact =
        MediaQuery.sizeOf(context).width < 815 ||
        MediaQuery.textScalerOf(context).scale(14) > 18;
    final title = setup
        ? 'Set up face verification'
        : active
        ? 'You’re checked in'
        : 'Ready to check in?';
    final label = setup
        ? 'Set up my face'
        : active
        ? 'Check out'
        : 'Check in';
    final location = Panel(
      pad: 0,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Expanded(
            child: SizedBox(
              height: 310,
              child: Stack(
                fit: StackFit.expand,
                children: [
                  SvgPicture.asset(
                    'assets/store.svg',
                    fit: BoxFit.cover,
                    alignment: const Alignment(0, -.6),
                    excludeFromSemantics: true,
                  ),
                  Positioned(
                    left: 16,
                    top: 16,
                    child: Material(
                      color: Colors.white,
                      borderRadius: BorderRadius.circular(24),
                      child: Padding(
                        padding: const EdgeInsets.symmetric(
                          horizontal: 13,
                          vertical: 8,
                        ),
                        child: Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            const Icon(
                              Icons.my_location,
                              size: 17,
                              color: accent,
                            ),
                            space(6),
                            Text(
                              '${store['radius']} m radius',
                              style: const TextStyle(
                                fontWeight: FontWeight.w700,
                                fontSize: 13,
                              ),
                            ),
                          ],
                        ),
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ),
          Padding(
            padding: const EdgeInsets.all(20),
            child: Row(
              children: [
                const TokenIcon(Icons.place_outlined),
                space(15),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      const Text(
                        'ASSIGNED STORE',
                        style: TextStyle(
                          letterSpacing: 1.35,
                          fontSize: 11,
                          fontWeight: FontWeight.w700,
                          color: muted,
                        ),
                      ),
                      gap(4),
                      heading(store['name'], 22),
                      gap(4),
                      note(store['address']),
                    ],
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
    final punch = Panel(
      pad: compact ? 20 : 32,
      child: Column(
        mainAxisAlignment: MainAxisAlignment.center,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              TokenIcon(
                setup
                    ? Icons.face_retouching_natural
                    : active
                    ? Icons.schedule
                    : Icons.login,
                size: compact ? 48 : 58,
              ),
              space(),
              Expanded(
                child: Align(
                  alignment: Alignment.centerRight,
                  child: BadgeText(
                    setup
                        ? 'First sign-in'
                        : active
                        ? 'On shift'
                        : 'Off shift',
                    active: active,
                  ),
                ),
              ),
            ],
          ),
          gap(compact ? 17 : 24),
          heading(title, compact ? 24 : 30),
          gap(10),
          note(
            setup
                ? 'Take a live selfie at your store so we can match your face on future shifts.'
                : 'Verify your location and face to ${active ? 'finish' : 'start'} your shift.',
          ),
          gap(compact ? 19 : 26),
          if (active && shifts.isNotEmpty) ...[
            Detail('Started at', clock.time(shifts.first['started'])),
            Detail(
              'Time on shift',
              durationLabel(clock.now - (shifts.first['started'] as int)),
            ),
          ] else if (allowed)
            Wrap(
              crossAxisAlignment: WrapCrossAlignment.center,
              spacing: 12,
              runSpacing: 10,
              children: [
                smallStep(Icons.my_location, 'Verify location'),
                const Icon(Icons.arrow_forward, size: 18, color: muted),
                smallStep(
                  Icons.photo_camera_outlined,
                  setup ? 'Enroll face' : 'Match face',
                ),
              ],
            ),
          gap(compact ? 19 : 26),
          if (allowed) ...[
            primary(
              'capture',
              label,
              setup ? Icons.face_outlined : Icons.camera_alt_outlined,
              () async {
                await showDialog<void>(
                  context: context,
                  barrierDismissible: false,
                  builder: (_) => CaptureDialog(
                    state: state,
                    position: position,
                    api: api,
                    clock: clock,
                  ),
                );
                await reload();
              },
            ),
            gap(12),
            Row(
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                const Icon(Icons.shield_outlined, size: 16, color: muted),
                space(6),
                Flexible(
                  child: note(
                    simulated
                        ? 'Simulated store distance for this test.'
                        : 'Location is only used during verification.',
                    size: 13,
                  ),
                ),
              ],
            ),
          ] else
            Notice(
              (state['platforms'] as List).isEmpty
                  ? 'Phone verification is not configured. Contact your manager.'
                  : device.phonePlatform == 'web'
                  ? 'Use the ShiftPin app on your enrolled phone to record attendance. You can review your shifts here.'
                  : 'This store has not enabled verification for this phone. Contact your manager.',
              icon: Icons.phonelink_lock,
            ),
        ],
      ),
    );
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Wrap(
          alignment: WrapAlignment.spaceBetween,
          crossAxisAlignment: WrapCrossAlignment.center,
          runSpacing: 7,
          spacing: 10,
          children: [
            heading(
              'Hello, ${(user['name'] as String).split(' ').first}',
              compact ? 29 : 38,
            ),
            Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                const Icon(
                  Icons.calendar_today_outlined,
                  size: 17,
                  color: muted,
                ),
                space(8),
                Flexible(
                  child: note(
                    '${clock.format(clock.now, compact ? 'EEE, d MMM' : 'EEEE, d MMMM')}  ·  ${clock.time(clock.now)}',
                    size: 14,
                  ),
                ),
              ],
            ),
          ],
        ),
        gap(compact ? 18 : 24),
        if (compact) ...[
          Panel(
            pad: 15,
            child: Row(
              children: [
                ClipRRect(
                  borderRadius: BorderRadius.circular(12),
                  child: SizedBox(
                    width: 72,
                    height: 76,
                    child: SvgPicture.asset(
                      'assets/store.svg',
                      fit: BoxFit.cover,
                      excludeFromSemantics: true,
                    ),
                  ),
                ),
                space(13),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      heading(store['name'], 18),
                      gap(3),
                      note(store['address'], size: 13),
                      gap(3),
                      Text(
                        '${store['radius']} m radius',
                        style: const TextStyle(
                          color: accent,
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                    ],
                  ),
                ),
              ],
            ),
          ),
          gap(14),
          punch,
        ] else
          IntrinsicHeight(
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Expanded(flex: 11, child: location),
                space(23),
                Expanded(flex: 10, child: punch),
              ],
            ),
          ),
        if (state['mode'] == 'demo' && !simulated && setup)
          Padding(
            padding: const EdgeInsets.only(top: 12),
            child: note(
              'Testing at a different site? Go to Manager demo → Stores to update the demo pin.',
              size: 14,
            ),
          ),
        gap(compact ? 25 : 32),
        Wrap(
          alignment: WrapAlignment.spaceBetween,
          crossAxisAlignment: WrapCrossAlignment.center,
          children: [
            heading('Recent shifts', 22),
            TextButton.icon(
              onPressed: () => navigate(1),
              icon: const Icon(Icons.chevron_right),
              label: const Text('View history'),
            ),
          ],
        ),
        gap(10),
        ShiftList(shifts: shifts.take(3).toList(), clock: clock),
      ],
    );
  }

  Widget smallStep(IconData icon, String label) => Row(
    mainAxisSize: MainAxisSize.min,
    children: [
      Icon(icon, color: accent, size: 20),
      space(7),
      Flexible(
        child: Text(
          label,
          style: const TextStyle(fontSize: 14, fontWeight: FontWeight.w600),
        ),
      ),
    ],
  );
}

class Profile extends StatelessWidget {
  const Profile({
    super.key,
    required this.data,
    required this.clock,
    required this.logout,
    required this.change,
  });
  final Json data;
  final StoreClock clock;
  final VoidCallback logout, change;
  @override
  Widget build(BuildContext context) {
    final user = data['user'];
    final employee = user['role'] == 'employee';
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: const EdgeInsets.only(right: 24),
          child: Row(
            children: [
              CircleAvatar(
                radius: 26,
                backgroundColor: mint,
                foregroundColor: accent,
                child: Text(
                  initials(user['name']),
                  style: const TextStyle(fontWeight: FontWeight.w700),
                ),
              ),
              space(14),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    heading(user['name'], 22),
                    gap(3),
                    note(user['login']),
                  ],
                ),
              ),
            ],
          ),
        ),
        gap(16),
        Detail('Role', employee ? 'Employee' : 'Manager'),
        if (employee) ...[
          Detail('Store', data['store']['name']),
          Detail(
            'Face setup',
            user['enrolled_at'] == null
                ? 'Pending'
                : 'Enrolled ${clock.date(user['enrolled_at'])}',
          ),
        ],
        Detail('Time zone', data['timezone']),
        gap(18),
        if (employee) ...[
          note(
            'Your manager can remove your face template or help with a missed shift. Ask about an alternative if you can’t use the camera.',
            size: 14,
          ),
          gap(),
        ],
        if (data['mode'] != 'demo' ||
            !['EMP-101', 'MANAGER'].contains(user['login'])) ...[
          OutlinedButton.icon(
            onPressed: change,
            icon: const Icon(Icons.lock_outline),
            label: const Text('Change password'),
          ),
          gap(10),
        ],
        tagged(
          'logout',
          OutlinedButton.icon(
            onPressed: logout,
            icon: const Icon(Icons.logout),
            label: const Text('Sign out'),
          ),
        ),
      ],
    );
  }
}

class ShiftList extends StatelessWidget {
  const ShiftList({
    super.key,
    required this.shifts,
    required this.clock,
    this.report = false,
  });
  final List<Json> shifts;
  final StoreClock clock;
  final bool report;
  @override
  Widget build(BuildContext context) {
    if (shifts.isEmpty) {
      return Panel(
        child: Row(
          children: [
            const TokenIcon(Icons.history_outlined),
            space(14),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  heading('No shifts yet', 18),
                  gap(4),
                  note(
                    report
                        ? 'No shifts started on this date.'
                        : 'Your first check-in will appear here.',
                    size: 14,
                  ),
                ],
              ),
            ),
          ],
        ),
      );
    }
    return Panel(
      pad: 0,
      child: Column(
        children: [
          for (int i = 0; i < shifts.length; i++) ...[
            if (i > 0) const Divider(height: 1),
            _row(shifts[i]),
          ],
        ],
      ),
    );
  }

  Widget _row(Json shift) {
    final start = shift['started'] as int, end = shift['ended'] as int?;
    final who = report
        ? '${shift['name']} · ${shift['login']}'
        : shift['store_name'] as String;
    final subtitle = report
        ? shift['store_name'] as String
        : '${clock.date(start)} · ${shift['in_distance']} m from pin';
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 17),
      child: LayoutBuilder(
        builder: (context, box) {
          final narrow =
              box.maxWidth < 570 ||
              MediaQuery.textScalerOf(context).scale(14) > 18;
          final name = Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [heading(who, 17), gap(4), note(subtitle, size: 13)],
          );
          final times = Wrap(
            spacing: 12,
            runSpacing: 7,
            alignment: WrapAlignment.spaceBetween,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              Text(
                '${clock.time(start)} → ${end == null
                    ? 'In progress'
                    : clock.day(end) == clock.day(start)
                    ? clock.time(end)
                    : clock.format(end, 'd MMM, h:mm a')}',
                style: const TextStyle(fontWeight: FontWeight.w600),
              ),
              end == null
                  ? const BadgeText('Active')
                  : note(durationLabel(end - start), size: 14),
            ],
          );
          if (narrow) {
            return Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [name, gap(12), times],
            );
          }
          return Row(
            children: [
              TokenIcon(
                report ? Icons.person_outline : Icons.calendar_month_outlined,
                size: 44,
              ),
              space(14),
              Expanded(child: name),
              space(12),
              Expanded(child: times),
            ],
          );
        },
      ),
    );
  }
}
