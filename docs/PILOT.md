# Physical-device acceptance plan

The local demonstration uses public sample frames, synthetic GPS and provider responses. The following tests still require a private, approved installation. Do not connect the trial to payroll.

## Prepare the pilot

- Assign a security owner, store manager, privacy reviewer and person who can correct missed shifts manually. Agree on an alternative for employees who cannot take part in facial verification. Record the applicable notice, retention plan and who can access exported reports.
- Use an isolated database, new encryption key, real HTTPS credentials, a verified Android Play test release or iPhone TestFlight build, and a provider account with a spending limit or billing alarms. Keep real employees and attendance corrections outside the test tenant.
- Select representative devices and OS versions. Include a managed Android 12+ phone, a current phone with 16 KB pages, and an App Attest capable iPhone. Include low-end cameras, screen sizes and networks typical of the stores. Do not use a debug build to measure production behavior.
- Obtain permission from adult test participants for enrollment, genuine and negative comparisons, presentation samples and cleanup. Do not keep raw images as test evidence. Record pseudonymous case IDs, outcomes, model versions and failure categories.
- With the store manager, survey the actual point where staff report for work. Paste its exact decimal latitude and longitude, open the map preview and verify it. Record whether a neighboring store or a road overlaps the boundary. Recheck it with independent devices.

## Required scenarios

For every denial, check the employee's history and the manager's dashboard. Confirm there is no new attendance entry and no silent fallback to browser verification. A rejection should state how to recover. For each success confirm there is exactly one intended write and that no image, raw location stream or credential appears in logs or reports.

| Case | Expected outcome |
| --- | --- |
| First sign-in, expired invitation, private password | Expired temporary login is blocked. Password change is required before enrollment. |
| Wrong, expired, already used or replaced enrollment code | No new face binding. Manager checks identity again before authorizing a retry. |
| First enrollment | In-person approval, fresh location and live reference required. No shift is created. |
| Genuine employee returns | Separate live check-in and check-out on the assigned installation. Reloading preserves the correct next action. |
| Wrong participant, second visible face, unusable image | No write. Check retries and the human assistance route. |
| Consented print, photo displayed on a second phone and prerecorded video | Require rejection on each target device at enrollment and attendance. Record every false acceptance. Stop rollout on any unresolved false acceptance. |
| Outside at the start | No camera session should begin. Verify with the system camera indicator and server evidence. |
| Location services off, approximate permission, poor fix, lost signal, movement outside, phone backgrounded or camera denied | No shift saved. Verify capture ends promptly and retry is available. |
| Personal Android 12–16 phone with Developer Options on | Expect **Turn off Developer Options to sign in**. No login fields or private screens. Open Settings and return without changing anything. The notice should remain. Repeat with the shortcut unavailable and check the manual steps. |
| Same phone, switch off or untouched on a new consumer device | Expect the sign-in form automatically on return. Use the same test employee. Verify no previous credentials or reports return. Face setup and attendance still require managed devices. |
| Switch turned on while signed in | After resuming, verify the notice replaces the workspace, including any private dialog. Switch it off and sign in again. Check that the account stayed enabled. |
| Personal Android 17+ phone or unavailable status | Expect verification guidance, regardless of switch position. A redacted setting cannot authorize access. |
| Fully managed phone, release app, phone-wide restriction | Sign-in appears. A work profile or secondary user alone must fail. Confirm the fleet policy blocks access to Developer Options. |
| Administrator withdraws the debugging restriction | Test during a report, after returning from Settings and during face capture. Expect the workspace to disappear, capture to stop and no new attendance entry. Restore policy, check again and verify that sign-in is required. |
| Debug build, emulator, compromised integrity verdict or unapproved distribution | Attendance blocked. Do not weaken checks to admit a test device. |
| iPhone Developer Mode on and off | Record both results separately. An approved build can pass with Developer Mode on. Do not certify switch enforcement from App Attest. |
| iPhone simulator, wrong app identity, unsupported App Attest, unapproved location source or recording active | No attendance write. Verify the manager assistance message. |
| Different phone, reinstallation, lost phone, reset face | Manager verification and a new enrollment required. Confirm former access is revoked. |
| Store edit, employee transfer or disable while capturing | Old request rejected. Active shift prevents transfer. Disablement and re-enrollment do not rewrite history. |
| Double taps, parallel requests, expired requests, network loss at confirmation | No duplicate entries. Refresh resolves an uncertain response. |
| Provider outage, missing integrity result, low confidence, exhausted quota, server restart | No insecure fallback. An operator can use the exception process. |
| Live manager, multiple stores, midnight and overnight shift | Correct employee and store, server timestamps and daily report grouped by the check-in date. Match CSV to the database. |
| Large text, screen reader, switch controls, poor connectivity and flashing-light sensitivity | Notice and controls readable. Accessible alternative available for anyone unable to complete the check. |
| Backup restore, password reset and data deletion | No restored active sessions or invitation codes. Matching encryption key works. Deletion and retention procedures cover backups and CSV copies. |

### Survey both radii

For each store test 50 m and 100 m separately. Use independently measured positions near the pin, at the expected staff entrance, just inside the boundary, just outside it and clearly beyond it. Repeat at the start and end of the day and with varying indoor reception. Log the reported accuracy and result without retaining employee movement histories.

A position near the boundary may reasonably fail when the uncertainty margin extends outside. If reliable checks are impossible indoors, choose a surveyed verification point or add an independently authenticated on-site signal. Do not silently change a radius, accept stale fixes or present browser coordinates as proof of physical presence.

### Measure and decide

Record genuine attempts, genuine rejections, mismatched-person attempts, mismatched-person acceptances, presentations and accepted presentations. Calculate rates per device, lighting condition, location and representative user population where appropriate and authorized. Separate GPS, capture-quality, face-match, liveness and infrastructure failures. Report the denominators and uncertainty for each rate. A handful of successful samples cannot establish fraud resistance.

Measure latency distributions, concurrent shift changes, rejected entries, repeated enrollment attempts and manual interventions. Estimate cloud request volume, operational support and service-quota headroom. Set acceptance criteria before evaluating the held-out pilot. Any unexplained incorrect attendance, biometric disclosure or unresolved access issue blocks release. Document owner approval and a tested rollback. Monitor the first store privately before expanding.
