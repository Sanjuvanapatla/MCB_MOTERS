# Provisioning a private pilot

These steps are for a later approved rollout. The local trial requires none of these accounts. No repository, server, external verification service or store submission was created by running the local checks.

## Architecture and prerequisites

Use an HTTPS domain, a Linux x86-64 host, encrypted persistent storage, current Docker Engine with Compose, working DNS, clock synchronization, private credential storage and a recovery owner. The supplied configuration runs a single FastAPI worker with SQLite WAL, in-process requests and server-sent events. Do not add replicas or workers behind a load balancer. At larger scale move challenge state, rate limiting and live event delivery to shared services, migrate transactional records to a suitable database and repeat load and failure testing.

Caddy terminates HTTPS. Only ports 80 and 443 reach it. The application runs as UID/GID 10001 with a read-only image and writable data volume. Its service has an outbound network for provider calls. Only the configured proxy address can supply forwarded headers. Review network ranges, egress and pinned container digests in your environment. Never publish port 8765. Use the [server security checklist](SECURITY.md).

1. Rebuild both Flutter clients as in the [README](../README.md). Only `web-release` should enter the server image. Verify the server models with `python -m shiftpin.models`.
2. Copy `.env.example` to a host-only `.env`. Set `SITE_DOMAIN` to the bare hostname and `SHIFTPIN_TIMEZONE` to your IANA zone. Daily reports use that zone and the check-in date, including shifts that cross midnight.
3. Create a **fresh** private random 32-byte key, base64 encoded. Use an operator environment with Python dependencies installed. For example, on the intended host, run `python manage.py keygen --path /etc/shiftpin/face.key` with appropriate file permissions. The command refuses to overwrite an existing key. Point `SHIFTPIN_KEY_PATH` at that file, ensure only the server identity and administrators can read it and keep an encrypted offline copy separately. Loss of the original key prevents opening the database.
4. Use a workload identity with the minimum AWS and Google permissions below. Where necessary, overlay `compose.aws.yaml` for a shared credentials file or `compose.google.yaml` for Google Application Default Credentials. Set the corresponding `SHIFTPIN_AWS_AUTH_PATH` or `SHIFTPIN_GOOGLE_AUTH_PATH` on the host. Test read access as UID 10001. Never paste credential contents into Dart, source control, command arguments, screenshots or tickets.
5. Set the provider fields below before enabling any employee checks. When essential settings are absent, the manager UI can be used for setup while attendance remains unavailable. A health check confirms process and database access only.

## AWS Face Liveness

