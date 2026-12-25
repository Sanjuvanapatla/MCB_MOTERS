import 'dart:async';
import 'dart:js_interop';
import 'dart:math' as math;
import 'dart:typed_data';

import 'package:flutter/widgets.dart';
import 'package:web/web.dart' as web;

import 'domain.dart';

String get phonePlatform => 'web';
Future<void> checkDevice() async => throw const Failure(
  'mobile_required',
  'Use your enrolled phone for attendance.',
);
Future<Json> phoneProof(Json data, Json store) async =>
    throw const Failure('mobile_required', 'Use your enrolled phone.');
Future<void> liveness(Json stream, Json store) => checkDevice();
Future<void> stopCheck() async {}
void endTest() => web.window.location.replace('about:blank');

Json _position(web.GeolocationPosition position) => {
  'lat': position.coords.latitude,
  'lon': position.coords.longitude,
  'accuracy': position.coords.accuracy,
  'measured_at': position.timestamp.round(),
};
Failure _unavailable(web.GeolocationPositionError error) => error.code == 1
    ? const Failure(
        'permission',
        'Allow precise location in site and device settings, then try again.',
      )
    : const Failure(
        'gps',
        'Could not get a fresh position. Move near the store entrance and try again.',
      );
web.PositionOptions get _options => web.PositionOptions(
  enableHighAccuracy: true,
  timeout: 12000,
  maximumAge: 0,
);

Future<Json> locate() async {
  final result = Completer<Json>();
  try {
    web.window.navigator.geolocation.getCurrentPosition(
      ((web.GeolocationPosition p) {
        if (!result.isCompleted) result.complete(_position(p));
      }).toJS,
      ((web.GeolocationPositionError e) {
        if (!result.isCompleted) result.completeError(_unavailable(e));
      }).toJS,
      _options,
    );
  } catch (_) {
    throw const Failure(
      'gps',
      'Location is unavailable. Open ShiftPin at its secure web address.',
    );
  }
  return result.future.timeout(
    const Duration(seconds: 14),
    onTimeout: () => throw const Failure(
      'gps',
      'Location timed out. Turn on location and try again.',
    ),
  );
}

Stream<Json> watchLocation() {
  late StreamController<Json> c;
  int? id;
  c = StreamController(
    onListen: () {
      id = web.window.navigator.geolocation.watchPosition(
        ((web.GeolocationPosition p) {
          if (!c.isClosed) c.add(_position(p));
        }).toJS,
        ((web.GeolocationPositionError e) {
          if (!c.isClosed) c.addError(_unavailable(e));
        }).toJS,
        _options,
      );
    },
    onCancel: () {
      if (id != null) web.window.navigator.geolocation.clearWatch(id!);
    },
  );
  return c.stream;
}

Future<void> downloadCsv(Uint8List bytes, String date) async {
  final blob = web.Blob(
    [bytes.toJS].toJS,
    web.BlobPropertyBag(type: 'text/csv;charset=utf-8'),
  );
  final link = web.URL.createObjectURL(blob);
  final a = web.HTMLAnchorElement()
    ..href = link
    ..download = 'shifts-$date.csv';
  a.click();
  Timer(const Duration(seconds: 5), () => web.URL.revokeObjectURL(link));
}

Future<void> previewPin(double lat, double lon) async {
  final url = Uri.https('www.google.com', '/maps/search/', {
    'api': '1',
    'query': '$lat,$lon',
  });
  web.window.open(url.toString(), '_blank', 'noopener,noreferrer');
}

class TrialCamera {
  web.MediaStream? _stream;
  web.HTMLVideoElement? _video;
  final _ready = Completer<void>();
  bool _closed = false;

  Future<void> open() async {
    try {
      final stream = await web.window.navigator.mediaDevices
          .getUserMedia(
            web.MediaStreamConstraints(
              audio: false.toJS,
              video: ({
                'facingMode': {'ideal': 'user'},
                'width': {'ideal': 720},
                'height': {'ideal': 720},
              }).jsify()!,
            ),
          )
          .toDart;
      _stream = stream;
      if (_closed ||
          stream.getVideoTracks().toDart.isEmpty ||
          stream.getVideoTracks().toDart.first.getSettings().facingMode ==
              'environment') {
        close();
        throw const Failure('camera', 'A front-facing camera is required.');
      }
    } on Failure {
      rethrow;
    } catch (_) {
      throw const Failure(
        'camera',
        'Allow camera access in site settings. Close other camera apps and try again.',
      );
    }
  }

  Widget preview() => HtmlElementView.fromTagName(
    tagName: 'video',
    isVisible: true,
    onElementCreated: (element) {
      final video = element as web.HTMLVideoElement;
      if (_closed) return;
      _video = video;
      video
        ..muted = true
        ..autoplay = true
        ..playsInline = true
        ..srcObject = _stream;
      video.style
        ..width = '100%'
        ..height = '100%'
        ..objectFit = 'cover'
        ..transform = 'scaleX(-1)'
        ..pointerEvents = 'none';
      video
          .play()
          .toDart
          .then((_) {
            if (!_ready.isCompleted) _ready.complete();
          })
          .catchError((Object _) {
            if (!_ready.isCompleted) _ready.complete();
          });
    },
  );

  Future<String> frame() async {
    await _ready.future.timeout(
      const Duration(seconds: 8),
      onTimeout: () =>
          throw const Failure('camera', 'The webcam did not start.'),
    );
    final video = _video;
    if (video == null ||
        _closed ||
        video.videoHeight == 0 ||
        video.videoWidth == 0 ||
        _stream?.active != true) {
      throw const Failure('camera', 'The camera stopped. Try again.');
    }
    final s = math.min(video.videoHeight, video.videoWidth);
    final canvas = web.HTMLCanvasElement()
      ..width = 480
      ..height = 480;
    (canvas.getContext('2d') as web.CanvasRenderingContext2D).drawImage(
      video,
      (video.videoWidth - s) / 2,
      (video.videoHeight - s) / 2,
      s,
      s,
      0,
      0,
      480,
      480,
    );
    final encoded = canvas.toDataURL('image/jpeg', 0.85.toJS).split(',').last;
    canvas.width = 0;
    return encoded;
  }

  void close() {
    _closed = true;
    for (final t in _stream?.getTracks().toDart ?? <web.MediaStreamTrack>[]) {
      t.stop();
    }
    _video?.srcObject = null;
    _stream = null;
    _video = null;
    if (!_ready.isCompleted) _ready.complete();
  }
}
