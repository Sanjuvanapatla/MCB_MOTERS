// This target is compiled only by python -m tests.mobile on a disposable emulator.
import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';
import 'package:shiftpin/domain.dart';
import 'package:shiftpin/main.dart' as app;
import 'package:shiftpin/transport_native.dart' show server;

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();

  testWidgets('Managed employee and the local HTTPS service complete one shift', (
    tester,
  ) async {
    expect(kDebugMode, isTrue);
    expect(trialBuild, isFalse);
    expect(Uri.parse(server).scheme, 'https');
    expect(Uri.parse(server).host, '127.0.0.1');
    const cert = String.fromEnvironment('TEST_PUBLIC_CERT');
    const marker = String.fromEnvironment('TEST_PHONE');
    const password = String.fromEnvironment('TEST_PASSWORD');
    const code = String.fromEnvironment('TEST_CODE');
    expect(code, hasLength(8));
    expect(marker, hasLength(43));
    SecurityContext.defaultContext.setTrustedCertificatesBytes(
      base64Decode(cert),
    );
    const channel = MethodChannel('com.shiftpin.attendance/secure');
    final messenger =
        TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
    bool outside = true, restricted = true;
    var cameraRequests = 0;
    messenger.setMockMethodCallHandler(channel, (call) async {
      if (call.method == 'access') {
        if (!restricted) {
          throw PlatformException(code: 'access', details: 'developer_options');
        }
        return true;
      }
      debugPrint('Test phone received ${call.method}');
      if (call.method == 'cancel' || call.method == 'device') return true;
      final args = Map<String, dynamic>.from(call.arguments as Map);
      if (args['radius'] != 50) throw StateError('Wrong store boundary');
      if (call.method == 'liveness') {
        if (outside || (args['session'] as String).isEmpty) {
          throw StateError(
            'Stream started without a valid session or location',
          );
        }
        cameraRequests++;
        return true;
      }
      if (call.method != 'proof') throw StateError('Unexpected phone request');
      final after = args['after'] as int;
      final content = {
        'domain': 'shiftpin.attendance.v1',
        'nonce': args['nonce'],
        'action': args['action'],
        'phase': args['phase'],
        'platform': 'android',
        'key': marker,
        'physical_device': true,
        'debugged': false,
        'policy_restricted': true,
        'readings': [
          for (final offset in [1, 551])
            {
              'lat': (args['lat'] as num) + (outside ? 0.002 : 0.00005),
              'lon': args['lon'],
              'accuracy': 4.0,
              'measured_at': after + offset,
              'mock': false,
            },
        ],
      };
      return {
        'signature': marker,
        'integrity': marker,
        'payload': jsonEncode(content),
      };
    });
    addTearDown(() => messenger.setMockMethodCallHandler(channel, null));
    await app.main();

    Future<void> waitFor(String label) async {
      final end = DateTime.now().add(const Duration(seconds: 15));
      while (find.text(label).evaluate().isEmpty &&
          DateTime.now().isBefore(end)) {
        await tester.pump(const Duration(milliseconds: 150));
      }
      if (find.text(label).evaluate().isEmpty) {
        final messages = tester
            .widgetList<Text>(find.byType(Text))
            .map((text) => text.data)
            .whereType<String>()
            .where((text) => !text.contains(code) && !text.contains(password))
            .take(45);
        fail(
          'Expected $label. Text on the disposable screen: ${messages.join(" | ")}',
        );
      }
      await tester.pump(const Duration(milliseconds: 450));
    }

    Future<void> press(String label) async {
      await waitFor(label);
      final target = find.text(label).first;
      await tester.ensureVisible(target);
      await tester.pumpAndSettle();
      await tester.tap(target);
      await tester.pump(const Duration(milliseconds: 350));
    }

    Future<void> signIn() async {
      await waitFor('Sign in');
      await tester.enterText(find.byType(EditableText).first, 'EMP1');
      await tester.enterText(find.byType(EditableText).last, password);
      await press('Sign in');
    }

    await signIn();
    Future<void> attempt(
      String action,
      String expected, {
      bool success = false,
    }) async {
      await press(action);
      await press('I agree to face verification for my attendance.');
      if (action == 'Set up my face') {
        await tester.enterText(find.byType(EditableText).last, code);
        await tester.pump();
        expect(
          tester
              .widget<EditableText>(find.byType(EditableText).last)
              .controller
              .text
              .length,
          8,
        );
        FocusManager.instance.primaryFocus?.unfocus();
        await tester.pumpAndSettle();
      }
      await press('Check location');
      await waitFor(expected);
      await press(success ? 'Done' : 'Close');
    }

    await waitFor('Set up my face');
    // Let any idle API connections expire before opening a new request.
    await tester.pump(const Duration(seconds: 6));
    await attempt('Set up my face', 'Outside the store radius');
    expect(cameraRequests, 0);
    outside = false;
    await attempt('Set up my face', 'Face setup complete', success: true);
    await attempt('Check in', 'Live face required');
    await attempt('Check in', 'Face didn’t match');
    await attempt('Check in', 'Checked in', success: true);
    await attempt('Check out', 'Checked out', success: true);
    await waitFor('Check in');
    expect(cameraRequests, 5);
    await press('History');
    await waitFor('Shift history');
    // Revocation must remove the authenticated workspace and its cookie.
    restricted = false;
    await waitFor('Turn off Developer Options to sign in');
    expect(find.text('Open settings'), findsOneWidget);
    await press('Check again');
    await waitFor('Turn off Developer Options to sign in');
    expect(find.byType(EditableText, skipOffstage: false), findsNothing);
    expect(find.byType(app.Workspace, skipOffstage: false), findsNothing);
    restricted = true;
    await press('Check again');
    await waitFor('Sign in');
    expect(find.text('Shift history', skipOffstage: false), findsNothing);
    expect(find.text('EMP1', skipOffstage: false), findsNothing);
    // The notice pauses sign-in without disabling the account or resetting the face.
    await signIn();
    await waitFor('Check in');
    expect(cameraRequests, 5);
    await press('History');
    await waitFor('Shift history');
    await tester.pumpWidget(const SizedBox.shrink());
    await tester.pumpAndSettle();
  });
}
