import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shiftpin/api.dart';
import 'package:shiftpin/capture.dart';
import 'package:shiftpin/domain.dart';
import 'package:shiftpin/main.dart';
import 'package:shiftpin/style.dart';

const store = {'name': 'South', 'lat': 17.420, 'lon': 78.399, 'radius': 50};
const approval = {
  'token': 'only-this-test',
  'nonce': 'n',
  'account': 2,
  'phase': 'start',
  'after': 5,
  'action': 'in',
};
const channel = MethodChannel('com.shiftpin.attendance/secure');

class Replies extends Api {
  final calls = <String>[];
  Json done = {'complete': true, 'at': 500, 'action': 'in', 'distance': 2};
  Completer<Json>? intent;
  @override
  Future<Json> call(String path, [Json? body]) async {
    calls.add(path);
    if (path == 'managed/intent') {
      return intent?.future ?? Future.value(approval);
    }
    if (path == 'managed/open') {
      return {
        'stream': {'session': 'live'},
      };
    }
    if (path == 'managed/result') return {...approval, 'phase': 'finish'};
    if (path == 'managed/finish') return done;
    if (path == 'cancel') return {};
    throw StateError(path);
  }
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  setUpAll(initializeStoreFormats);
  late Replies replies;
  late List<String> phoneCalls;
  Completer<Json>? holdProof;
  final messenger =
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
  setUp(() {
    phoneCalls = [];
    replies = Replies();
    holdProof = null;
    messenger.setMockMethodCallHandler(channel, (call) async {
      phoneCalls.add(call.method);
      if (call.method == 'proof') {
        if (holdProof != null) return holdProof!.future;
        return {'payload': 'sample'};
      }
      return true;
    });
  });
  tearDown(() {
    replies.close();
    messenger.setMockMethodCallHandler(channel, null);
  });
  Future<void> open(WidgetTester t, {String action = 'in'}) async {
    t.view.physicalSize = const Size(390, 844);
    t.view.devicePixelRatio = 1;
    addTearDown(t.view.resetPhysicalSize);
    addTearDown(t.view.resetDevicePixelRatio);
    await t.pumpWidget(
      MaterialApp(
        theme: appTheme(),
        home: Scaffold(
          body: Builder(
            builder: (ctx) => TextButton(
              onPressed: () => showDialog<void>(
                context: ctx,
                barrierDismissible: false,
                builder: (_) => CaptureDialog(
                  api: replies,
                  clock: StoreClock('Asia/Kolkata', 500),
                  position: null,
                  state: {
                    'store': store,
                    'attendance': 'managed',
                    'next': action,
                  },
                ),
              ),
              child: const Text('Open'),
            ),
          ),
        ),
      ),
    );
    await t.tap(find.text('Open'));
    await t.pumpAndSettle();
    await t.ensureVisible(find.byType(CheckboxListTile));
    await t.tap(find.byType(CheckboxListTile));
    await t.pumpAndSettle();
    await t.ensureVisible(find.text('Check location'));
    await t.tap(find.text('Check location'));
    await t.pump();
    await t.pump(const Duration(milliseconds: 400));
  }

  testWidgets('An approval code is required before the first location check', (
    t,
  ) async {
    await open(t, action: 'enroll');
    expect(find.textContaining('Enter the 8-digit code'), findsOneWidget);
    expect(replies.calls, isEmpty);
    expect(phoneCalls, isEmpty);
  });
  testWidgets(
    'Phone, first location, video and final location precede confirmation',
    (t) async {
      await open(t);
      expect(find.text('Checked in'), findsOneWidget);
      expect(phoneCalls, ['device', 'proof', 'liveness', 'proof', 'cancel']);
      expect(replies.calls, [
        'managed/intent',
        'managed/open',
        'managed/result',
        'managed/finish',
      ]);
    },
  );
  for (final (label, reply) in <(String, Json)>[
    ('an incomplete receipt', {'complete': false}),
    (
      'a receipt for another action',
      {'complete': true, 'action': 'out', 'at': 500, 'distance': 2},
    ),
    (
      'a receipt with no timestamp',
      {'complete': true, 'action': 'in', 'distance': 2},
    ),
  ]) {
    testWidgets('Allow recovery from $label without claiming success', (
      t,
    ) async {
      replies.done = reply;
      await open(t);
      expect(find.text('Check your connection'), findsOneWidget);
      expect(find.text('Checked in'), findsNothing);
      expect(replies.calls.last, 'cancel');
      await t.tap(find.text('Close').last);
      await t.pumpAndSettle();
      expect(find.byType(CaptureDialog), findsNothing);
    });
  }
  testWidgets(
    'Hiding while locating cancels the request and prevents camera use',
    (t) async {
      holdProof = Completer<Json>();
      await open(t);
      expect(find.text('Checking location'), findsOneWidget);
      t.binding.handleAppLifecycleStateChanged(AppLifecycleState.hidden);
      t.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
      holdProof!.complete({'payload': 'late'});
      await t.pumpAndSettle();
      expect(phoneCalls, isNot(contains('liveness')));
      expect(replies.calls, ['managed/intent', 'cancel']);
    },
  );
  testWidgets(
    'Closing before the server challenge arrives cancels the late response',
    (t) async {
      replies.intent = Completer<Json>();
      await open(t);
      await t.tap(find.text('Cancel'));
      await t.pumpAndSettle();
      replies.intent!.complete(approval);
      await t.pumpAndSettle();
      expect(replies.calls, ['managed/intent', 'cancel']);
      expect(phoneCalls, isNot(contains('proof')));
    },
  );
}
