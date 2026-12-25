import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shiftpin/app_access.dart';
import 'package:shiftpin/device_native.dart' as phone;
import 'package:shiftpin/domain.dart';
import 'package:shiftpin/phone_channel.dart';
import 'package:shiftpin/transport_native.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  const channel = MethodChannel('com.shiftpin.attendance/secure');
  final messenger =
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;

  late Future<Object?> Function() policy;
  late List<String> calls;
  var mounts = 0;
  var settingsResult = true;

  setUp(() {
    mounts = 0;
    settingsResult = true;
    calls = [];
    policy = () async => true;
    messenger.setMockMethodCallHandler(channel, (call) async {
      calls.add(call.method);
      switch (call.method) {
        case 'access':
          return policy();
        case 'openDeveloperSettings':
          return settingsResult;
        case 'cancel':
          return true;
        default:
          throw PlatformException(code: 'access');
      }
    });
  });

  tearDown(() => messenger.setMockMethodCallHandler(channel, null));

  Widget guarded() => AppAccess(
    child: MaterialApp(
      home: Scaffold(
        body: Builder(
          builder: (context) {
            mounts++;
            return TextButton(
              onPressed: () => showDialog<void>(
                context: context,
                builder: (_) =>
                    const AlertDialog(title: Text('Private report')),
              ),
              child: const Text('Staff workspace'),
            );
          },
        ),
      ),
    ),
  );

  Future<void> unmount(WidgetTester tester) async {
    await tester.pumpWidget(const SizedBox.shrink());
    await tester.pumpAndSettle();
    final count = calls.length;
    await tester.pump(const Duration(seconds: 5));
    expect(calls.length, count);
  }

  final blocked = find.text('Check your phone settings');
  final staff = find.text('Staff workspace');
  final denied = throwsA(
    isA<Failure>().having((e) => e.code, 'code', 'access'),
  );

  testWidgets('Only a verified answer mounts the app, even on retry', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(320, 590);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final reply = Completer<bool>();
    policy = () => reply.future;
    await tester.pumpWidget(guarded());
    expect(mounts, 0);
    expect(calls, ['access']);
    reply.complete(false);
    await tester.pumpAndSettle();
    expect(blocked, findsOneWidget);
    expect(find.text('Open settings'), findsNothing);
    expect(mounts, 0);
    policy = () async => true;
    await tester.ensureVisible(find.text('Check again'));
    await tester.tap(find.text('Check again'));
    await tester.pumpAndSettle();
    expect(staff, findsOneWidget);
    expect(calls, ['access', 'cancel', 'access']);
    await unmount(tester);
  });

  Future<Object?> developerOptionsOn() async =>
      throw PlatformException(code: 'access', details: 'developer_options');

  testWidgets(
    'Settings opens only on request and login waits for a new check',
    (tester) async {
      policy = developerOptionsOn;
      await tester.pumpWidget(guarded());
      await tester.pumpAndSettle();
      final prompt = find.text('Turn off Developer Options to sign in');
      expect(prompt, findsOneWidget);
      expect(find.textContaining('blocked'), findsNothing);
      expect(mounts, 0);
      expect(calls, ['access', 'cancel']);
      await tester.tap(find.text('Check again'));
      await tester.pumpAndSettle();
      expect(prompt, findsOneWidget);
      expect(mounts, 0);
      await tester.tap(find.text('Open settings'));
      await tester.pumpAndSettle();
      expect(calls.last, 'openDeveloperSettings');
      expect(mounts, 0);
      // Opening Settings alone is insufficient. Returning with the switch on
      // leaves the notice intact and still sends no credentials.
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
      await tester.pump();
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
      await tester.pumpAndSettle();
      expect(prompt, findsOneWidget);
      expect(mounts, 0);
      await tester.tap(find.text('Open settings'));
      await tester.pumpAndSettle();
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
      await tester.pump();
      final reply = Completer<bool>();
      policy = () => reply.future;
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
      await tester.pump();
      expect(mounts, 0);
      reply.complete(true);
      await tester.pumpAndSettle();
      expect(staff, findsOneWidget);
      expect(prompt, findsNothing);
      expect(calls.last, 'access');
      await unmount(tester);
    },
  );

  testWidgets(
    'A missing settings shortcut offers manual steps without signing in',
    (tester) async {
      tester.view.physicalSize = const Size(320, 480);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      tester.platformDispatcher.textScaleFactorTestValue = 2;
      addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
      settingsResult = false;
      policy = developerOptionsOn;
      await tester.pumpWidget(guarded());
      await tester.pumpAndSettle();
      await tester.ensureVisible(find.text('Open settings'));
      await tester.tap(find.text('Open settings'));
      await tester.pumpAndSettle();
      expect(find.textContaining('search for'), findsOneWidget);
      expect(mounts, 0);
      expect(tester.takeException(), isNull);
      policy = () async => true;
      await tester.ensureVisible(find.text('Check again'));
      await tester.tap(find.text('Check again'));
      await tester.pumpAndSettle();
      expect(staff, findsOneWidget);
      await unmount(tester);
    },
  );

  testWidgets(
    'Unverified, wrong profile and debug builds have separate guidance',
    (tester) async {
      for (final item in {
        'unverified': 'We can’t verify this setting',
        'profile': 'Use your main profile',
        'release': 'Use the approved app',
        'changed': 'Your phone settings changed',
      }.entries) {
        policy = () async =>
            throw PlatformException(code: 'access', details: item.key);
        await tester.pumpWidget(guarded());
        await tester.pumpAndSettle();
        expect(find.text(item.value), findsOneWidget);
        expect(find.text('Open settings'), findsNothing);
        expect(mounts, 0);
        await unmount(tester);
      }
    },
  );

  testWidgets(
    'Switching on mid-session discards the workspace until a fresh sign-in',
    (tester) async {
      await tester.pumpWidget(guarded());
      await tester.pumpAndSettle();
      final transport = Transport();
      addTearDown(transport.close);
      await tester.tap(staff);
      await tester.pumpAndSettle();
      policy = developerOptionsOn;
      await tester.pump(const Duration(seconds: 3));
      await tester.pumpAndSettle();
      expect(
        find.text('Turn off Developer Options to sign in'),
        findsOneWidget,
      );
      expect(find.text('Private report', skipOffstage: false), findsNothing);
      await expectLater(transport.send('login', {}), denied);
      policy = () async => true;
      await tester.tap(find.text('Check again'));
      await tester.pumpAndSettle();
      expect(staff, findsOneWidget);
      await expectLater(transport.send('login', {}), denied);
      await unmount(tester);
    },
  );

  testWidgets('iPhone guidance never points to Android settings', (
    tester,
  ) async {
    debugDefaultTargetPlatformOverride = TargetPlatform.iOS;
    try {
      policy = developerOptionsOn;
      await tester.pumpWidget(guarded());
      await tester.pumpAndSettle();
      expect(find.text('Check your iPhone'), findsOneWidget);
      expect(find.text('Open settings'), findsNothing);
      expect(find.textContaining('Developer Options'), findsNothing);
      await unmount(tester);
    } finally {
      debugDefaultTargetPlatformOverride = null;
    }
  });

  testWidgets('The timeout cannot be undone by a late positive result', (
    tester,
  ) async {
    final lateReply = Completer<bool>();
    policy = () => lateReply.future;
    await tester.pumpWidget(guarded());
    await tester.pump(const Duration(seconds: 4));
    await tester.pumpAndSettle();
    expect(blocked, findsOneWidget);
    lateReply.complete(true);
    await tester.pumpAndSettle();
    expect(mounts, 0);
    await unmount(tester);
  });

  testWidgets(
    'Missing permission service fails closed without starting the app',
    (tester) async {
      messenger.setMockMethodCallHandler(channel, null);
      await tester.pumpWidget(guarded());
      await tester.pumpAndSettle();
      expect(blocked, findsOneWidget);
      expect(mounts, 0);
      await unmount(tester);
    },
  );

  testWidgets('Revocation removes private dialogs and retry starts fresh', (
    tester,
  ) async {
    await tester.pumpWidget(guarded());
    await tester.pumpAndSettle();
    await tester.tap(staff);
    await tester.pumpAndSettle();
    expect(find.text('Private report'), findsOneWidget);
    policy = () async => false;
    await tester.pump(const Duration(seconds: 3));
    await tester.pumpAndSettle();
    expect(blocked, findsOneWidget);
    expect(find.text('Private report', skipOffstage: false), findsNothing);
    expect(find.text('Staff workspace', skipOffstage: false), findsNothing);
    expect(calls.last, 'cancel');
    policy = () async => true;
    await tester.tap(find.text('Check again'));
    await tester.pumpAndSettle();
    expect(staff, findsOneWidget);
    expect(find.text('Private report'), findsNothing);
    await unmount(tester);
  });

  testWidgets(
    'On return a fresh check shields content, then restores or locks it',
    (tester) async {
      await tester.pumpWidget(guarded());
      await tester.pumpAndSettle();
      await tester.tap(staff);
      await tester.pumpAndSettle();
      final reply = Completer<bool>();
      policy = () => reply.future;
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
      await tester.pump();
      expect(find.text('Private report'), findsNothing);
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
      await tester.pump();
      expect(find.text('Private report'), findsNothing);
      reply.complete(true);
      await tester.pumpAndSettle();
      expect(find.text('Private report'), findsOneWidget);
      policy = () async => throw PlatformException(code: 'access');
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
      await tester.pumpAndSettle();
      expect(blocked, findsOneWidget);
      expect(find.text('Private report', skipOffstage: false), findsNothing);
      await unmount(tester);
    },
  );

  testWidgets('An API denial invalidates every request on the old transport', (
    tester,
  ) async {
    await tester.pumpWidget(guarded());
    await tester.pumpAndSettle();
    final transport = Transport();
    addTearDown(transport.close);
    policy = () async => false;
    await expectLater(transport.send('state', null), denied);
    await tester.pumpAndSettle();
    expect(blocked, findsOneWidget);
    policy = () async => true;
    await tester.tap(find.text('Check again'));
    await tester.pumpAndSettle();
    expect(staff, findsOneWidget);
    await expectLater(transport.send('report', null), denied);
    await expectLater(transport.send('login', {}), denied);
    await expectLater(transport.events(), emitsInOrder(['error', emitsDone]));
    await unmount(tester);
  });

  testWidgets(
    'A denial from a protected native operation locks the app immediately',
    (tester) async {
      await tester.pumpWidget(guarded());
      await tester.pumpAndSettle();
      await expectLater(phone.locate(), denied);
      await tester.pumpAndSettle();
      expect(blocked, findsOneWidget);
      expect(calls, ['access', 'locate', 'cancel']);
      await unmount(tester);
    },
  );

  testWidgets(
    'Native capture notification closes access while a successful check is pending',
    (tester) async {
      await tester.pumpWidget(guarded());
      await tester.pumpAndSettle();
      final reply = Completer<bool>();
      policy = () => reply.future;
      await tester.pump(const Duration(seconds: 3));
      await messenger.handlePlatformMessage(
        channel.name,
        channel.codec.encodeMethodCall(const MethodCall('accessDenied')),
        null,
      );
      reply.complete(true);
      await tester.pumpAndSettle();
      expect(blocked, findsOneWidget);
      expect(staff, findsNothing);
      await unmount(tester);
    },
  );

  test('Absent, malformed and error replies never authorize traffic', () async {
    for (final bad in [null, 1, 'yes', false]) {
      policy = () async => bad;
      await expectLater(checkAccess(), denied);
    }
    policy = () async => throw PlatformException(code: 'unknown');
    await expectLater(checkAccess(), denied);
  });
}
