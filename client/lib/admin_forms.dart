import 'package:material_ui/material_ui.dart';
import 'package:flutter/services.dart';

import 'api.dart';
import 'device.dart' as device;
import 'domain.dart';
import 'style.dart';

const operations = {
  'password': (
    'Reset password',
    'Issue a new temporary password. The enrolled face and phone stay linked.',
    Icons.lock_outline,
  ),
  'reset_face': (
    'Reset face setup',
    'Remove the encrypted face template and unlink the phone. Verify the employee’s identity in person before allowing a new enrollment.',
    Icons.face_outlined,
  ),
  'transfer': (
    'Transfer employee',
    'Choose the new assigned store. Finish any open shift first.',
    Icons.swap_horiz,
  ),
  'disable': (
    'Disable access',
    'Remove the face template and phone binding, and sign this employee out. Past attendance is kept. Any open shift remains open.',
    Icons.person_off_outlined,
  ),
  'restore': (
    'Restore access',
    'Give the employee a new temporary password. They will need to enroll again.',
    Icons.person_add_outlined,
  ),
  'approve': (
    'Approve enrollment',
    'Issue a one-time code valid for five minutes. Only share it in person after checking the employee’s identity and assigned phone.',
    Icons.verified_user_outlined,
  ),
};

Future<void> preview(BuildContext context, double lat, double lon) async {
  try {
    await device.previewPin(lat, lon);
  } catch (e) {
    if (context.mounted) snack(context, reason(e));
  }
}

class AdminForm extends StatefulWidget {
  const AdminForm({
    super.key,
    required this.api,
    required this.action,
    required this.state,
    this.person,
  });
  final String action;
  final Api api;
  final Json state;
  final Json? person;
  @override
  State<AdminForm> createState() => _AdminFormState();
}

class _AdminFormState extends State<AdminForm> {
  final form = GlobalKey<FormState>();
  final name = TextEditingController(),
      address = TextEditingController(),
      lat = TextEditingController(),
      lon = TextEditingController(),
      login = TextEditingController(),
      password = TextEditingController(),
      pair = TextEditingController();
  String get op => widget.action;
  bool get store => op == 'store';
  bool get employee => op == 'employee';
  bool get edit => widget.person != null;
  bool get auth =>
      widget.state['mode'] != 'demo' &&
      (!store && !employee ||
          store && edit && widget.state['mode'] == 'production');
  String? error, message;
  bool busy = false, finding = false, confirmed = false;
  late int radius;
  int? assignment;
  late List<Json> choices;
  @override
  void initState() {
    super.initState();
    final s = widget.person;
    radius = s?['radius'] ?? 100;
    choices = rows(widget.state['stores'])
        .where((row) => op != 'transfer' || row['id'] != s?['store_id'])
        .toList();
    assignment = choices.firstOrNull?['id'];
    if (store && s != null) {
      name.text = s['name'];
      address.text = s['address'];
      lat.text = s['lat'].toString();
      lon.text = s['lon'].toString();
    }
  }

