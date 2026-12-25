# Local verification report

Checks run locally on 25 December 2026. The tests used disposable accounts, temporary storage, test coordinates, published validation examples and public sample images. They did not photograph a real employee, use a live store location or start a paid liveness session. The simulated camera passed frames through the actual face detector and recognizer.

## What passed

| Area | Result | Scope |
| --- | --- | --- |
| Service | 38 tests on Windows and 38 on Ubuntu under WSL | Authorization, pin and uncertainty boundaries, dateline, passwords, revocation, fresh challenges, enrollment, replay, wrong person, simultaneous submissions, history, reports, key mismatch and backup integrity |
| Mobile verification service | Included in the 38 tests | Real signature verification on local keys, official Apple attestation example, assertion counters, test Play verdicts and stubbed AWS requests and results. The Apple example uses the sample's historical certificate date in the test only. |
| Flutter | Analysis clean and 37 unit/widget tests | Sign-in notices, Settings recovery, missing shortcut, iPhone guidance, access changes, late replies, location errors, time zones, store forms, layout, 200% text, approval, cancellation, malformed receipts and verifying the order of checks |
| Android 14 emulator | Two ordinary integration cases and one managed HTTPS scenario | Reject debug phone, employee and manager screens, outside-radius denial, live status, then a separate full phone-to-service rehearsal with simulated sensor and cloud boundaries |
| Android sign-in | Unmanaged Android 14 emulator, non-debuggable release build over local HTTPS | Untouched setting, turn on while signed in, cold start, retry, Settings shortcut, return with switch on, switch off, automatic recheck and repeat sign-in |
| Managed phone | Second Android 14 emulator and a separate test policy controller | Effective phone-wide debugging restriction, removal in the foreground, fresh check and account recovery guidance |
| Android build | Six native policy tests, release lint, release AAB build and Google bundletool validation | Device policy, accuracy, fake and stale readings, manifest permissions, icon, release transport rules and library alignment. The local AAB is unsigned and unconfigured. |
| Laptop trial | Passed in Chromium | 8 m, 150 m, weak GPS, separate device reading, blocked webcam, enrollment, wrong person, full shift, history, live manager, cancellation and deletion on normal shutdown |
| Browser app | Full HTTPS flow in Chromium and Firefox | Manager provisioning, 50 m store, invitation and password change, GPS denial and loss, weak and outside fixes before camera, camera denial, empty frame, frozen image, movement, mismatched person, valid shift, CSV and session revocation |
| WebKit on Windows | Limited test passed | Sign-in, staff setup, location and fail-closed behavior when no media API is available. No WebKit video stream was available. |
| Production-mode browser | Local HTTPS test passed | No trial routes, camera disabled, employee browser cannot punch, approval after private password, coordinate paste, store edit, transfer, disabling and restoring access |
| Private HTTPS proxy | Caddy 2.11.9 configuration validated and full manager exercise passed on loopback | Verified login, approvals, live radius change, transfer and revocation with local TLS using the same reverse-proxy rules |
| Fresh installation | ZIP extraction and startup passed | New Python 3.13 environment with only laptop dependencies. Both model hashes passed. Chromium loaded the local client with no third-party requests and a location outside the radius created no shift. |
| Responsive layout | 32 Chromium screen checks | Login, employee, consent, manager, team, stores, edit pin and reports at 1366×860, 390×844, 320×675 and 820×1100 |
| Local concurrency | Eight simultaneous employees, 72 accepted frames, eight complete shifts | Separate accounts and concurrent requests against temporary HTTPS storage. Measure deployment capacity separately. |
| Linux packaging | Dependency and Compose checks | 37 locked Linux runtime packages installed with hashes and compatibility checks. Local Linux server smoke test with providers absent. Compose configuration validated with both overlays. Docker image runtime and public TLS remain untested. |
| iOS project | Static validation only | Parsed Swift syntax, Xcode project references, Swift package links, property lists, entitlements, privacy declarations and image catalogs. RunnerTests are supplied and still need to run in Xcode. |

### Developer Options and account recovery

A disposable, unmanaged Android 14 emulator used a release build with the real Android bridge. The only addition to its test entry point was trust for the laptop’s temporary HTTPS certificate. The production-mode service had no external providers. We verified that the test and normal release bundles had identical Android DEX files. Only the test build contained the temporary certificate and test address. The distribution bundle remains unconfigured and unsigned.

