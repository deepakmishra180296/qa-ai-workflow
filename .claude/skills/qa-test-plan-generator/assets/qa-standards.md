# QA Team Standards

These standards apply to every test plan in this folder, whatever the product or industry. A plan only repeats a standard when its product needs something different. Update this file when the team agrees a change, since every plan points to it.

## Defect severity

| Severity | Meaning | Example |
|---|---|---|
| S1 Critical | A crash, data loss, a security or privacy breach, a safety risk, or a P0 flow blocked with no workaround. | A record is saved against the wrong person. |
| S2 Major | A core function is broken or gives a wrong result, but a workaround exists. | A calculated total is wrong but can be corrected by hand. |
| S3 Minor | A secondary function misbehaves and few users are affected. | Sorting by "newest" ignores items added today. |
| S4 Trivial | A cosmetic or wording problem with no effect on function. | A button label is misaligned on one screen size. |

## Defect priority

Defect priority uses Urgent, High, Medium, and Low. Feature priority in a test plan uses P0 to P3, so the two scales never get mixed up.

| Priority | Meaning |
|---|---|
| Urgent | Fix now. It blocks testing or the release. |
| High | Fix in the current sprint or before release. |
| Medium | Fix in the next planned release. |
| Low | Keep in the backlog. |

## Triage and response times

Triage runs daily during a test cycle with the QA lead, the product owner, and the engineering lead.

| Severity | First response | Fix target | Retest |
|---|---|---|---|
| S1 | Within 2 business hours | Within 24 hours | Same day as the fix |
| S2 | Within 1 business day | Within the sprint | Within 1 day of deployment |
| S3 | Within 2 business days | Next sprint | Next regression run |
| S4 | Weekly triage | Backlog | When convenient |

## What every bug report needs

- A one-line title that names the area and the symptom.
- Environment, build ID, browser or device, user role, and feature flags.
- Numbered steps to reproduce, and how often the bug reproduces (for example, 3 out of 3).
- Expected and actual result, with the requirement ID from the test plan's feature catalogue.
- A screenshot or a short screen recording.
- For UI and network issues, a HAR file with tokens and personal data removed.
- The browser console log.
- For automated test failures, the test runner's trace or log file.
- For API issues, the request, the response, and the correlation ID.

## Defect lifecycle

New, Triaged, In Progress, Ready for QA, Verified, Closed. A defect can also be Reopened when the retest fails, Deferred by a product decision with a target release, or Rejected as a duplicate or "cannot reproduce" with evidence. Only QA moves a defect to Verified or Closed.

## Browsers and devices

Replace this matrix in a plan for a product without a web interface, such as a native app, a device, or an API-only service.

| Platform | Browser | Coverage |
|---|---|---|
| Desktop | Chrome, latest two versions | Full regression |
| Desktop | Safari, Firefox, Edge, latest version | Smoke tests and P0 journeys |
| Mobile | Safari on the latest two iOS versions | P0 journeys and layout |
| Mobile | Chrome on the latest two Android versions | P0 journeys and layout |

## Test data and privacy

- Non-production environments use synthetic data only. Production data, including personal, health, or financial records, is never copied without an approved masking process.
- Test emails use the reserved `example.com` domain. Integrations use sandbox accounts and test credentials, never live ones.
- Tokens, cookies, and personal data are removed from HAR files, logs, traces, and screenshots before they are attached to a bug.
- Each automated test creates its own data through the API with a unique prefix, and removes it afterwards. Shared accounts are not used in parallel runs.

## General entry and exit criteria

**Start testing when** the build is deployed to the QA environment, the smoke suite passes, test data is seeded, and every Critical gap in the plan is answered or formally accepted.

**Pause testing when** a blocker stops 30% or more of the planned P0 and P1 testing, or the test environment is down for more than four working hours. Testing resumes once the fix is deployed and the smoke suite passes again.

**Ready to release when** every P0 feature is verified, at least 95% of P1 checks pass, no S1 defects are open, no S2 defects are open without a product waiver, and the automated regression suite is green on the release candidate.
