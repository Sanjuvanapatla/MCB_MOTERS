import 'dart:async';

import 'package:material_ui/material_ui.dart';

import 'admin_forms.dart';

import 'api.dart';
import 'device.dart' as device;
import 'domain.dart';
import 'employee.dart';
import 'style.dart';

class ManagerPage extends StatelessWidget {
  const ManagerPage({
    super.key,
    required this.state,
    required this.clock,
    required this.api,
    required this.page,
    required this.live,
    required this.reload,
    required this.navigate,
  });
  final Json state;
  final StoreClock clock;
  final Api api;
  final int page;
  final bool live;
  final Future<void> Function() reload;
  final ValueChanged<int> navigate;

  List<Json> get team => rows(state['team']);
  List<Json> get stores => rows(state['stores']);
  String storeName(int id) =>
      stores.where((s) => s['id'] == id).firstOrNull?['name'] ?? 'Unassigned';
  bool get strict => state['attendance'] == 'managed';

  Future<void> edit(BuildContext c, String op, [Json? item]) async {
    final result = await showDialog<Json>(
      context: c,
      barrierDismissible: false,
      builder: (_) =>
          AdminForm(api: api, action: op, person: item, state: state),
    );
    if (result == null) return;
    await reload();
    if (!c.mounted) return;
    if (result['temporary'] != null || result['code'] != null) {
      await showSecret(c, result, clock);
    } else {
      snack(c, op == 'store' ? 'Store saved.' : 'Employee updated.');
    }
  }

  Future<void> person(BuildContext c, Json user) async {
    final actions = user['enabled'] == 1
        ? [
            if (strict &&
                user['enrolled_at'] == null &&
                user['temp_until'] == null)
              'approve',
            if (state['mode'] != 'demo' || user['login'] != 'EMP-101')
              'password',
            if (stores.length > 1) 'transfer',
            'reset_face',
            'disable',
          ]
        : ['restore'];
    final op = await showDialog<String>(
      context: c,
      builder: (ctx) => Popup(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Padding(
              padding: const EdgeInsets.only(right: 25),
              child: heading(user['name'], 23),
            ),
            gap(4),
            note('${user['login']} · ${storeName(user['store_id'])}'),
            gap(),
            Detail(
              'Face setup',
              user['enrolled_at'] == null
                  ? 'Pending'
                  : clock.date(user['enrolled_at']),
            ),
            Detail(
              'Shift',
              user['on_since'] == null
                  ? 'Off shift'
                  : 'Since ${clock.time(user['on_since'])}',
            ),
            if (strict &&
                user['temp_until'] != null &&
                user['enabled'] == 1) ...[
              gap(),
              const Notice(
                'Ask the employee to set a private password. Then open their profile to approve enrollment.',
              ),
            ],
            gap(10),
            for (final action in actions)
              tagged(
                'action-$action',
                ListTile(
                  contentPadding: EdgeInsets.zero,
                  leading: Icon(
                    operations[action]!.$3,
                    color: action == 'disable' ? danger : accent,
                  ),
                  title: Text(
                    operations[action]!.$1,
                    style: TextStyle(
                      color: action == 'disable' ? danger : ink,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                  trailing: const Icon(Icons.chevron_right),
                  onTap: () => Navigator.pop(ctx, action),
                ),
              ),
          ],
        ),
      ),
    );
    if (op != null && c.mounted) await edit(c, op, user);
  }

