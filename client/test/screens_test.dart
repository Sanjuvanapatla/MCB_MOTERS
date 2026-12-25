import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shiftpin/admin_forms.dart';
import 'package:shiftpin/api.dart';
import 'package:shiftpin/domain.dart';
import 'package:shiftpin/employee.dart';
import 'package:shiftpin/main.dart';
import 'package:shiftpin/manager.dart';
import 'package:shiftpin/style.dart';

const sampleStore = {
  'id': 7,
  'name': 'Jubilee Hills',
  'address': 'Road No. 36, Hyderabad',
  'radius': 50,
  'lat': 17.43065,
  'lon': 78.40852,
};
const sampleUser = {
  'id': 17,
  'name': 'Ananya Rao',
  'login': 'EMP-25',
  'role': 'employee',
  'store_id': 7,
  'enabled': 1,
  'enrolled_at': null,
  'on_since': null,
  'temp_until': null,
};
const data = {
  'mode': 'production',
  'attendance': 'managed',
  'platforms': ['android', 'ios'],
  'timezone': 'Asia/Kolkata',
  'user': sampleUser,
  'store': sampleStore,
  'next': 'enroll',
  'shifts': [],
  'stores': [sampleStore],
  'team': [sampleUser],
  'events': [],
};

void main() {
  setUpAll(initializeStoreFormats);
  late Api api;
  late StoreClock clock;
  setUp(() {
    api = Api();
    clock = StoreClock(
      'Asia/Kolkata',
      DateTime.utc(2026, 12, 25, 18, 0).millisecondsSinceEpoch,
    );
  });
  tearDown(() => api.close());

  Widget employee({int page = 0, Json state = data}) => EmployeePage(
    state: state,
    page: page,
    api: api,
    clock: clock,
    position: null,
    logout: () {},
    change: () {},
    reload: () async {},
    navigate: (_) {},
  );
  Widget manager(int page) => ManagerPage(
    state: data,
    page: page,
    api: api,
    clock: clock,
    live: true,
    reload: () async {},
    navigate: (_) {},
  );

  Future<void> mount(
    WidgetTester t,
    Widget child, {
    double width = 390,
    double scale = 1.0,
    bool scroll = true,
  }) async {
    t.view.devicePixelRatio = 1;
    t.view.physicalSize = Size(width, 800);
    addTearDown(t.view.resetPhysicalSize);
    addTearDown(t.view.resetDevicePixelRatio);
    await t.pumpWidget(
      MaterialApp(
        theme: appTheme(),
        home: Scaffold(
          body: Builder(
            builder: (c) => MediaQuery(
              data: MediaQuery.of(c)
                  .copyWith(textScaler: TextScaler.linear(scale)),
              child: scroll
                  ? SingleChildScrollView(
                      padding: const EdgeInsets.all(16),
                      child: child,
                    )
                  : child,
            ),
          ),
        ),
      ),
    );
    await t.pumpAndSettle();
  }

  testWidgets(
    'First screen renders for an Indian store and rejects an unsupported device',
    (t) async {
      await mount(t, employee());
      expect(find.text('Hello, Ananya'), findsOneWidget);
      expect(find.text('Set up face verification'), findsOneWidget);
      expect(find.textContaining('11:30 PM'), findsOneWidget);
      expect(find.text('50 m radius'), findsOneWidget);
      expect(find.text('Set up my face'), findsNothing);
      expect(
        find.textContaining('has not enabled verification'),
        findsOneWidget,
      );
      await mount(t, employee(state: {...data, 'platforms': []}));
      expect(
        find.textContaining('Phone verification is not configured'),
        findsOneWidget,
      );
      expect(find.text('Check in'), findsNothing);
    },
  );
  for (final (w, scale) in [
    (320.0, 1.0),
    (320.0, 2.0),
    (360.0, 1.5),
    (820.0, 1.0),
    (1366.0, 1.0),
  ]) {
    testWidgets(
      'Employee and manager layouts $w logical pixels at $scale text scale',
      (t) async {
        for (final screen in [
          employee(),
          employee(page: 1),
          employee(page: 2),
          manager(0),
          manager(1),
          manager(2),
        ]) {
          await mount(t, screen, width: w, scale: scale);
        }
        await mount(
          t,
          Login(demo: true, onLogin: (_, _) async {}),
          width: w,
          scale: scale,
          scroll: false,
        );
        expect(find.text('Welcome back'), findsOneWidget);
      },
    );
  }
  testWidgets(
    'Pasted coordinate pair fills both inputs with zero and a negative sign',
    (t) async {
      await mount(
        t,
        AdminForm(api: api, action: 'store', state: data, person: null),
        scroll: false,
      );
      final fields = find.byType(TextFormField);
      expect(fields, findsNWidgets(5));
      await t.enterText(fields.at(2), '0, -73.9898');
      await t.pumpAndSettle();
      final lat = t.widget<TextFormField>(fields.at(3)).controller!.text;
      final lon = t.widget<TextFormField>(fields.at(4)).controller!.text;
      expect(double.parse(lat), 0);
      expect(double.parse(lon), -73.9898);
      expect(find.textContaining('Coordinates copied'), findsOneWidget);
    },
  );
  testWidgets('A blank login stays on the form and never reaches the server', (
    t,
  ) async {
    var submitted = false;
    await mount(
      t,
      Login(
        demo: false,
        onLogin: (_, _) async {
          submitted = true;
        },
      ),
      scroll: false,
    );
    expect(find.text('Local demo'), findsNothing);
    await t.tap(find.text('Sign in'));
    await t.pumpAndSettle();
    expect(submitted, isFalse);
    expect(find.text('Enter your employee ID'), findsOneWidget);
  });
}
