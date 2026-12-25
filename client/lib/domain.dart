import 'dart:convert';
import 'dart:math' as math;

import 'package:intl/intl.dart';
import 'package:timezone/timezone.dart' as tz;

const trialBuild = bool.fromEnvironment('SHIFTPIN_TRIAL');

typedef Json = Map<String, dynamic>;

class Failure implements Exception {
  final String code;
  final String message;
  const Failure(this.code, this.message);

  @override
  String toString() => message;
}

String reason(Object error) => error is Failure
    ? error.message
    : 'Could not finish this step. Check your connection and try again.';

List<Json> rows(dynamic value) => ((value as List?) ?? const []).cast<Json>();

String initials(String name) => name
    .trim()
    .split(RegExp(r'\s+'))
    .where((s) => s.isNotEmpty)
    .take(2)
    .map((s) => String.fromCharCode(s.runes.first))
    .join()
    .toUpperCase();

String durationLabel(int milliseconds) {
  final minutes = milliseconds ~/ 60000;
  if (minutes < 1) return 'Under 1 min';
  if (minutes < 60) return '$minutes min';
  return '${minutes ~/ 60}h ${(minutes % 60).toString().padLeft(2, '0')}m';
}

class StoreClock {
  final tz.Location zone;
  final int _offset;
  StoreClock(String name, int now)
    : zone = tz.getLocation(name),
      _offset = now - DateTime.now().millisecondsSinceEpoch;
  int get now => DateTime.now().millisecondsSinceEpoch + _offset;
  tz.TZDateTime at(int ms) =>
      tz.TZDateTime.fromMillisecondsSinceEpoch(zone, ms);
  String format(int ms, String pattern) =>
      DateFormat(pattern, 'en').format(at(ms));
  String day(int ms) => format(ms, 'yyyy-MM-dd');
  String time(int ms) => format(ms, 'h:mm a');
  String date(int ms) => format(ms, 'd MMM yyyy');
  String get today => day(now);
}

enum TestPosition {
  inside('Inside · 8 m', 'Simulated location · Real webcam'),
  outside('Outside · 150 m', 'Simulated location · Camera stays off'),
  weak('Weak GPS', 'Simulated accuracy ±85 m · Camera stays off'),
  device('Use device', 'Device location · Real webcam');

  const TestPosition(this.label, this.notice);
  final String label;
  final String notice;
}

Json simulatedFix(Json store, TestPosition mode, int ms) {
  if (mode == TestPosition.device) throw StateError('Choose a test position.');
  final meters = mode == TestPosition.outside ? 150 : 8;
  final delta = meters * 180 / (math.pi * 6371008.8);
  final lat = store['lat'] as num;
  return {
    'lat': lat + (lat >= 0 ? -delta : delta),
    'lon': store['lon'],
    'accuracy': mode == TestPosition.weak ? 85 : 3,
    'measured_at': ms,
  };
}

double meters(Json a, Json b) {
  const rad = math.pi / 180;
  final dy = (a['lat'] - b['lat']) * rad;
  final dx = (a['lon'] - b['lon']) * rad;
  final h =
      math.pow(math.sin(dy / 2), 2) +
      math.cos(a['lat'] * rad) *
          math.cos(b['lat'] * rad) *
          math.pow(math.sin(dx / 2), 2);
  return 12742017.6 * math.asin(math.sqrt(h.clamp(0, 1)));
}

void validateReading(Json fix, Json store, int now, {bool strict = false}) {
  final d = meters(fix, store);
  final radius = store['radius'] as int;
  final accuracy = fix['accuracy'] as num;
  final age = now - (fix['measured_at'] as int);
  if (!d.isFinite ||
      !accuracy.isFinite ||
      accuracy <= 0 ||
      fix['mock'] == true ||
      age > 15000 ||
      age < -5000) {
    throw const Failure(
      'stale',
      'A fresh, precise location is required. Turn on automatic time and retry.',
    );
  }
  if (d > radius) {
    throw Failure(
      'outside',
      'You’re ${d.toStringAsFixed(1)} m from the store. Move inside the $radius m radius and try again.',
    );
  }
  if (accuracy > (strict ? 20 : math.min(35, radius / 2)) ||
      d + accuracy * (strict ? 2 : 1) > radius) {
    throw Failure(
      'uncertain',
      'Location accuracy is ±${accuracy.ceil()} m. Move closer to the store and retry.',
    );
  }
}

(double, double)? coordinatePair(String text) {
  final parts = text.trim().split(RegExp(r'\s*,\s*'));
  if (parts.length != 2) return null;
  final lat = double.tryParse(parts.first);
  final lon = double.tryParse(parts.last);
  if (lat == null ||
      lon == null ||
      !lat.isFinite ||
      !lon.isFinite ||
      lat.abs() > 90 ||
      lon.abs() > 180) {
    return null;
  }
  return (lat, lon);
}

Json decodeResponse(int status, String raw) {
  Json response;
  try {
    response = jsonDecode(raw) as Json;
  } catch (_) {
    throw const Failure(
      'network',
      'The server did not return a valid response. Refresh and try again.',
    );
  }
  if (status >= 200 && status < 300) return response;
  throw Failure(
    response['code'] ?? 'error',
    response['message'] ?? 'Check your details and try again.',
  );
}