  Widget title(String text, String desc, Widget? action) => Wrap(
    alignment: WrapAlignment.spaceBetween,
    crossAxisAlignment: WrapCrossAlignment.center,
    runSpacing: 12,
    spacing: 16,
    children: [
      Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [heading(text, 32), gap(6), note(desc)],
      ),
      ?action,
    ],
  );

  Widget add(BuildContext context, String op) => tagged(
    'add-$op',
    FilledButton.icon(
      onPressed: () => edit(context, op),
      icon: const Icon(Icons.add),
      label: Text(op == 'employee' ? 'Add employee' : 'Add store'),
    ),
  );

  @override
  Widget build(BuildContext context) {
    if (page == 1) {
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          title(
            'Team',
            'Manage store assignments and face setup.',
            add(context, stores.isEmpty ? 'store' : 'employee'),
          ),
          gap(24),
          TeamList(
            team: team,
            clock: clock,
            store: storeName,
            open: (p) => person(context, p),
          ),
        ],
      );
    }
    if (page == 2) {
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          title(
            'Stores',
            'Set each store’s location and attendance radius.',
            add(context, 'store'),
          ),
          gap(24),
          if (stores.isEmpty)
            const Notice('Add your first store to invite employees.')
          else
            ResponsiveGrid(
              minWidth: 320,
              maxCols: 3,
              children: [
                for (final s in stores)
                  Panel(
                    pad: 20,
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Wrap(
                          alignment: WrapAlignment.spaceBetween,
                          spacing: 14,
                          crossAxisAlignment: WrapCrossAlignment.center,
                          children: [
                            const TokenIcon(
                              Icons.storefront_outlined,
                              size: 46,
                            ),
                            tagged(
                              "edit-store-${s['id']}",
                              TextButton.icon(
                                onPressed: () => edit(context, 'store', s),
                                icon: const Icon(Icons.edit_outlined, size: 18),
                                label: const Text('Edit store'),
                              ),
                            ),
                          ],
                        ),
                        gap(16),
                        heading(s['name'], 22),
                        gap(6),
                        note(s['address']),
                        gap(),
                        Detail('Radius', '${s['radius']} m'),
                        Detail(
                          'Store pin',
                          '${s['lat'].toStringAsFixed(6)}, ${s['lon'].toStringAsFixed(6)}',
                        ),
                        Detail(
                          'Employees',
                          '${team.where((p) => p['store_id'] == s['id'] && p['enabled'] == 1).length}',
                        ),
                        gap(8),
                        TextButton.icon(
                          onPressed: () => preview(
                            context,
                            (s['lat'] as num).toDouble(),
                            (s['lon'] as num).toDouble(),
                          ),
                          label: const Text('View on Google Maps'),
                          icon: const Icon(Icons.open_in_new, size: 18),
                        ),
                      ],
                    ),
                  ),
              ],
            ),
        ],
      );
    }
    if (page == 3) {
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          title(
            'Reports',
            'Shifts by check-in date · ${state['timezone']}',
            null,
          ),
          gap(24),
          Reports(
            api: api,
            clock: clock,
            revision: rows(state['events']).firstOrNull?['id'] ?? 0,
          ),
        ],
      );
    }
    final active = team.where((p) => p['enabled'] == 1).toList();
    final checked = active.where((p) => p['on_since'] != null).toList();
    final pending = active.where((p) => p['enrolled_at'] == null).length;
    final stats = [
      ('On shift', checked.length, Icons.schedule),
      ('Active employees', active.length, Icons.people_outline),
      ('Pending face setup', pending, Icons.face_outlined),
      ('Stores', stores.length, Icons.storefront_outlined),
    ];
    final events = rows(state['events']);
    final activity = Panel(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Wrap(
            crossAxisAlignment: WrapCrossAlignment.center,
            alignment: WrapAlignment.spaceBetween,
            children: [
              heading('Live activity', 22),
              TextButton(
                onPressed: () => navigate(3),
                child: const Text('View reports'),
              ),
            ],
          ),
          gap(12),
          if (events.isEmpty)
            note('New enrollments and shifts will appear here.'),
          for (final event in events.take(9))
            ListTile(
              contentPadding: EdgeInsets.zero,
              leading: TokenIcon(
                event['event'] == 'checked_in'
                    ? Icons.login
                    : event['event'] == 'checked_out'
                    ? Icons.logout
                    : Icons.face_outlined,
                size: 42,
              ),
              title: Text(
                event['name'],
                style: const TextStyle(fontWeight: FontWeight.w700),
              ),
              subtitle: Text(
                '${event['event'] == 'checked_in'
                    ? 'Checked in'
                    : event['event'] == 'checked_out'
                    ? 'Checked out'
                    : 'Face enrolled'} · ${event['store_name']}',
              ),
              trailing: Text(clock.time(event['created'])),
            ),
        ],
      ),
    );
    final presence = Panel(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Wrap(
            crossAxisAlignment: WrapCrossAlignment.center,
            alignment: WrapAlignment.spaceBetween,
            children: [
              heading('On shift', 22),
              TextButton(
                onPressed: () => navigate(1),
                child: const Text('View team'),
              ),
            ],
          ),
          gap(12),
          if (checked.isEmpty) note('Nobody has checked in yet.'),
          for (final p in checked)
            ListTile(
              contentPadding: EdgeInsets.zero,
              leading: CircleAvatar(
                backgroundColor: mint,
                child: Text(
                  initials(p['name']),
                  style: const TextStyle(
                    color: accent,
                    fontWeight: FontWeight.w700,
                  ),
                ),
              ),
              title: Text(p['name']),
              subtitle: Text(storeName(p['store_id'])),
              trailing: Text(clock.time(p['on_since'])),
              onTap: () => person(context, p),
            ),
        ],
      ),
    );
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        title(
          'Store overview',
          '${clock.format(clock.now, 'EEEE, d MMMM')} · ${state['timezone']}',
          tagged('live', BadgeText(live ? 'Live' : 'Connecting', active: live)),
        ),
        gap(22),
        if (strict && (state['platforms'] as List).isEmpty) ...[
          const Notice(
            'Phone verification is not configured yet. Attendance will stay blocked until setup is complete.',
            error: true,
          ),
          gap(),
        ],
        if (stores.isEmpty || active.isEmpty) ...[
          Panel(
            child: Wrap(
              spacing: 20,
              runSpacing: 12,
              alignment: WrapAlignment.spaceBetween,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                heading(
                  stores.isEmpty
                      ? 'Add your first store'
                      : 'Invite your first employee',
                  21,
                ),
                add(context, stores.isEmpty ? 'store' : 'employee'),
              ],
            ),
          ),
          gap(20),
        ],
        ResponsiveGrid(
          minWidth: 148,
          maxCols: 4,
          children: [
            for (final stat in stats)
              Panel(
                pad: 17,
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Icon(stat.$3, color: accent),
                    gap(9),
                    heading('${stat.$2}', 30),
                    gap(3),
                    note(stat.$1, size: 14),
                  ],
                ),
              ),
          ],
        ),
        gap(22),
        ResponsiveGrid(
          minWidth: 400,
          maxCols: 2,
          children: [activity, presence],
        ),
      ],
    );
  }
}

