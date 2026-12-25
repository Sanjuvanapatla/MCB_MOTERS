import 'package:flutter_test/flutter_test.dart';
import 'package:intl/date_symbol_data_local.dart';
import 'package:shiftpin/domain.dart';
import 'package:timezone/data/latest.dart' as zones;

void main() {
  setUpAll(() async {
    zones.initializeTimeZones();
    await initializeDateFormatting('en');
  });
  test(
    'The store clock crosses local midnight independent of the host zone',
    () {
      final stamp = DateTime.utc(2026, 12, 25, 18, 29).millisecondsSinceEpoch;
      final clock = StoreClock('Asia/Kolkata', stamp);
      expect(clock.day(stamp), '2026-12-25');
      expect(clock.day(stamp + 60000), '2026-12-26');
      expect(clock.time(stamp), '11:59 PM');
      expect(clock.date(stamp), '25 Dec 2026');
      final us = StoreClock('America/New_York', stamp);
      expect(us.time(stamp), '1:29 PM');
    },
  );

  test('Map coordinates accept decimal pairs and preserve signs and zero', () {
    expect(coordinatePair(' 17.43065, 78.40852 '), (17.43065, 78.40852));
    expect(coordinatePair(' -90, +180'), (-90.0, 180.0));
    expect(coordinatePair('0,0'), (0.0, 0.0));
    for (final input in [
      '90.1,80',
      '90,181',
      'NaN,0',
      '0,Infinity',
      '1,2,3',
      'http://invalid',
      '17 23',
      '',
    ]) {
      expect(coordinatePair(input), isNull, reason: input);
    }
  });
  test('Browser and managed readings use distinct uncertainty margins', () {
    const now = 100000;
    const store = {'lat': 17.43065, 'lon': 78.40852, 'radius': 50};
    final inside = simulatedFix(store, TestPosition.inside, now);
    expect(meters(store, inside), closeTo(8, .001));
    validateReading(inside, store, now, strict: true);
    void rejected(Json reading, String code, {bool strict = false}) {
      expect(
        () => validateReading(reading, store, now, strict: strict),
        throwsA(isA<Failure>().having((e) => e.code, 'reason', code)),
      );
    }

    rejected(simulatedFix(store, TestPosition.outside, now), 'outside');
    rejected(simulatedFix(store, TestPosition.weak, now), 'uncertain');
    rejected({...inside, 'mock': true}, 'stale');
    rejected({...inside, 'accuracy': 0}, 'stale');
    rejected({...inside, 'accuracy': double.nan}, 'stale');
    rejected({...inside, 'measured_at': now + 5001}, 'stale');
    rejected({...inside, 'measured_at': now - 15001}, 'stale');
    final uncertain = {...inside, 'accuracy': 23};
    validateReading(uncertain, store, now);
    rejected(uncertain, 'uncertain', strict: true);
    final nearEdge = {...inside, 'lat': 17.43095, 'accuracy': 10};
    validateReading(nearEdge, store, now);
    rejected(nearEdge, 'uncertain', strict: true);
    expect(
      () => simulatedFix(store, TestPosition.device, now),
      throwsStateError,
    );
  });
  test('The short route across the date line is used', () {
    expect(
      meters({'lat': 0, 'lon': 179.9999}, {'lat': 0, 'lon': -179.9999}),
      closeTo(22.24, .01),
    );
  });
  test('Client surfaces safe errors and short shift durations', () {
    expect(decodeResponse(200, '{"complete":true}')['complete'], isTrue);
    expect(
      () => decodeResponse(403, '{"code":"outside","message":"Come closer"}'),
      throwsA(isA<Failure>().having((e) => e.code, 'reason', 'outside')),
    );
    expect(
      () => decodeResponse(502, '<html>Internal error</html>'),
      throwsA(isA<Failure>().having((e) => e.code, 'reason', 'network')),
    );
    expect(durationLabel(2500), 'Under 1 min');
    expect(durationLabel(123 * 60000), '2h 03m');
    expect(initials('  Ananya Rao  '), 'AR');
    expect(initials('లలిత కుమారి'), 'లక');
  });
}
