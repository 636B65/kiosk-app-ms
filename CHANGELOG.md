# Changelog

All notable changes to this project are documented here. Versions follow
[Semantic Versioning](https://semver.org/); the newest `## [x.y.z]` heading is
what `release.yml` tags and publishes.

## [1.1.13] - 2026-12-31

### Changed

- Update FastAPI from 0.168.4 to 0.168.5 in services and fuzz tests, and psycopg from 3.3.10 to 3.3.11.
- Refresh the Python base image and ClusterFuzzLite builder image.

## [1.1.12] - 2026-12-29

### Fixed

- Sync [kiosk-app v1.6.8](https://github.com/636B65/kiosk-app/releases/tag/v1.6.8).
  Username suggestions no longer cover the payment lookup button or reappear
  after the customer submits a search.
- Update FastAPI to 0.168.4 in the services and fuzz tests and refresh the
  fuzz builder image.

## [1.1.11] - 2026-12-23

### Fixed

- Make stock cancellation final before contacting the catalog. A lost
  cancellation response can no longer leave a sale with its stock restored.
- Wait for a healthy catalog before rolling out the order service in Argo CD
  production syncs. For manual deployments, update the catalog first.
- Sync [kiosk-app v1.6.7](https://github.com/636B65/kiosk-app/releases/tag/v1.6.7)
  and use the browser time zone for monthly and weekday purchase statistics.

## [1.1.10] - 2026-12-23

### Fixed

- A checkout that fails after the stock was reserved always gives it back. Before, the
  products stayed reserved when the catalog's answer timed out or the order service
  stopped before it had written the order.
- Delivered events are deleted from the `outbox` tables after 7 days; they were kept forever.

### Upgrade

- Deploy the catalog service before the order service. The new `stock_reservations` table
  is created at startup. Stock lost to earlier failed checkouts is not restored; correct
  it with an inventory count.

## [1.1.9] - 2026-12-23

### Changed

- Update FastAPI from 0.168.1 to 0.168.3, Uvicorn from 0.57.0 to 0.58.0,
  python-multipart from 0.0.34 to 0.0.37 and PyYAML from 6.0.4 to 6.0.5.
- Refresh the Python 3.12 and PostgreSQL 16 base images.

## [1.1.8] - 2026-12-23

### Security

- Wrong customer PINs sent at the same moment are now all counted. Before,
  parallel guesses could share one attempt and so slip past the lock after five.
- A failed backup no longer writes the database password to the log. `pg_dump` gets
  it through the environment, not in its arguments.

### Fixed

- Backups work when the Postgres password contains `/`, as passwords made with the
  former `openssl rand -base64` command in the README often did.
- Admins stay signed in while the auth service restarts: other services answer 502
  instead of 401, and the public kiosk keeps working.
- Two orders with the same products in a different order can no longer deadlock in Postgres.
- Ported from [kiosk-app v1.6.6](https://github.com/636B65/kiosk-app/releases/tag/v1.6.6):
  times in the browser's time zone, customer statistics without cancelled orders, cart
  prices that follow price changes, a safe user form, clear errors when renaming a
  category, and no inherited delivery history on new products.

## [1.1.7] - 2026-12-19

### Fixed

- Update all nine kiosk image tags when tracking a release, even if the
  production overlay skipped an earlier version. Production sync stays manual.

### Changed

- Sync through [kiosk-app v1.6.5](https://github.com/636B65/kiosk-app/releases/tag/v1.6.5).
  Update FastAPI to 0.168.1, Uvicorn to 0.57.0 and nginx to 1.31.11.
  Refresh the fuzzing base image.

## [1.1.6] - 2026-12-15

### Fixed

- Use the same UTC payment deadline as checkout for overdue warnings
  and demo purchases, even when the browser uses another time zone.

## [1.1.5] - 2026-12-15

### Fixed

- Save stock restoration requests with order cancellations and queue them
  after failed order writes. The catalog now recognizes retries by operation
  ID so the same request cannot restore stock twice.

## [1.1.4] - 2026-12-10

### Security
- Python dependencies: **fastapi 0.165.0 -> 0.165.2**, **sqlalchemy 2.1.9 -> 2.1.10**,
  **pydantic-settings 2.16.3 -> 2.16.4**, **bcrypt 5.0.0 -> 5.1.0** (runtime and dev lock files;
  the fuzz requirements get the same fastapi). `pip-audit` reports no known vulnerabilities.
- Current ClusterFuzzLite base image; CI: actions/setup-node 7.2.0.

### Tests
- 63 tests (unchanged).

## [1.1.3] - 2026-12-04

### Changed
- Ported from kiosk-app v1.6.2 ([release notes](https://github.com/636B65/kiosk-app/releases/tag/v1.6.2)),
  a patch release that rebuilds on the current `python:3.12-slim` and `nginx:alpine` base images;
  the frontend is synced (unchanged). Nothing to port: kiosk-app-ms has used the same base image
  digests since 1.1.1.

## [1.1.2] - 2026-12-03

### Changed
- Ported from kiosk-app v1.6.1 ([release notes](https://github.com/636B65/kiosk-app/releases/tag/v1.6.1)),
  a patch release with dependency updates only; the frontend is synced (unchanged). Nothing to
  port in the backend: kiosk-app-ms already ships uvicorn 0.55.0 (since 1.1.1) and uses httpx
  0.29.0 rather than kiosk-app's httpx2 test client.

## [1.1.1] - 2026-12-03

### Security
- Rebuilt on the current base images: `python:3.12-slim` for every service, `nginx:alpine` for
  the frontend/gateway, and the ClusterFuzzLite base image.
- Python dependencies: **uvicorn 0.54.0 -> 0.55.0**, **httpx 0.28.1 -> 0.29.0** (runtime and dev
  lock files); `pip-audit` reports no known vulnerabilities.

## [1.1.0] - 2026-11-25

### Added
- Ported from kiosk-app v1.6.0 ([release notes](https://github.com/636B65/kiosk-app/releases/tag/v1.6.0)),
  a minor release; the frontend is synced and the whole backend is ported:
- **Purchases and the store balance.** The order service owns `purchases` (`/api/purchases`, a
  batch can be entered with any earlier date and edited or deleted later, audited as
  `purchase.*`). The report service computes the **store balance** from the order, purchase and
  extra-payment rows (`GET /api/reports/balance`, `summary.store_balance`, `store_balance` and
  `purchases` sections in the CSV): *paid orders + extra payments - purchases*, with the projected
  balance if everybody pays and plus / minus / even once nobody owes anything. Shrinkage is taken
  from the catalog's counts and is shown next to the extra payments (information only).
- **Extra payments.** `POST /api/customers/{u}/extra-payment`, `/api/extra-payments` (list, delete)
  and `reset-payment` with an optional `{"extra_amount", "note"}` body (no body still works). The
  customer service sends the extra amount in the same call that settles the orders, so the order
  service books both in one transaction. An extra payment is store income, never customer credit.
- **Pay screen.** The settings service has the new settings `payment_methods` and
  `pay_instructions`, validates and canonicalises them on save, and accepts QR code uploads
  (`POST /api/settings/payment-qr`). Unlike the monolith, which keeps the QR files in its image
  folder, the images are stored in the settings database (no extra volume, included in the
  Postgres backup) and served publicly at `/api/images/pay-*`; the gateway sends that prefix to
  the settings service and every other `/api/images` path to the catalog.

### Tests
- 63 tests (50 integration; new `tests/integration/test_money.py`: purchases, the balance as paid
  + extra - purchases incl. paid -> pending/cancelled, plus/minus/even, extra payments are no
  customer credit, shrinkage coverage, summary and CSV, payment method validation, QR upload,
  serving and cleanup). The route sweep and the gateway table cover the new routes.

## [1.0.4] - 2026-11-24

### Security
- **nginx 1.31.9 -> 1.31.10** in the frontend/gateway image: CVE-2026-132779 (excessive CPU
  with `ssl_early_data`; the gateway does not terminate TLS, but upgrade anyway) and CPU
  hogging with SSL connections to backends.
- **Python 3.12.15 -> 3.12.16** in every service image, **Postgres 16.15 -> 16.16**
  (compose and Kubernetes), current ClusterFuzzLite base image, github/codeql-action 4.39.5.
- The Python dependencies are already current; `pip-audit` reports no known vulnerabilities.

### Fixed
- Scorecard workflow: `ossf/scorecard-action` pinned back to v2.5.0, because the published
  v2.6.0 image is missing from ghcr.io (the job failed at `docker pull`). Dependabot skips
  2.6.0 only.

### Changed
- Ported from kiosk-app v1.5.4 ([release notes](https://github.com/636B65/kiosk-app/releases/tag/v1.5.4)),
  the same base-image update; nothing else to port.

## [1.0.3] - 2026-11-21

### Changed
- Ported from kiosk-app v1.5.3 ([release notes](https://github.com/636B65/kiosk-app/releases/tag/v1.5.3)),
  a patch release: customer PINs with a trailing newline are rejected. That fix was found
  here and has been in kiosk-app-ms since 1.0.2 (customer-service `pins.py` and the PIN flow
  test), so there's nothing new to port. This release only records that kiosk-app-ms is
  in step with kiosk-app 1.5.3. The frontend is unchanged.

## [1.0.2] - 2026-11-21

### Security
- **nginx 1.30.6 -> 1.31.9** in the frontend/gateway image. 1.31.9 fixes, among others,
  CVE-2026-123007 (HTTP/2 flow-control overflow), CVE-2026-123633 / CVE-2026-121810
  (HTTP/2 and HTTP/3 use-after-free), CVE-2026-125283 (`try_files` + `alias` buffer
  overflow), CVE-2026-123634 (resolver use-after-free) and CVE-2026-120967 (stream SNI).
  `nginxinc/nginx-unprivileged` had no build with these fixes, so the image is now built
  on the official `nginx:alpine` and made unprivileged in our Dockerfile. It still runs as
  uid 101 on port 8080, with pid and temp files in `/tmp`, so deployments are unchanged.
- Every image applies the OS security updates published after its base image was built
  (`apt-get upgrade` / `apk upgrade` at build time).
- Python: fastapi 0.165.0, SQLAlchemy 2.1.9, pydantic 2.14.4, python-multipart 0.0.34 and
  refreshed transitive locks (`pip-audit`: no known vulnerabilities); dev: ruff 0.17.6,
  pyyaml 6.0.4.
- Postgres 16 pinned to the current `postgres:16-alpine` digest (compose and Kubernetes).
- Actions: ossf/scorecard-action 2.6.0, github/codeql-action 4.39.4.

### Fixed
- **Customer PINs with a trailing newline were accepted** (`"1234\n"` passed the 4-8 digit
  rule because `$` matches before a final newline). Such a PIN could never be entered at the
  kiosk again, which locked the customer out until staff reset it. The check now requires
  the whole value to be digits (`re.fullmatch`). Found by the new ClusterFuzzLite PIN fuzzer.

### Changed
- Ported from kiosk-app v1.5.2 ([release notes](https://github.com/636B65/kiosk-app/releases/tag/v1.5.2)),
  the same security patch release. The frontend code is unchanged; the backend changes
  (lock files, image updates) are covered above. The e2e Playwright bump has no
  counterpart here.

## [1.0.1] - 2026-11-18

### Changed
- Ported from kiosk-app v1.5.1 ([release notes](https://github.com/636B65/kiosk-app/releases/tag/v1.5.1)),
  a patch release with supply-chain hardening only. The frontend is unchanged. The
  hash-locked dependencies, digest-pinned base images, provenance attestations,
  Scorecard, CodeQL, ClusterFuzzLite and the MIT license were already in place here.
- New fuzz targets ported from kiosk-app's: customer PIN validation (in
  `fuzz_usernames.py`) and request payloads for orders, products, stock counts and
  users (`fuzz_schemas.py`).
- Since 1.0.0: OpenSSF Scorecard and supply-chain hardening, the *Track kiosk-app*
  workflow with Semantic Versioning, `pg_dump` from Debian, and Dependabot updates
  (fastapi 0.163.1, psycopg, pydantic-settings, ruff).

## [1.0.0] - 2026-11-11

First release of the kiosk as microservices (a rewrite of
[kiosk-app](https://github.com/636B65/kiosk-app) 1.x for Kubernetes).

### Services

- **auth-service**: admin users, login with per-IP rate limiting, JWT issuing,
  token introspection for the other services (password changes revoke tokens).
- **catalog-service**: categories, products (weekly specials, barcodes, cost
  prices hidden from the public, images), deliveries (restocks), inventory
  counts, and the atomic all-or-nothing stock reservation used by checkout.
- **customer-service**: customers, username rules, PINs (Argon2id over a
  peppered HMAC, lockout after 5 wrong PINs), public lookup with history/stats/
  favorites, reset payment, reset PIN, self-mark-paid.
- **order-service**: tab checkout (PIN -> overdue check -> stock reservation ->
  order), status changes with compare-and-set, stock restored on cancel,
  per-customer statistics and settlement.
- **settings-service**: store-wide settings (currency, payment due date, kiosk
  idle reset, barcode scanning, backup schedule).
- **audit-service**: the audit log, fed by every service through a
  transactional outbox.
- **report-service**: summary, margins, top products/customers, sales by day,
  shrinkage, reorder suggestions and the CSV exports (sales or paid basis).
- **system-service**: aggregated `/api/health`, the admin System page and
  backups (`pg_dump` of every service database into one archive, scheduled).
- **frontend**: the unchanged vanilla-JS kiosk/admin UI served by nginx, which
  is also the API gateway routing `/api/*` to the services.

### Platform

- Kustomize base with a dev and a prod overlay, Argo CD Applications and an
  ApplicationSet, NetworkPolicies, non-root pods with read-only root
  filesystems, liveness/readiness probes.
- One Postgres StatefulSet with a database per service (swap for a managed
  database by changing `DATABASE_URL`).
- docker compose stack for local development; GitHub Actions CI (lint, 40
  in-process integration tests across all services, manifest validation,
  image builds, compose smoke) and image publishing to GHCR. 53 tests in all.
- Track kiosk-app: a daily workflow follows kiosk-app releases (ported: v1.5.0)
  and opens a PR with the synced frontend and the backend diff to port.