  @override
  void dispose() {
    for (final c in [name, address, lat, lon, login, password, pair]) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> locate() async {
    setState(() {
      finding = true;
      error = null;
      message = null;
    });
    try {
      final p = await device.locate();
      if (!mounted) return;
      final accuracy = (p['accuracy'] as num).toDouble();
      if (accuracy <= 0 ||
          accuracy > 25 ||
          !accuracy.isFinite ||
          p['mock'] == true) {
        throw Failure(
          'uncertain',
          'Location accuracy is ±${accuracy.ceil()} m. The pin has not changed. Paste verified coordinates instead.',
        );
      }
      lat.text = p['lat'].toStringAsFixed(7);
      lon.text = p['lon'].toStringAsFixed(7);
      pair.clear();
      message =
          'Accuracy ±${accuracy.ceil()} m. Confirm the pin before saving.';
    } catch (e) {
      error = reason(e);
    } finally {
      if (mounted) setState(() => finding = false);
    }
  }

  String? coord(String? value, int bound) {
    final d = double.tryParse(value?.trim() ?? '');
    return d == null || !d.isFinite || d.abs() > bound
        ? 'Use −$bound to $bound'
        : null;
  }

  void paired(String value) {
    final p = coordinatePair(value);
    if (p != null) {
      lat.text = p.$1.toString();
      lon.text = p.$2.toString();
    }
    setState(() {
      message = p == null
          ? null
          : 'Coordinates copied. Confirm the pin before saving.';
      error = null;
    });
  }

  void singleChanged(TextEditingController source, String v) {
    final p = coordinatePair(v);
    if (p != null) {
      paired(v);
      pair.clear();
    } else {
      pair.clear();
      setState(() => message = null);
    }
  }

  Future<void> save() async {
    if (busy || finding || !form.currentState!.validate()) return;
    setState(() {
      busy = true;
      error = null;
    });
    try {
      final id = widget.person?['id'];
      final current = auth ? {'current': password.text} : <String, String>{};
      Json result;
      if (store) {
        result = await widget.api.call(edit ? 'stores/$id' : 'stores', {
          'name': name.text.trim(),
          'address': address.text.trim(),
          'lat': double.parse(lat.text),
          'lon': double.parse(lon.text),
          'radius': radius,
          ...current,
        });
      } else if (employee) {
        result = await widget.api.call('employees', {
          'name': name.text.trim(),
          'login': login.text.trim(),
          'store_id': assignment,
        });
      } else if (op == 'approve') {
        result = await widget.api.call('managed/approve/$id', {
          'confirmed': confirmed,
          ...current,
        });
      } else {
        result = await widget.api.call('employees/$id', {
          'operation': op,
          if (op == 'transfer') 'store_id': assignment,
          ...current,
        });
      }
      if (mounted) Navigator.pop(context, result);
    } catch (e) {
      if (mounted) setState(() => error = reason(e));
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Widget assigned() => tagged(
    'assigned',
    DropdownButtonFormField<int>(
      isExpanded: true,
      initialValue: assignment,
      decoration: const InputDecoration(labelText: 'Assigned store'),
      items: [
        for (final s in choices)
          DropdownMenuItem<int>(
            value: s['id'],
            child: Text(s['name'], overflow: TextOverflow.ellipsis),
          ),
      ],
      onChanged: (v) => setState(() => assignment = v),
      validator: (v) => v == null ? 'Select a store' : null,
    ),
  );

  Widget field(
    String id,
    TextEditingController ctl,
    String label,
    int max, {
    String? hint,
    String? Function(String?)? validator,
    ValueChanged<String>? onChange,
  }) => tagged(
    id,
    TextFormField(
      controller: ctl,
      autocorrect: false,
      textInputAction: TextInputAction.next,
      inputFormatters: [LengthLimitingTextInputFormatter(max)],
      decoration: InputDecoration(labelText: label, hintText: hint),
      onChanged: onChange,
      validator:
          validator ??
          (v) => v == null || v.trim().length < 2
              ? 'Enter at least two characters'
              : null,
    ),
  );

  List<Widget> storeFields() => [
    note(
      'Use the entrance or the centre of the work area. You can paste a decimal coordinate pair from Google Maps.',
    ),
    gap(20),
    field('store-name', name, 'Store name', 70),
    gap(),
    field('address', address, 'Address', 140),
    gap(),
    field(
      'coordinate-pair',
      pair,
      'Paste latitude, longitude (optional)',
      80,
      hint: '17.430650, 78.408520',
      validator: (v) =>
          v != null && v.trim().isNotEmpty && coordinatePair(v) == null
          ? 'Paste two decimal coordinates separated by a comma'
          : null,
      onChange: paired,
    ),
    gap(),
    LayoutBuilder(
      builder: (ctx, box) {
        final a = field(
          'lat',
          lat,
          'Latitude',
          52,
          validator: (s) => coord(s, 90),
          onChange: (s) => singleChanged(lat, s),
        );
        final b = field(
          'lon',
          lon,
          'Longitude',
          52,
          validator: (s) => coord(s, 180),
          onChange: (s) => singleChanged(lon, s),
        );
        return box.maxWidth < 320
            ? Column(children: [a, gap(), b])
            : Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Expanded(child: a),
                  space(12),
                  Expanded(child: b),
                ],
              );
      },
    ),
    Wrap(
      spacing: 6,
      runSpacing: 1,
      children: [
        tagged(
          'locate',
          TextButton.icon(
            onPressed: finding ? null : locate,
            icon: const Icon(Icons.my_location, size: 18),
            label: Text(
              finding ? 'Finding location…' : 'Use my current location',
            ),
          ),
        ),
        if (coord(lat.text, 90) == null && coord(lon.text, 180) == null)
          TextButton.icon(
            onPressed: () => preview(
              context,
              double.parse(lat.text),
              double.parse(lon.text),
            ),
            icon: const Icon(Icons.open_in_new, size: 17),
            label: const Text('Preview on Google Maps'),
          ),
      ],
    ),
    if (message != null) note(message!, size: 13, color: accent),
    gap(12),
    heading('Attendance radius', 16),
    gap(10),
    Wrap(
      spacing: 12,
      runSpacing: 6,
      children: [
        for (final r in [50, 100])
          tagged(
            'radius-$r',
            ChoiceChip(
              label: Text('$r metres'),
              selected: radius == r,
              onSelected: (_) => setState(() => radius = r),
            ),
          ),
      ],
    ),
  ];

  @override
  Widget build(BuildContext context) {
    final label = store
        ? (edit ? 'Edit store' : 'Add store')
        : employee
        ? 'Add employee'
        : operations[op]!.$1;
    final button = store
        ? 'Save store'
        : employee
        ? 'Create employee'
        : label;
    return PopScope(
      canPop: !busy,
      child: Popup(
        showClose: !busy,
        width: store ? 545 : 468,
        child: Form(
          key: form,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Padding(
                padding: const EdgeInsets.only(right: 24),
                child: heading(label, 24),
              ),
              gap(12),
              if (store)
                ...storeFields()
              else if (employee) ...[
                note(
                  'Confirm the employee’s identity and share the temporary password privately.',
                ),
                gap(20),
                field('employee-name', name, 'Full name', 70),
                gap(),
                field(
                  'employee-id',
                  login,
                  'Employee ID',
                  32,
                  hint: 'EMP-102',
                  validator: (s) =>
                      RegExp(r'^[A-Za-z0-9][A-Za-z0-9._-]{2,31}$')
                          .hasMatch(s?.trim() ?? '')
                      ? null
                      : 'Use 3–32 letters, digits, dots, dashes or underscores',
                ),
                gap(),
                assigned(),
              ] else ...[
                note('${widget.person!['name']} · ${widget.person!['login']}'),
                gap(),
                Notice(operations[op]!.$2),
                if (op == 'transfer') ...[gap(), assigned()],
                if (op == 'approve')
                  tagged(
                    'confirmed',
                    CheckboxListTile(
                      contentPadding: EdgeInsets.zero,
                      controlAffinity: ListTileControlAffinity.leading,
                      title: const Text('I verified this employee in person.'),
                      value: confirmed,
                      onChanged: (v) => setState(() => confirmed = v ?? false),
                    ),
                  ),
              ],
              if (auth) ...[
                gap(),
                SecretField(
                  password,
                  'Manager password',
                  id: 'manager-password',
                ),
              ],
              if (error != null) ...[gap(), Notice(error!, error: true)],
              gap(20),
              primary(
                'admin-save',
                button,
                Icons.check,
                finding || op == 'approve' && !confirmed ? null : save,
                busy: busy,
              ),
            ],
          ),
        ),
      ),
    );
  }
}