1. On a newly provisioned device the switch had never been touched. The employee signed in with a disposable account and opened the dashboard.
2. After enabling Developer Options through Android Settings, returning to the app replaced the employee dashboard with [**Turn off Developer Options to sign in**](device-access.png). A cold launch produced the same notice. **Check again** left the notice in place while the switch was on. No credentials or employee data appeared.
3. **Open settings** reached Android’s Developer Options screen. Returning without changing the switch kept the notice. Opening Settings again, switching off the main control and returning through the app switcher brought back [a blank sign-in form](sign-in-after.png) automatically. Turning off debugging disconnected the test bridge. We continued using the emulator display.
4. The same employee signed back in and saw the assigned store. The local server recorded exactly two successful login requests, one before the change and one after recovery. No login request reached it while the notice was visible. The account remained enabled. No attendance was created in this sign-in test. The temporary employee, database, certificate, test credentials and signing artifacts were outside the ZIP.

A second clean Android 14 emulator used the normal release bundle with an isolated test signature. A separate device-owner test controller applied the Android debugging restriction, opened ShiftPin, then withdrew its restriction with the app still on screen. ShiftPin first passed the local check and reached [server setup](server-configuration.png). It then displayed [**Your phone settings changed**](settings-changed.png) without a restart or tap. **Check again** permitted a new personal sign-in attempt because Developer Options were off. That build stopped at server setup as expected. The controller is outside the client and the ZIP.

Android release lint reported zero errors and one Gradle version advisory. The tests did not obtain a live Play Integrity verdict. The Android 17 behavior was tested in policy logic only. Verify both switch positions on each target model before rollout.

### Policy and integration coverage

The native tests cover Developer Options on and off for API 31–36, an untouched switch on a provisioned phone, malformed data, builds that hide the setting, restricted devices and personal sign-in. Android 17 and later cannot use a zero to prove the switch is off. Tests exercise the combinations of release build, debugger, primary user and restriction at API 34 and 37. A phone that qualifies for personal sign-in still cannot pass the attendance check.

Flutter tests cover **Open settings**, a missing shortcut with manual instructions, inactive and resume checks, returning with the switch on or off, large text, private-dialog removal, fresh login, timeouts, platform errors, unexpected replies and clearing the old connection. A server test checks that missing or negative policy evidence after face matching prevents an attendance write.

The first Android integration case uses the actual Android bridge. It confirms that a debug emulator cannot display the Flutter workspace, including on retry, and cannot launch location, map, live camera or report operations. The remaining two integration scenarios supply compliant device responses only in test code. One withdraws permission while the employee view is idle. The HTTPS scenario simulates Developer Options turning on while the signed-in employee views history. It retries before and after turning the switch off, checks for a clean form, then signs in to the same account again. The test verifies an enabled account, one completed shift and the original enrollment.

The managed Android rehearsal used the Flutter app’s real login, transport, dialogs, clock, API and history over TLS. Separate test components supplied the device identity, two locations, native camera callback and cloud decision. The server still checked location, challenge state, liveness response policy, actual sample faces and transaction rules. The test forced a pause longer than the server's idle connection lifetime. A distant employee never reached camera capture. Low liveness and a different person were rejected, followed by a valid check-in and check-out. The test inspected the database for one closed shift and the denial events. It cannot verify a live Play, Apple or AWS result.

The first simultaneous test run exceeded a browser wait during a manager password reset and a separate live-connection wait. Both passed independently. The reset test now checks the successful API response before checking the one-time credential dialog. The proxy rerun used the original connection timeout. Run the browser suites sequentially on a development laptop.

With the Android emulator running, one laptop check exceeded the previous five-second wait for Flutter to render after a full browser reload. The employee screen showed the check-out button in the failure screenshot and the manager view had already received the check-in. The laptop and HTTPS browser tests now separately verify the reloaded API response, exactly one open shift and the check-out button. They allow 20 seconds for the response and 15 seconds for rendering. This only changes the tests.

The test dependency stack reports a Starlette deprecation warning for its httpx-backed TestClient. The tests still execute. Review the client dependency before a future Starlette upgrade.

## Reproduce on a development machine

Use Python 3.13. From the root, activate a new virtual environment or use the executable in `.venv`. Install the optional dependencies and browser binaries. The sample downloads are optional for ordinary use and required for all vision tests. Review any skipped tests.

```sh
python -m pip install -r requirements-dev.txt
python -m shiftpin.models
python -m tests.media
python -m tests.apple_sample
python -m playwright install chromium firefox webkit
python -m ruff check tests shiftpin tools manage.py laptop.py
python -m unittest discover -v
```

From `client` run the Flutter commands in the [README](../README.md). Run each Flutter command to completion before the next. Then, from the root, test the compiled web assets. Playwright writes screenshots to `test-results`. Only local disposable databases are used.

