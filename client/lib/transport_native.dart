import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart';

import 'domain.dart';
import 'phone_channel.dart';

const server = String.fromEnvironment(
  'SHIFTPIN_ORIGIN',
  defaultValue: 'https://attendance.invalid',
);

class Transport {
  // Retire idle TLS connections before the API closes its keep-alive
  // sockets. A consent dialog can stay open longer than that interval.
  final _client = HttpClient()
    ..idleTimeout = const Duration(seconds: 2)
    ..connectionTimeout = const Duration(seconds: 10);
  String? _session;
  final _epoch = accessEpoch.value;
  bool _closed = false;

  bool get _revoked => _closed || _epoch != accessEpoch.value;

  void _requireCurrent() {
    if (_revoked) throw const Failure('access', 'Please sign in again.');
  }

  Uri _url(String path) {
    final origin = Uri.tryParse(server);
    final dev =
        kDebugMode && origin?.host == '127.0.0.1' && origin?.scheme == 'http';
    if (origin == null ||
        origin.host.isEmpty ||
        origin.host.endsWith('.invalid') ||
        (!dev && origin.scheme != 'https') ||
        origin.userInfo.isNotEmpty ||
        origin.hasQuery ||
        origin.hasFragment ||
        origin.path.isNotEmpty) {
      throw const Failure(
        'setup',
        'This build needs your organisation’s HTTPS server address.',
      );
    }
    return origin.resolve('/api/$path');
  }

  Future<HttpClientResponse> _open(String path, Json? body) async {
    _requireCurrent();
    await checkAccess();
    _requireCurrent();
    final uri = _url(path);
    final request = await _client.openUrl(body == null ? 'GET' : 'POST', uri);
    if (_revoked) {
      request.abort();
      throw const Failure('access', 'Please sign in again.');
    }
    request.followRedirects = false;
    if (_session != null) request.headers.set('Cookie', _session!);
    if (body != null) {
      final bytes = utf8.encode(jsonEncode(body));
      request.headers.set('Origin', uri.origin);
      request.headers.set('X-ShiftPin', '1');
      request.headers.contentType = ContentType.json;
      request.contentLength = bytes.length;
      request.add(bytes);
    }
    final response = await request.close();
    _requireCurrent();
    for (final cookie in response.cookies) {
      if (cookie.name == '__Host-shiftpin' ||
          (kDebugMode &&
              uri.host == '127.0.0.1' &&
              cookie.name.startsWith('shiftpin_'))) {
        if (cookie.name == '__Host-shiftpin' &&
            (!cookie.secure ||
                !cookie.httpOnly ||
                cookie.path != '/' ||
                cookie.domain != null)) {
          throw const Failure(
            'session',
            'The server returned an invalid session.',
          );
        }
        _session = cookie.value.isEmpty
            ? null
            : '${cookie.name}=${cookie.value}';
      }
    }
    return response;
  }

  Future<(int, Uint8List)> send(String path, Json? body) async {
    final response = await _open(path, body);
    final bytes = await consolidateHttpClientResponseBytes(response);
    _requireCurrent();
    if (path == 'logout') _session = null;
    return (response.statusCode, bytes);
  }

  Stream<String> events() {
    StreamSubscription<String>? sub;
    late StreamController<String> output;
    var stopped = false;
    Future<void> start() async {
      try {
        final response = await _open('live', null);
        if (stopped || response.statusCode != 200) {
          await response.listen((_) {}).cancel();
          if (!stopped) {
            output.add(response.statusCode == 401 ? 'expired' : 'error');
            await output.close();
          }
          return;
        }
        sub = response
            .transform(utf8.decoder)
            .transform(const LineSplitter())
            .listen(
              (line) {
                if (!stopped && !_revoked && line.startsWith('event: ')) {
                  output.add(line.substring(7));
                }
              },
              onError: (Object e) {
                if (!stopped) {
                  output.add('error');
                  output.close();
                }
              },
              onDone: () {
                if (!stopped) output.close();
              },
            );
      } catch (_) {
        if (!stopped && !output.isClosed) {
          output.add('error');
          await output.close();
        }
      }
    }

    output = StreamController(
      onListen: start,
      onCancel: () async {
        stopped = true;
        await sub?.cancel();
      },
    );
    return output.stream;
  }

  void close() {
    _closed = true;
    _session = null;
    _client.close(force: true);
  }
}
