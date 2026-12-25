# ShiftPin

ShiftPin records a shift only after checking the employee's assigned store and face. A manager can paste a map pin, choose a **50 m or 100 m** boundary, add staff, monitor live changes and download a daily CSV. Enrollment and attendance are separate actions. Enrollment alone never starts a shift.

The employee and manager app is built in **Flutter and Dart** for Android, iOS and the web. Kotlin and Swift connect the mobile app to security, GPS, camera and sharing APIs. A separate Python/FastAPI service owns the records and makes the final decision. All UI source is in [client](client). Flutter's generated JavaScript runs the web build.

## Try it on this laptop

1. Extract the whole archive. On Windows, double-click **Start laptop test.cmd**. It opens [the test on this computer](http://127.0.0.1:8768). Keep the terminal open. A new machine needs Python 3.13 with the Windows Python launcher and internet access for the first dependency installation.
2. The disposable employee starts at **Inside · 8 m**. Choose **Set up my face**, read the notice, agree and select **Check location**. Allow the camera. Face the webcam in even light, follow the turn prompt and look straight again. There is no gallery upload.
3. Use **Check in** and **Check out** with a fresh camera check each time. Check **History**. Choose **Manager demo** to inspect attendance and **Reports** for the CSV. For simultaneous views, use two separate browser profiles, such as a normal window and an incognito window.
4. Try **Outside · 150 m** and **Weak GPS**. Both should stop before camera access. **Use device** requests the browser's position. A laptop can report a large uncertainty indoors. When this happens, check the pin and try a phone near the entrance. Do not relax the accuracy checks just to make a test pass.
5. Choose **End test** or run **Stop laptop test.cmd**. This shuts down the disposable server and removes its temporary database on normal exit. Closing just a browser tab leaves the server running.

![Laptop trial showing the location selector, assigned store and face setup](docs/laptop.png)

The laptop trial uses a real webcam, local face matching and a basic randomized head-turn exercise. The three preset distances are simulations. A successful trial demonstrates the workflow. It cannot establish resistance to phone-screen photos, videos or forged sensors. Never use the trial for payroll.

The [outside-radius example](docs/blocked.png) shows the pre-camera rejection. See the [mobile attendance screen](docs/employee.png), [map coordinates form](docs/store.png), [sign-in page](docs/login.png) and [live manager view](docs/manager.png) for the other layouts.

## Set your office pin and test account management

Open **Start demo.cmd** for the separate [saved demo](http://127.0.0.1:8765). Use **Manager → Stores → Edit store**. Copy the decimal latitude and longitude from your store entrance in Maps, paste the pair into the coordinates field, or type each value separately. You can also request your current location. Confirm the pin visually and select 50 m or 100 m. The starter store is an example in Jubilee Hills, Hyderabad. Replace it before testing a real location.

**Team** lets managers add an employee, transfer them between stores, revoke access, restore access, reset a password or remove an enrollment. A new employee signs in with the issued ID and temporary password, changes it within one hour and then enrolls. The demo shortcut for the sample employee skips password setup. Employees with an open shift must finish it before a transfer. Demo changes are saved under `var/demo`. Use **Stop demo.cmd** to stop that instance.

| Mode | Use | Storage and restrictions |
| --- | --- | --- |
| Laptop | Fast rehearsal with a webcam | Temporary database, example roles, simulated or device location, local computer only |
| Demo | Saved examples and store editing | Separate local database, shortcuts, device location, no cloud calls |
| Local | Passwords, your own stores and test staff | Separate local database, no role shortcuts, browser location and webcam, no cloud calls |
| Production configuration | Controlled phone pilot after provisioning | HTTPS, no demo routes, verified native app required for attendance. Web access supports management and viewing records. Missing providers block attendance. |

Do not copy any test database, trial build, development key or example enrollment into a real installation. The service checks the database mode and encryption key at startup.

## Set up from source

Use Python 3.13 in the project directory. The Windows launchers do the basic installation automatically. These commands create an independent password-protected local test.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --only-binary=:all: -r requirements.txt
.\.venv\Scripts\python.exe -m shiftpin.models
.\.venv\Scripts\python.exe manage.py init --mode local --port 8766
.\.venv\Scripts\python.exe manage.py serve --mode local --port 8766 --open
```

Use `python3.13 -m venv .venv` and `.venv/bin/python` on Linux or macOS. The archive includes both verified face models and compiled Flutter web builds. The model installer checks pinned digests. A missing model is fetched from OpenCV Zoo. No Flutter SDK is needed to run those compiled web builds.

### Edit and rebuild Flutter

The verified toolchain used Flutter 3.50.4, JDK 21 and Android SDK 37.2. Use the committed dependency locks. Run the following commands sequentially in `client`.

```sh
flutter pub get --enforce-lockfile
flutter analyze
flutter test test
flutter build web --release --no-web-resources-cdn --dart-define=SHIFTPIN_TRIAL=true --output=../web-dist
flutter build web --release --no-web-resources-cdn --dart-define=SHIFTPIN_TRIAL=false --output=../web-release
```

Start the applicable Python service from the root. Opening `index.html` directly or using an independent web port will not provide the same-origin API. Only the practice build enables browser capture. Production serves `web-release` and independently rejects all trial capture requests.

### Phone access

On supported Android phones with Developer Options on, ShiftPin shows [**Turn off Developer Options to sign in**](docs/device-access.png). Select **Open settings**, turn off the main switch and return. The app checks automatically. **Check again** is also available. The notice never suspends the employee account or submits credentials. Enabling the setting while signed in ends the local session and requires a fresh sign-in.

Android 12–16 can allow personal sign-in when the main profile reports the switch off. Android 17 and later hide the setting, so ShiftPin requires a phone-wide debugging restriction for sign-in there. A different message explains an unavailable check. For face setup and recording attendance on any Android version, use an approved, managed phone. See the [Android setup](docs/DEPLOYMENT.md#android-and-google-play) and [platform limits](docs/SECURITY.md#android-sign-in-and-attendance).

On iPhone, ShiftPin checks the build, device support and screen recording. It cannot confirm the Developer Mode switch. The laptop demo and browser management interface have no phone policy check. Production attendance requires the native flow.

### What still needs a real deployment

Recording Android attendance requires organization-managed Android 12+ phones with developer features restricted, a Play-distributed build and Play Integrity. iPhone support targets iOS 15+ with production App Attest. Both use AWS Face Liveness and server-side matching. An unconfigured native build has an intentionally unusable server address. Production attendance stays blocked until the service and apps are provisioned.

Before going live, complete the physical-device, second-screen and on-site checks in the [pilot plan](docs/PILOT.md). Test genuine users across devices and lighting, measure false rejections and provide a human process for exceptions. The included server is a single-instance deployment for a measured pilot.

## Project guide

- [Local tests, outcomes and limitations](docs/TESTING.md)
- [Security decisions, privacy, threat model and sources](docs/SECURITY.md)
- [Server setup and Android / iPhone build guide](docs/DEPLOYMENT.md)
- [Physical validation and rollout checklist](docs/PILOT.md)
- [Component credits and licenses](docs/NOTICES.md)

To make a clean distribution after rebuilding and testing, run `python tools/package.py` from the project root. It verifies model files, packages source and compiled web clients, tests ZIP integrity and prints the SHA-256 checksum. It excludes accounts, real attendance, credentials, downloaded test samples, local SDKs and native binaries.
