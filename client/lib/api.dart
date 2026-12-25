import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'domain.dart';
import 'transport_native.dart'
    if (dart.library.js_interop) 'transport_web.dart';

class Api {
  final Transport _transport = Transport();

  Future<Json> call(String path, [Json? body]) async {
    try {
      final response = await _transport
          .send(path, body)
          .timeout(Duration(seconds: path.startsWith('managed/') ? 35 : 20));
      return decodeResponse(response.$1, utf8.decode(response.$2));
    } on Failure {
      rethrow;
    } catch (_) {
      throw const Failure(
        'network',
        'Connection interrupted. Refresh your shift before trying again.',
      );
    }
  }

  Future<Uint8List> report(String date) async {
    final r = await _transport
        .send('report?day=$date&download=true', null)
        .timeout(const Duration(seconds: 20));
    if (r.$1 != 200) decodeResponse(r.$1, utf8.decode(r.$2));
    return r.$2;
  }

  Stream<String> events() => _transport.events();
  void close() => _transport.close();
}
