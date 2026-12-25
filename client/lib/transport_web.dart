import 'dart:async';
import 'dart:convert';
import 'dart:js_interop';
import 'dart:typed_data';

import 'package:http/browser_client.dart';
import 'package:web/web.dart' as web;

import 'domain.dart';

class Transport {
  final _client = BrowserClient();
  Future<(int, Uint8List)> send(String path, Json? body) async {
    final url = Uri.base.resolve('/api/$path');
    final r = body == null
        ? await _client.get(url)
        : await _client.post(
            url,
            headers: {'Content-Type': 'application/json', 'X-ShiftPin': '1'},
            body: utf8.encode(jsonEncode(body)),
          );
    return (r.statusCode, r.bodyBytes);
  }

  Stream<String> events() {
    late StreamController<String> controller;
    web.EventSource? source;
    controller = StreamController(
      onListen: () {
        final s = web.EventSource('/api/live');
        source = s;
        for (final type in ['ready', 'refresh', 'expired', 'error']) {
          s.addEventListener(
            type,
            ((web.Event e) {
              if (!controller.isClosed) controller.add(type);
            }).toJS,
          );
        }
      },
      onCancel: () {
        source?.close();
      },
    );
    return controller.stream;
  }

  void close() => _client.close();
}
