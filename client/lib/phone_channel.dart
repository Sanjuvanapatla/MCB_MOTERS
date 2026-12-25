import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';

import 'domain.dart';

const _channel = MethodChannel('com.shiftpin.attendance/secure');

enum AccessNotice {
  developerOptions,
  unverified,
  release,
  profile,
  changed,
  retry,
}

// Keep the reason with the generation. A stale success cannot restore a session
// or replace a specific, actionable notice with a generic error.
final accessEpoch = ValueNotifier((count: 0, notice: AccessNotice.retry));

void _recheck([Object? reason]) {
  final notice = switch (reason) {
    'developer_options' => AccessNotice.developerOptions,
    'unverified' => AccessNotice.unverified,
    'release' => AccessNotice.release,
    'profile' => AccessNotice.profile,
    'changed' => AccessNotice.changed,
    _ => AccessNotice.retry,
  };
  accessEpoch.value = (count: accessEpoch.value.count + 1, notice: notice);
}

void listenForRevocation(bool enabled) {
  _channel.setMethodCallHandler(
    enabled
        ? (call) async {
            if (call.method != 'accessDenied') throw MissingPluginException();
            _recheck();
          }
        : null,
  );
}

Future<T> invoke<T>(String name, [Object? args]) async {
  try {
    return (await _channel.invokeMethod<T>(name, args)) as T;
  } on PlatformException catch (e) {
    if (e.code == 'access') _recheck(e.details);
    throw Failure(
      e.code,
      e.message ?? 'This phone could not complete the check.',
    );
  } on MissingPluginException {
    throw const Failure(
      'device',
      'This feature needs the ShiftPin mobile app.',
    );
  }
}

Future<void> checkAccess() async {
  final prior = accessEpoch.value;
  try {
    final allowed = await invoke<bool>('access')
        .timeout(const Duration(seconds: 3));
    if (allowed && accessEpoch.value == prior) return;
  } catch (_) {
    // Missing services, exceptions, bad replies and timeouts all deny access.
  }
  if (prior == accessEpoch.value) _recheck();
  throw const Failure('access', 'Check your phone settings to sign in.');
}

Future<bool> openDeveloperSettings() async {
  try {
    return await invoke<bool>('openDeveloperSettings')
        .timeout(const Duration(seconds: 3));
  } catch (_) {
    return false;
  }
}

Future<void> stopCheck() async {
  try {
    await invoke<bool>('cancel');
  } catch (_) {
    /* the owner has already gone away */
  }
}