class ResponsiveGrid extends StatelessWidget {
  const ResponsiveGrid({
    super.key,
    required this.minWidth,
    required this.maxCols,
    required this.children,
  });
  final double minWidth;
  final int maxCols;
  final List<Widget> children;
  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (ctx, box) {
      final count = ((box.maxWidth + 16) / (minWidth + 16)).floor().clamp(
        1,
        maxCols,
      );
      final width = (box.maxWidth - 16 * (count - 1)) / count;
      return Wrap(
        spacing: 16,
        runSpacing: 16,
        children: [
          for (final child in children) SizedBox(width: width, child: child),
        ],
      );
    },
  );
}

class TeamList extends StatefulWidget {
  const TeamList({
    super.key,
    required this.team,
    required this.open,
    required this.store,
    required this.clock,
  });
  final List<Json> team;
  final Function(Json) open;
  final String Function(int) store;
  final StoreClock clock;
  @override
  State<TeamList> createState() => _TeamListState();
}

class _TeamListState extends State<TeamList> {
  String search = '';
  @override
  Widget build(BuildContext context) {
    final people = widget.team.where(
      (p) => [
        p['name'],
        p['login'],
        widget.store(p['store_id']),
      ].join(' ').toLowerCase().contains(search),
    );
    return Panel(
      pad: 18,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          tagged(
            'search',
            TextField(
              onChanged: (s) => setState(() => search = s.trim().toLowerCase()),
              decoration: const InputDecoration(
                prefixIcon: Icon(Icons.search),
                labelText: 'Search name, employee ID or store',
              ),
            ),
          ),
          gap(),
          if (people.isEmpty)
            note(
              search.isNotEmpty
                  ? 'No matches.'
                  : 'Add an employee to get started.',
            ),
          for (final p in people) employee(p),
        ],
      ),
    );
  }

  Widget employee(Json p) {
    final disabled = p['enabled'] == 0;
    final expired =
        p['temp_until'] != null && p['temp_until'] < widget.clock.now;
    final on = p['on_since'] != null && !disabled;
    final status = disabled
        ? 'Disabled'
        : expired
        ? 'Invite expired'
        : on
        ? 'On shift'
        : p['enrolled_at'] == null
        ? 'Setup pending'
        : 'Off shift';
    return tagged(
      "employee-${p['id']}",
      InkWell(
        onTap: () => widget.open(p),
        child: Padding(
          padding: const EdgeInsets.symmetric(vertical: 14),
          child: Row(
            children: [
              CircleAvatar(
                backgroundColor: mint,
                foregroundColor: accent,
                child: Text(initials(p['name'])),
              ),
              space(12),
              Expanded(
                child: Wrap(
                  spacing: 14,
                  runSpacing: 8,
                  alignment: WrapAlignment.spaceBetween,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        heading(p['name'], 16),
                        gap(4),
                        note(
                          "${p['login']} · ${widget.store(p['store_id'])}",
                          size: 13,
                        ),
                      ],
                    ),
                    BadgeText(
                      status,
                      active: on,
                      warning:
                          !disabled && (expired || p['enrolled_at'] == null),
                    ),
                  ],
                ),
              ),
              const Icon(Icons.chevron_right, color: muted),
            ],
          ),
        ),
      ),
    );
  }
}

