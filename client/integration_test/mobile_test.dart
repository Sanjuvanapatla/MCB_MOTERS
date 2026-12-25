// Run against the separate, disposable laptop server via adb reverse.
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';
import 'package:shiftpin/device_native.dart' as phone;
import 'package:shiftpin/domain.dart';
import 'package:shiftpin/main.dart' as application;
import 'package:shiftpin/transport_native.dart' show server;

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();

  const channel = MethodChannel('com.shiftpin.attendance/secure');
  final messenger =
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;

  testWidgets('A debug phone cannot pass the real device policy', (
    tester,
  ) async {
    expect(kDebugMode, isTrue);
    for (final operation in [
      phone.checkDevice,
      phone.locate,
      () => phone.previewPin(0, 0),
      () => phone.downloadCsv(Uint8List(0), '2026-01-01'),
      () => phone.liveness({}, {}),
    ]) {
      await expectLater(
        operation(),
        throwsA(isA<Failure>().having((e) => e.code, 'code', 'access')),
      );
    }
    await application.main();
    await tester.pump(const Duration(milliseconds: 650));
    await tester.pumpAndSettle();
    expect(find.text('Use the approved app'), findsOneWidget);
    expect(
      find.byType(application.Workspace, skipOffstage: false),
      findsNothing,
    );
    await tester.tap(find.text('Check again'));
    await tester.pumpAndSettle();
    expect(find.text('Use the approved app'), findsOneWidget);
    expect(
      find.byType(application.Workspace, skipOffstage: false),
      findsNothing,
    );
    await tester.pumpWidget(const SizedBox.shrink());
    await tester.pumpAndSettle();
  });

  testWidgets(
    'Employee, geofence rejection, manager and live status on a phone',
    (tester) async {
      expect(Uri.parse(server).host, '127.0.0.1');
      expect(trialBuild, isTrue);
      // Only this disposable integration test supplies a compliant policy.
      var allowed = true;
      messenger.setMockMethodCallHandler(channel, (call) async {
        if (call.method == 'access') return allowed;
        if (call.method == 'cancel') return true;
        throw StateError('Unexpected service call in this browser-trial test');
      });
      addTearDown(() => messenger.setMockMethodCallHandler(channel, null));
      await application.main();
      Future<void> waitFor(Finder finder) async {
        final limit = DateTime.now().add(const Duration(seconds: 24));
        while (finder.evaluate().isEmpty && DateTime.now().isBefore(limit)) {
          await tester.pump(const Duration(milliseconds: 150));
        }
        expect(finder, findsWidgets);
        await tester.pumpAndSettle();
      }

      Future<void> tap(Finder finder) async {
        final item = finder.first;
        await waitFor(item);
        await tester.ensureVisible(item);
        await tester.pumpAndSettle();
        await tester.tap(item);
        await tester.pump(const Duration(milliseconds: 400));
      }

      await waitFor(find.text('Set up my face'));
      expect(find.text('Jubilee Hills'), findsOneWidget);
      await tap(find.text('Outside · 150 m'));
      await tap(find.text('Set up my face'));
      await tap(find.text('I agree to face verification for my attendance.'));
      await tap(find.text('Check location'));
      await waitFor(find.text('Outside the store radius'));
      expect(find.textContaining('150.0 m'), findsOneWidget);
      await tap(find.text('Close'));
      await tap(find.text('History'));
      await waitFor(find.text('Shift history'));
      await tap(find.text('Manager'));
      await waitFor(find.text('Store overview'));
      await waitFor(find.text('Live'));
      await tap(find.text('Team'));
      await waitFor(find.text('Add employee'));
      await tap(find.text('Stores'));
      await waitFor(find.text('Add store'));
      await tap(find.text('Reports'));
      await waitFor(find.text('Download CSV'));
      await tap(find.text('Employee'));
      await waitFor(find.text('Set up my face'));
      allowed = false;
      await waitFor(find.text('Check your phone settings'));
      expect(
        find.byType(application.Workspace, skipOffstage: false),
        findsNothing,
      );
      await tester.pumpWidget(const SizedBox.shrink());
      await tester.pumpAndSettle();
    },
  );
}