```sh
python -m tests.screens chromium
python -m tests.laptop
python -m tests.browser chromium
python -m tests.browser firefox
python -m tests.browser webkit
python -m tests.private_browser
python -m tests.burst
```

### Optional HTTPS proxy test

Use a locally verified Caddy 2 executable. Run `caddy validate --config deploy/Caddyfile --adapter caddyfile` with `SITE_DOMAIN=attendance.invalid` set in the terminal. Then run `python -m tests.proxy /path/to/caddy` from the project root. The test uses the included reverse proxy rules on a temporary loopback port with an ephemeral certificate, disables automatic HTTPS provisioning and runs the manager and employee browsers against that proxy. It leaves your system trust store unchanged.

### Android emulator

Use an empty Android 14 emulator. Replace `emulator-5554` with its actual serial. Ensure Flutter, adb and JDK 21 are on PATH and the Android SDK is configured. This test never needs USB debugging on an employee device.

1. From the root run `python laptop.py --port 8879` in its own terminal for a temporary database.
2. In another terminal run `adb -s emulator-5554 reverse --no-rebind tcp:8879 tcp:8879`.
3. From `client` run `flutter test integration_test/mobile_test.dart -d emulator-5554 --dart-define=SHIFTPIN_ORIGIN=http://127.0.0.1:8879 --dart-define=SHIFTPIN_TRIAL=true --reporter expanded`.
4. Remove that relay with `adb -s emulator-5554 reverse --remove tcp:8879` and stop the test instance from the root with `python laptop.py --port 8879 --stop`.
5. From the root run `python -m tests.mobile emulator-5554`. This starts a temporary HTTPS server, creates a practice employee with in-person approval, forwards only the test port, builds the separate managed test target and verifies the final records. Its generated certificate and test credentials expire with the fixture. Keep the Android build cache warm so the five-minute approval remains valid.
6. From `client` run `flutter build appbundle --release` with no signing environment to validate the unconfigured build. From `client/android` run `./gradlew :app:testDebugUnitTest :app:lintRelease` or `.\gradlew.bat :app:testDebugUnitTest :app:lintRelease` on Windows. Android lint may require an escaped drive colon in the generated `local.properties`. Keep that file private.
7. Download and verify [Google bundletool](https://github.com/google/bundletool/releases). From the root run `python tools/check_bundle.py /path/to/bundletool-all-1.18.3.jar` with Java 21 on PATH. It validates the bundle, manifest and native libraries. The current bundle declares 16 KB page alignment. All 14 inspected 64-bit shared libraries meet the minimum. The vendor's 32-bit ARM liveness renderer uses 4 KB alignment. Retest native releases following [Android's page-size checks](https://developer.android.com/guide/practices/page-sizes).

### Reproduce the release access check

Use disposable Android phones or emulators without personal data. Install a release build signed with an isolated test key. Use a private HTTPS test tenant and a test employee. Keep a way to control the device that works after USB debugging turns off. Never change an employee’s device for this test.

1. On a newly provisioned Android 12–16 phone, verify that an untouched Developer Options switch permits the sign-in screen. Check the same case with an explicitly disabled switch.
2. On that test device only, enable Developer Options and launch ShiftPin. Expect **Turn off Developer Options to sign in**, **Open settings** and **Check again**. No employee ID, password, history, reports or camera should be visible. Retry while still enabled and confirm no credentials reach the server.
3. Use **Open settings** and return without a change. The notice should remain. Go back to Settings, turn off the main switch and return. Verify automatic recovery without pressing **Check again** or restarting the app. Sign in with the same employee and confirm that the account and history are intact.
4. Enable Developer Options while signed in and check that private content disappears. Confirm that changing the switch back requires fresh authentication. A personal Android phone must still fail the separate production attendance check.
5. On Android 17 or later, verify that a personal phone gets verification guidance. Use a separate managed device with the phone-wide [debugging restriction](https://developer.android.com/reference/android/os/UserManager#DISALLOW_DEBUGGING_FEATURES). Confirm access, then remove the policy during a test session. Expect the workspace to close. Reapply the policy and confirm a new sign-in is required.
6. A build with no configured HTTPS address stops at [server setup](server-configuration.png) after the local check. Testing with that build alone cannot prove authentication or attendance.

## Checks still required

A real store survey, genuine sensor reliability, a print or photo displayed on a second phone, video replay and live provider decisions remain unverified. Windows WebKit does not substitute for iOS Safari, and parsing Swift cannot establish that the IPA builds. Use macOS, Xcode, signed private distribution, enrolled real phones and approved provider accounts. Follow the [physical pilot plan](PILOT.md) before using attendance records for any decision about a person.
