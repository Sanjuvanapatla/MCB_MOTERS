import 'dart:async';

import 'package:material_ui/material_ui.dart';
import 'package:flutter/services.dart';

import 'api.dart';
import 'device.dart' as device;
import 'domain.dart';
import 'style.dart';

class CaptureDialog extends StatefulWidget {
  const CaptureDialog({
    super.key,
    required this.api,
    required this.clock,
    required this.position,
    required this.state,
  });
  final Api api;
  final Json state;
  final StoreClock clock;
  final TestPosition? position;
  @override
  State<CaptureDialog> createState() => _CaptureState();
}

class _CaptureState extends State<CaptureDialog> with WidgetsBindingObserver {
  String get action => widget.state['next'];
  Json get store => widget.state['store'];
  bool get managed => widget.state['attendance'] == 'managed';
  bool get simulated =>
      widget.position != null && widget.position != TestPosition.device;
  bool get first => action == 'enroll';
  late String step;
  String? token;
  Json? fix, guide, success;
  Failure? error;
  final code = TextEditingController();
  bool agree = false;
  int run = 0;
  StreamSubscription<Json>? sensor;
  device.TrialCamera? camera;
  Timer? expiry;
  bool valid(int id) => mounted && run == id;
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    step = first || managed ? 'consent' : 'gps';
    if (step == 'gps') {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) begin();
      });
    }
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    stop();
    code.dispose();
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    // The Android camera component runs in its own full-screen activity.
    // While it is on top the native layer owns background cancellation.
    if ((state == AppLifecycleState.hidden ||
            state == AppLifecycleState.paused) &&
        !['done', 'error', 'consent', 'save'].contains(step) &&
        !(managed && step == 'liveness')) {
      fail(
        const Failure(
          'cancel',
          'The camera check stopped when the app was hidden.',
        ),
      );
    }
  }

  Future<void> cancelServer(String id) async {
    try {
      await widget.api.call('cancel', {'token': id});
    } catch (_) {
      /* the short-lived server request also expires */
    }
  }

  void stop() {
    run++;
    sensor?.cancel();
    sensor = null;
    camera?.close();
    camera = null;
    expiry?.cancel();
    expiry = null;
    final id = token;
    token = null;
    if (id != null) unawaited(cancelServer(id));
    if (managed) unawaited(device.stopCheck());
  }

  void fail(Object e) {
    if (!mounted) return;
    stop();
    setState(() {
      error = e is Failure ? e : Failure('unavailable', reason(e));
      step = 'error';
    });
  }

  void setStep(String value) => setState(() => step = value);
  Future<void> begin() async {
    if ((managed || first) && !agree) return;
    if (managed && first && code.text.length != 8) {
      setState(
        () => error = const Failure(
          'approval',
          'Enter the 8-digit code from your manager.',
        ),
      );
      return;
    }
    final id = ++run;
    setState(() {
      step = 'gps';
      error = null;
    });
    try {
      if (managed) {
        await secureFlow(id);
      } else if (trialBuild) {
        await trial(id);
      } else {
        throw const Failure(
          'device',
          'Use your approved phone for attendance.',
        );
      }
    } catch (e) {
      if (valid(id)) fail(e);
    }
  }

  void finish(Json result) {
    if (result['complete'] != true ||
        result['action'] != action ||
        result['at'] is! int ||
        result['distance'] is! num) {
      throw const Failure(
        'network',
        'Confirmation was incomplete. Refresh your shift before trying again.',
      );
    }
    token = null;
    stop();
    setState(() {
      success = result;
      step = 'done';
    });
  }

  Future<void> secureFlow(int id) async {
    setStep('phone');
    await device.checkDevice();
    if (!valid(id)) return;
    final challenge = await widget.api.call('managed/intent', {
      'action': action,
      'consent': agree,
      'code': first ? code.text : '',
    });
    if (!valid(id)) {
      unawaited(cancelServer(challenge['token']));
      return;
    }
    token = challenge['token'];
    setStep('gps');
    final request = await device.phoneProof(challenge, store);
    if (!valid(id)) return;
    setStep('verify');
    final start = await widget.api.call('managed/open', request);
    if (!valid(id)) return;
    setStep('liveness');
    await device.liveness(start['stream'], store);
    if (!valid(id)) return;
    setStep('match');
    final finalCheck = await widget.api.call('managed/result', {
      'token': token,
    });
    if (!valid(id)) return;
    setStep('final');
    final response = await device.phoneProof(finalCheck, store);
    if (!valid(id)) return;
    setStep('save');
    final result = await widget.api.call('managed/finish', response);
    if (valid(id)) finish(result);
  }

  Future<Json> read() async => simulated
      ? simulatedFix(store, widget.position!, widget.clock.now)
      : device.locate();
  void listen(int id) {
    if (simulated) return;
    sensor = device.watchLocation().listen(
      (p) {
        if (!valid(id) || p['measured_at'] < fix?['measured_at']) return;
        try {
          validateReading(p, store, widget.clock.now);
          fix = p;
        } catch (e) {
          fail(e);
        }
      },
      onError: (Object e) {
        if (valid(id)) fail(e);
      },
    );
  }

  Future<void> trial(int id) async {
    fix = await read();
    if (!valid(id)) return;
    final intent = await widget.api.call('challenges', {
      'action': action,
      'consent': first && agree,
      'position': fix,
    });
    if (!valid(id)) {
      unawaited(cancelServer(intent['token']));
      return;
    }
    token = intent['token'];
    expiry = Timer(Duration(seconds: intent['ttl']), () {
      if (valid(id)) {
        fail(
          const Failure('expired', 'The camera check timed out. Try again.'),
        );
      }
    });
    validateReading(fix!, store, widget.clock.now);
    listen(id);
    setStep('camera');
    final feed = device.TrialCamera();
    camera = feed;
    await feed.open();
    if (!valid(id)) {
      feed.close();
      return;
    }
    guide = {'stage': 'center'};
    setStep('video');
    await Future<void>.delayed(const Duration(milliseconds: 900));
    int after = 0;
    while (valid(id)) {
      final last = fix!['measured_at'] as int;
      if (simulated || widget.clock.now - last > 6000 || last <= after) {
        await sensor?.cancel();
        sensor = null;
        if (!valid(id)) return;
        final pos = await read();
        if (!valid(id)) return;
        if (pos['measured_at'] <= after) {
          throw const Failure(
            'stale',
            'A new location reading is needed. Check precise location and retry.',
          );
        }
        fix = pos;
        listen(id);
      }
      validateReading(fix!, store, widget.clock.now);
      final image = await feed.frame();
      if (!valid(id)) return;
      validateReading(fix!, store, widget.clock.now);
      final response = await widget.api.call('frame', {
        'token': token,
        'position': fix,
        'image': image,
      });
      if (!valid(id)) return;
      if (response['complete'] == true) {
        finish(response);
        return;
      }
      final changed = guide!['stage'] != response['stage'];
      if (response['stage'] == 'return' &&
          (changed || response['refresh_location'] == true)) {
        after = widget.clock.now;
      }
      setState(() => guide = response);
      await Future<void>.delayed(Duration(milliseconds: changed ? 1000 : 570));
    }
  }

  Widget consent() {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const TokenIcon(Icons.face_outlined),
        gap(18),
        heading(
          first ? 'Set up face verification' : 'Verify your attendance',
          24,
        ),
        gap(10),
        note(
          managed
              ? 'A short camera check looks for a live face. It uses flashing colours and movement.'
              : 'Look at your front camera and follow the head-turn prompt.',
        ),
        gap(),
        Notice(
          managed
              ? 'The app sends a short video to Amazon Rekognition for a liveness check. The server uses its reference image to ${first ? 'create your encrypted face template' : 'match your enrolled face'}. It checks your location and device before and after capture.'
              : 'The local server processes camera frames and discards them. It stores an encrypted face template, plus a fingerprint of accepted images for repeat detection for up to 24 hours.',
        ),
        gap(12),
        if (managed) ...[
          note(
            'If you are sensitive to flashing lights or prefer another method, stop here and ask your manager for an alternative. You can ask your manager to remove your template.',
            size: 14,
          ),
          if (first) ...[
            gap(16),
            tagged(
              'enroll-code',
              TextField(
                controller: code,
                keyboardType: TextInputType.number,
                inputFormatters: [
                  FilteringTextInputFormatter.digitsOnly,
                  LengthLimitingTextInputFormatter(8),
                ],
                decoration: const InputDecoration(
                  labelText: '8-digit manager code',
                  prefixIcon: Icon(Icons.badge_outlined),
                ),
              ),
            ),
          ],
        ] else
          note(
            widget.position != null
                ? '${simulated ? 'This test uses a simulated distance. ' : ''}Select End test when finished to remove your temporary template and shifts.'
                : 'Only distance and accuracy are saved with shifts. Your manager can remove your template or help with another way to record attendance.',
            size: 14,
          ),
        gap(12),
        tagged(
          'consent',
          CheckboxListTile(
            value: agree,
            onChanged: (v) => setState(() => agree = v ?? false),
            contentPadding: EdgeInsets.zero,
            controlAffinity: ListTileControlAffinity.leading,
            title: const Text(
              'I agree to face verification for my attendance.',
              style: TextStyle(fontSize: 15, fontWeight: FontWeight.w600),
            ),
          ),
        ),
        if (error != null) Notice(error!.message, error: true),
        gap(),
        primary(
          'continue',
          'Check location',
          Icons.my_location,
          agree ? begin : null,
        ),
      ],
    );
  }

  Widget video() {
    final current = guide!['stage'];
    final left = guide!['direction'] == 'left';
    final title = current == 'center'
        ? 'Look straight ahead'
        : current == 'turn'
        ? 'Turn slightly ${left ? 'left' : 'right'}'
        : 'Face forward again';
    final hint =
        guide!['hint'] ??
        (current == 'turn'
            ? 'Follow the arrow with your nose.'
            : 'Fit your face inside the oval. Hold still.');
    final dim = (MediaQuery.sizeOf(context).height * .4).clamp(180.0, 330.0);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: const EdgeInsets.only(right: 22),
          child: Semantics(
            liveRegion: true,
            child: tagged(
              'guide-${current == 'turn' ? guide!['direction'] : current}',
              heading(title, 23),
            ),
          ),
        ),
        gap(15),
        Center(
          child: ConstrainedBox(
            constraints: BoxConstraints(maxWidth: dim),
            child: AspectRatio(
              aspectRatio: 1,
              child: ClipRRect(
                borderRadius: BorderRadius.circular(24),
                child: Stack(
                  fit: StackFit.expand,
                  children: [
                    const ColoredBox(color: ink),
                    camera!.preview(),
                    Center(
                      child: FractionallySizedBox(
                        widthFactor: .61,
                        heightFactor: .82,
                        child: DecoratedBox(
                          decoration: BoxDecoration(
                            border: Border.all(color: Colors.white, width: 2.4),
                            borderRadius: BorderRadius.circular(130),
                          ),
                        ),
                      ),
                    ),
                    if (current == 'turn')
                      Align(
                        alignment: left
                            ? Alignment.centerLeft
                            : Alignment.centerRight,
                        child: Padding(
                          padding: const EdgeInsets.all(8),
                          child: CircleAvatar(
                            backgroundColor: Colors.white,
                            foregroundColor: accent,
                            radius: 22,
                            child: Icon(
                              left ? Icons.arrow_back : Icons.arrow_forward,
                            ),
                          ),
                        ),
                      ),
                  ],
                ),
              ),
            ),
          ),
        ),
        gap(),
        Semantics(
          liveRegion: true,
          child: Text(
            hint,
            textAlign: TextAlign.center,
            style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 16),
          ),
        ),
        gap(10),
        Center(
          child: BadgeText(
            'Inside ${store['radius']} m · ${simulated ? 'Simulated location' : store['name']}',
          ),
        ),
        gap(),
        OutlinedButton(
          onPressed: () => Navigator.pop(context),
          child: const Text('Cancel'),
        ),
      ],
    );
  }

  Widget message() {
    if (step == 'done') {
      final title = action == 'enroll'
          ? 'Face setup complete'
          : action == 'in'
          ? 'Checked in'
          : 'Checked out';
      return Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const TokenIcon(Icons.done_rounded),
          gap(18),
          tagged('success', heading(title)),
          gap(10),
          note(
            first
                ? 'Your template is saved. Take a fresh live selfie to check in.'
                : '${store['name']} · ${widget.clock.time(success!['at'])} · ${success!['distance']} m from pin.',
          ),
          gap(22),
          primary('finish', 'Done', Icons.check, () => Navigator.pop(context)),
        ],
      );
    }
    if (step == 'error') {
      final e = error!;
      final titles = {
        'outside': 'Outside the store radius',
        'uncertain': 'GPS needs a better fix',
        'permission': 'Location access needed',
        'gps': 'Location unavailable',
        'stale': 'Fresh location needed',
        'location_source': 'Location source not accepted',
        'unstable': 'Location changed too quickly',
        'mismatch': 'Face didn’t match',
        'replayed': 'Live camera required',
        'liveness': 'Live face required',
        'camera': 'Camera access needed',
        'approval': 'Manager approval needed',
        'device': 'Check your phone',
        'integrity': 'Device check incomplete',
        'expired': 'Camera check expired',
        'network': 'Check your connection',
      };
      return Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const TokenIcon(Icons.warning_amber_rounded, warning: true),
          gap(),
          tagged('blocked', heading(titles[e.code] ?? 'Check incomplete', 24)),
          gap(10),
          note(e.message),
          if (simulated && ['outside', 'uncertain'].contains(e.code)) ...[
            gap(),
            const Notice(
              'The webcam stayed off. Close this message and select Inside · 8 m to test the camera.',
            ),
          ],
          gap(22),
          primary(
            'close-error',
            'Close',
            Icons.close,
            () => Navigator.pop(context),
          ),
        ],
      );
    }
    final info = {
      'phone': 'Checking your phone',
      'gps': 'Checking location',
      'camera': 'Opening camera',
      'liveness': 'Confirming a live face',
      'verify': 'Verifying your device',
      'match': 'Matching your face',
      'final': 'Confirming your location',
      'save': 'Saving your attendance',
    };
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        gap(),
        const Center(child: CircularProgressIndicator()),
        gap(22),
        Semantics(
          liveRegion: true,
          child: heading(info[step] ?? 'Checking…', 24),
        ),
        gap(12),
        note(
          step == 'camera'
              ? 'Allow camera access when prompted.'
              : simulated
              ? 'Checking the simulated position against your store radius.'
              : 'Stay near the store and keep ShiftPin open while the check finishes.',
        ),
        gap(22),
        if (step != 'save')
          OutlinedButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('Cancel'),
          ),
      ],
    );
  }

  @override
  Widget build(BuildContext context) => PopScope(
    canPop: step != 'save',
    child: Popup(
      showClose: step != 'save',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (simulated && step != 'video') ...[
            Padding(
              padding: const EdgeInsets.only(right: 20),
              child: note(
                'Laptop test · Simulated location',
                color: accent,
                size: 13,
              ),
            ),
            gap(12),
          ],
          if (step == 'consent')
            consent()
          else if (step == 'video')
            video()
          else
            message(),
        ],
      ),
    ),
  );
}
