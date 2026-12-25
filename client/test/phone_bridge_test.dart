import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shiftpin/device_native.dart';
import 'package:shiftpin/domain.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  const channel = MethodChannel('com.shiftpin.attendance/secure');
  final messenger =
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
  tearDown(() => messenger.setMockMethodCallHandler(channel, null));

  test('Challenge stays bound to its token and signed bytes', () async {
    const store = {
      'lat': 17.43065,
      'lon': 78.40852,
      'radius': 50,
      'name': 'Store',
    };
    const challenge = {
      'account': 5,
      'phase': 'finish',
      'after': 123,
      'action': 'in',
      'nonce': 'abc',
      'token': 'private',
    };
    messenger.setMockMethodCallHandler(channel, (call) async {
      expect(call.method, 'proof');
      expect(call.arguments, {
        'account': 5,
        'phase': 'finish',
        'after': 123,
        'action': 'in',
        'nonce': 'abc',
        'lat': 17.43065,
        'lon': 78.40852,
        'radius': 50,
      });
      return {
        'payload': '{ "signed": true }',
        'signature': 'example',
        'integrity': 'sample',
      };
    });
    final proof = await phoneProof(challenge, store);
    expect(proof['token'], 'private');
    expect(proof['payload'], '{ "signed": true }');
  });

  test('A policy denial never falls back to an ordinary selfie', () async {
    final calls = <String>[];
    messenger.setMockMethodCallHandler(channel, (call) async {
      calls.add(call.method);
      throw PlatformException(
        code: 'device',
        message: 'Assigned phone required',
      );
    });
    await expectLater(
      checkDevice(),
      throwsA(isA<Failure>().having((e) => e.code, 'code', 'device')),
    );
    expect(calls, ['device']);
    await stopCheck();
    expect(calls, ['device', 'cancel']);
  });

  test('An absent platform service blocks protected operations', () async {
    await expectLater(
      checkDevice(),
      throwsA(isA<Failure>().having((e) => e.code, 'code', 'device')),
    );
    await expectLater(TrialCamera().open(), throwsA(isA<Failure>()));
  });
}