class Reports extends StatefulWidget {
  const Reports({
    super.key,
    required this.api,
    required this.clock,
    required this.revision,
  });
  final Api api;
  final StoreClock clock;
  final int revision;
  @override
  State<Reports> createState() => _ReportsState();
}

class _ReportsState extends State<Reports> {
  late String day;
  late Future<Json> report;
  bool saving = false;
  void fetch() {
    report = widget.api.call('report?day=$day');
  }

  @override
  void initState() {
    super.initState();
    day = widget.clock.today;
    fetch();
  }

  @override
  void didUpdateWidget(Reports old) {
    super.didUpdateWidget(old);
    if (widget.revision != old.revision) fetch();
  }

  Future<void> pick() async {
    final date = await showDatePicker(
      context: context,
      initialDate: DateTime.parse(day),
      firstDate: DateTime(1970),
      lastDate: DateTime.parse(widget.clock.today),
    );
    if (date != null && mounted) {
      setState(() {
        day = date.toIso8601String().substring(0, 10);
        fetch();
      });
    }
  }

  Future<void> save() async {
    setState(() => saving = true);
    final selected = day;
    try {
      final bytes = await widget.api.report(selected);
      await device.downloadCsv(bytes, selected);
      if (mounted) snack(context, 'CSV prepared for $selected.');
    } catch (e) {
      if (mounted) snack(context, reason(e));
    } finally {
      if (mounted) setState(() => saving = false);
    }
  }

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      Wrap(
        spacing: 12,
        runSpacing: 10,
        alignment: WrapAlignment.spaceBetween,
        children: [
          tagged(
            'report-date',
            OutlinedButton.icon(
              onPressed: pick,
              icon: const Icon(Icons.calendar_month_outlined),
              label: Text(day),
            ),
          ),
          tagged(
            'download',
            FilledButton.icon(
              onPressed: saving ? null : save,
              icon: const Icon(Icons.download_outlined),
              label: const Text('Download CSV'),
            ),
          ),
        ],
      ),
      gap(18),
      FutureBuilder<Json>(
        future: report,
        builder: (ctx, snapshot) {
          if (snapshot.hasError) {
            return Column(
              children: [
                Notice(reason(snapshot.error!), error: true),
                TextButton(
                  onPressed: () => setState(fetch),
                  child: const Text('Try again'),
                ),
              ],
            );
          }
          if (snapshot.connectionState != ConnectionState.done) {
            return const LinearProgressIndicator();
          }
          return ShiftList(
            shifts: rows(snapshot.data!['shifts']),
            clock: widget.clock,
            report: true,
          );
        },
      ),
    ],
  );
}