Select a supported, approved region after reviewing the [service endpoints and quotas](https://docs.aws.amazon.com/general/latest/gr/rekognition.html), regional data handling and the [Face Liveness API](https://docs.aws.amazon.com/rekognition/latest/dg/face-liveness-programming-api.html). Confirm the movement-and-light challenge version 2.0.0 is still supported by the service and both pinned SDKs.

- Set `SHIFTPIN_LIVENESS_REGION` and `SHIFTPIN_STREAM_ROLE_ARN`. The [server policy](../deploy/iam/server-role.json), [restricted stream policy](../deploy/iam/stream-role.json) and [trust relationship](../deploy/iam/stream-trust.json) are examples. Replace the example account, roles and region everywhere. Validate policies in your AWS account. The server role needs a separate trust policy for the selected workload.
- The service creates a session, retrieves results and assumes the narrowly scoped stream role. The app receives STS credentials with a 900-second lifetime and an additional session policy limited to starting a stream in the chosen region. No general AWS credentials belong in the client. The streaming action has no per-session resource ARN. Protect temporary tokens and monitor streaming usage. See [Rekognition IAM actions](https://docs.aws.amazon.com/service-authorization/latest/reference/list_rekognition.html).
- Set `SHIFTPIN_LIVENESS_MIN` in the accepted range 90 through 100 and `SHIFTPIN_MATCH_MIN` in [0.47, 1). These bounds are engineering constraints. Select actual values using consented pilot measurements. The former is a provider confidence score. The latter is a cosine similarity threshold. Neither is the probability of a correct identity.
- The native components use custom temporary credential providers. They require video streaming to AWS. Review [Amplify for Android](https://ui.docs.amplify.aws/android/connected-components/liveness) and [Amplify for Swift](https://ui.docs.amplify.aws/swift/connected-components/liveness) when updating SDKs.

## Android and Google Play

Use a unique application ID you control. The sample is `com.shiftpin.attendance`. Use the same ID for the Android build, Play Console and `SHIFTPIN_PLAY_PACKAGE`. The Kotlin namespace and Flutter channel name stay fixed. The client supports API 31+ and targets API 37. The checked compiler uses Android SDK 37.2 and JDK 21. Review [current Play target requirements](https://developer.android.com/google/play/requirements/target-sdk) at release time.

1. Link a Google Cloud project to Play Console and enable the [Play Integrity API](https://developer.android.com/google/play/integrity/setup). Grant server-side decode access and provide ADC for the linked project. Enable the strong device verdict, Play Protect and app access risk. Configure platform quotas for two integrity calls per successful action, plus retries. Confirm real app-licensing verdicts from the intended Play track.
2. Set `SHIFTPIN_PLAY_CERT_SHA256` to the hexadecimal SHA-256 fingerprint of the **Play app signing certificate**. The upload certificate is a different credential. Colons in the fingerprint are accepted. Set `SHIFTPIN_PLAY_MIN_VERSION` to the lowest allowed positive version code. The current server accepts one certificate. Plan certificate rotation and staged client upgrades before changing this value.
3. `SHIFTPIN_PLAY_REQUIRE_LOCATION=1` additionally requires Google's location risk field. Enable this only after confirming actual project availability. With the default `0`, an elevated risk is still rejected if reported. The native location and managed-device checks are mandatory in both cases.
4. Enroll fully managed phones in Android Enterprise for face enrollment and attendance. Use the system user and require device-wide debugging restrictions. Work profiles and secondary users are unsupported. Personal sign-in on Android 12–16 depends on the local Developer Options check. Android 17 and later require the managed restriction for sign-in. Validate both the switch and the restriction using [the pilot checklist](PILOT.md). Perform final tests with the signed managed Play release.
5. In a secure release environment supply `SHIFTPIN_UPLOAD_STORE` as an absolute path, `SHIFTPIN_STORE_PASSWORD`, `SHIFTPIN_KEY_ALIAS` and `SHIFTPIN_KEY_PASSWORD` via a secret manager. Supply the app ID and numeric Cloud project number via Gradle properties `shiftpinPackage` and `playProjectNumber`. PowerShell example from `client` follows. Replace all placeholders.

```powershell
$env:ORG_GRADLE_PROJECT_shiftpinPackage = 'your.registered.package'
$env:ORG_GRADLE_PROJECT_playProjectNumber = 'YOUR_NUMBER'
flutter pub get --enforce-lockfile
flutter build appbundle --release --build-number=1 --dart-define=SHIFTPIN_ORIGIN=https://your.real.host
```

For an Android Management API deployment, merge this [policy setting](https://developers.google.com/android/management/reference/rest/v1/enterprises.policies#DeveloperSettings) into the existing policy for your pilot group. Other management products may give the setting a different name.

```json
{
  "advancedSecurityOverrides": {
    "developerSettings": "DEVELOPER_SETTINGS_DISABLED"
  }
}
```

The policy also controls safe boot. Confirm the impact on support and device recovery first. Confirm that the fleet reports compliance, the Developer Options controls are unavailable and the effective [Android debugging restriction](https://developer.android.com/reference/android/os/UserManager#DISALLOW_DEBUGGING_FEATURES) is present on each phone model. Merely changing the user's switch does not establish this policy. ShiftPin does not manage devices itself.

Verify signatures and manifest, test the [bundle](https://developer.android.com/tools/bundletool), validate [16 KB compatibility](https://developer.android.com/guide/practices/page-sizes) on real or emulated devices, and preserve the matching R8 mapping securely. Use an approved internal Play track first. The local unsigned AAB validates that the project builds. The default server is `https://attendance.invalid` and the Play project number defaults to zero. Both prevent accidental employee use.

## iPhone and App Store

Use macOS with a supported Xcode and Flutter SDK. Build on a clean checkout. Run `flutter pub get --enforce-lockfile`, open `client/ios/Runner.xcworkspace`, select the team, update bundle IDs for Runner and tests, enable App Attest, and check the distribution entitlements and provisioning profiles. The project targets iOS 15+. Resolve the exact FaceLiveness and AWSPluginsCore Swift package references and the Flutter-generated local package. Record reviewed package resolutions.

Set `SHIFTPIN_APPLE_APP_ID` on the server to the 10-character App ID prefix, a dot and the exact bundle ID. Verify the actual prefix in the developer account. The server checks the production App Attest environment and bundled Apple root. A simulator or development attestation is expected to fail verification. Review [Apple's validation guidance](https://developer.apple.com/documentation/devicecheck/validating-apps-that-connect-to-your-server).

Run RunnerTests in Xcode. Verify launch screen, signing, permission prompts, precise location, cancellation, device restrictions, report sharing and camera return. Then build from `client` using `flutter build ipa --release --build-number=1 --dart-define=SHIFTPIN_ORIGIN=https://your.real.host`. Use a physical, supported iPhone via a private TestFlight group before any public rollout. Consult [Flutter's iOS release steps](https://docs.flutter.dev/deployment/ios).

Complete the real [Apple app privacy details](https://developer.apple.com/app-store/app-privacy-details/) and [Google Play Data safety disclosures](https://support.google.com/googleplay/android-developer/answer/10144311) including SDK behavior. Review `PrivacyInfo.xcprivacy` and all third-party manifests, data removal, consent, retention, reviewer access and organizational distribution options. Prepare a public privacy notice, support contact and reviewer instructions. A company-only app may be better suited to restricted distribution.

## Operator commands for a future approved host

From the server project directory, supply the same overlay selection on each command. The example uses both optional credential files. Omit the associated `-f` argument when using a workload identity.

```sh
docker compose -f compose.yaml -f compose.aws.yaml -f compose.google.yaml config --quiet
docker compose -f compose.yaml -f compose.aws.yaml -f compose.google.yaml build app
docker compose -f compose.yaml -f compose.aws.yaml -f compose.google.yaml run --rm --no-deps app python manage.py init --mode production
docker compose -f compose.yaml -f compose.aws.yaml -f compose.google.yaml up -d
```

Initialize the first private manager once. Restrict initial access to the pilot group. Verify `/healthz`, HTTPS redirects, certificate renewal, worker health, provider availability, session expiry, a real end-to-end transaction, live manager events and CSV output. Set alerts for storage, memory pressure, CPU, outages, provider quotas, repeated denials, unusual approvals and backup age. Redact private values. A successful health endpoint alone says nothing about AWS or phone trust.

### Backup and rollback

Use `python manage.py backup --mode production --path /data/snapshot-YYYYMMDD.sqlite3` inside the running app container with a unique destination. This uses SQLite's online backup, removes sessions and outstanding enrollment grants, expires temporary passwords and checks database integrity. Move the snapshot to protected encrypted backup storage and delete transient copies according to policy. Protect the matching encryption key separately.

Before changes, record the app image ID, lockfiles and config version and verify a restore on a separate host. For recovery, stop the app, preserve the existing database including WAL files, restore a verified snapshot in an **empty** production data directory with its original key and equivalent access controls, and start one compatible worker. Never mix old WAL files with a restored snapshot. Reconcile any actions since the snapshot with supervisors. Issue new invitations as needed. Keep a paper or supervised exception process during recovery.
