# Gap probes by concept

`prepare.py` prints a concept's probes only when the PRD contains at least three of its triggers. Probes add checks that the sweeps in SKILL.md don't already cover. Add a concept with a `## name`, a `Triggers:` line, and short bullets.

## money
Triggers: price, payment, fee, charge, refund, invoice, billing, cost, discount, tax, currency, claim, reimburs, wallet, payout
- Who computes each amount (the app or a provider), and whether the two agree.
- The order fees, discounts and tax apply in, and any exemptions.
- Duplicate charges from a retry or a double submit.

## access
Triggers: login, sign in, password, role, permission, admin, otp, mfa, sso, session, access, authoris, authoriz
- Session expiry, lockout, account recovery, and access after a role is removed.

## time
Triggers: schedule, deadline, expir, sla, reminder, daily, weekly, monthly, time zone, appointment, slot, window, retry, cut-off, shift
- Daylight-saving changes, and dates at month or year end.
- Reminders that fire inside a minimum duration or after the event they warn about.

## data
Triggers: personal, pii, phi, patient, gdpr, hipaa, retention, retain, delete, export, audit, record, history, privacy, sensitive, anonymi, consent
- Masking, export and download of personal data.
- Imports, migration and duplicate records.

## integrations
Triggers: api, webhook, integration, third-party, sync, import, provider, gateway, hl7, fhir, edi, sftp, callback, queue
- Each external system's owner, and whether QA uses a sandbox or a mock.
- What the user sees during a timeout or outage.

## workflow
Triggers: status, state, approv, reject, workflow, queue, assign, escalat, notif, pending, transition, cancel, on hold
- Who or what moves an item between states.
- Two changes at the same time, and which one wins.
- Notifications: trigger, recipient, channel, and duplicates.

## devices
Triggers: mobile, offline, scan, barcode, qr code, gps, location, device, tablet, kiosk, printer, camera, charger, sensor, firmware
- Sync conflicts after reconnecting.
- Scan, location and sensor accuracy, and the fallback when they fail.
- Firmware or remote commands sent while the device is in use.
- Supported devices, OS versions and screen sizes.
