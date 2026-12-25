import 'dart:io';

import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart';

import 'domain.dart';
import 'phone_channel.dart';

export 'phone_channel.dart' show stopCheck;

String get phonePlatform => Platform.isAndroid
    ? 'android'
    : Platform.isIOS
    ? 'ios'
    : 'desktop';

Future<Json> locate() async =>
    Map<String, dynamic>.from(await invoke<Map>('locate'));
Future<void> downloadCsv(Uint8List bytes, String date) async {
  await invoke<bool>('report', {'bytes': bytes, 'name': 'shifts-$date.csv'});
}

Future<void> previewPin(double lat, double lon) async {
  await invoke<bool>('map', {'lat': lat, 'lon': lon});
}

Future<void> checkDevice() async {
  await invoke<bool>('device');
}

Future<Json> phoneProof(Json challenge, Json store) async {
  final proof = await invoke<Map>('proof', {
    'phase': challenge['phase'],
    'account': challenge['account'],
    'nonce': challenge['nonce'],
    'after': challenge['after'],
    'action': challenge['action'],
    'lat': store['lat'],
    'lon': store['lon'],
    'radius': store['radius'],
  });
  return {...Map<String, dynamic>.from(proof), 'token': challenge['token']};
}

Future<void> liveness(Json stream, Json store) async {
  await invoke<bool>('liveness', {
    ...stream,
    'lat': store['lat'],
    'lon': store['lon'],
    'radius': store['radius'],
  });
}

void endTest() {}

class TrialCamera {
  Future<void> open() async => throw const Failure(
    'trial',
    'Open the laptop test in a browser to use its webcam.',
  );
  Widget preview() => const SizedBox.shrink();
  Future<String> frame() async =>
      throw const Failure('trial', 'A browser is required.');
  void close() {}
}

Stream<Json> watchLocation() => const Stream.empty();
