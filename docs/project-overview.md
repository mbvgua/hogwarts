# Sowcrates — Product Scope and Roadmap

**Purpose of this document.** This is the full product vision for Sowcrates, the farm management system for pig production. The original vision document listed a large feature set across four modules: the web application, business logic, machine learning, and IoT hardware. Building all of that at once was not realistic, so the scope was cut down to a lean Minimum Viable Product focused on record-keeping — animal tracking and financials.

This document picks up where that cut was made. It takes everything in the original vision, works out what is still outstanding against the code that actually exists, and separates the remainder into two parts:

- **Part 2 — MVP.** The work needed to close out version 1. This is everything in the vision document that falls inside the agreed MVP boundary and is not yet finished.
- **Part 3 — TODO.** Everything deliberately deferred: the breeding and health modules, the machine learning pipeline, and the IoT and hardware layer.

---

## Table of Contents

1. [Current State](#current-state)
2. [MVP — Remaining Work](#mvp-remaining-work)
3. [TODO — Post-MVP](#todo-post-mvp)
4. [Sequencing and Priorities](#sequencing-and-priorities)
5. [Explicitly Out of Scope](#explicitly-out-of-scope)

---

## 1. Current State

### 1.1 What is already built

The following is implemented, tested, and working today. It is recorded here so the MVP list in Part 2 is not mistaken for a from-scratch plan.

**Accounts and access**

- Registration, login, and logout with signed session cookies.
- Passwords hashed with bcrypt. No plaintext password is ever stored.
- Role-based access control with `admin` and `farmer` roles, enforced server-side on every protected route.
- Per-user data isolation: animals, weight logs, images, expenses and revenues belong to the account that created them. A farmer sees only their own records; an admin can see across all farms.
- An admin area for listing users, changing a role, deactivating an account, and deleting an account.
- Self-service account management: signed-in users can update their username and email, change their password after confirming the current one, upload or remove a profile picture, and delete their own account.
- Profile pictures are stored in S3-compatible object storage, with a default avatar used when none has been uploaded.
- Custom `403`, `404`, and `500` error pages, with JSON responses returned when the caller asks for JSON.

**Herd and animals**

- Unique ear tag numbers with an optional nickname.
- Animal profiles capturing breed, sex, birth date, acquisition date, source, and current status.
- Status values of `active`, `sold`, `culled`, and `deceased`.
- Periodic weight logs per animal, with average daily gain derived at read time from the preceding log rather than stored.
- A denormalised `current_weight` column kept in step by the service layer, so the animal list does not need a correlated subquery per row.
- Pen and barn assignment, and age in days computed from the birth date.
- Create, edit, and delete flows for both animals and individual weight logs.
- An image gallery per animal with upload and delete flows; the most recent image is used as the animal's profile picture.

**Financials**

- Categorized expenses: feed, veterinary and medication, labor, utilities, maintenance, and other.
- Revenue from live animal sales, breeding stock, carcass and meat, manure, and other outputs.
- Optional attribution of any expense or revenue entry to a single animal.
- All money stored as exact decimals through a custom `Money` column type, never as floating point.
- A validation rule that rejects zero and negative amounts, since a negative expense would silently behave like revenue and corrupt the profit figure.
- A profitability page with headline profit and loss, margin percentage, spend broken down by category, income broken down by source, and a month-by-month series.
- Date range filtering across the whole page, plus a recent-transactions list and a dashboard summary.

**Platform**

- A layered structure that keeps routes, business logic, and validation separate: controllers hold the HTTP concerns, services hold the logic, schemas hold the Pydantic models and the domain enums, and database models hold the tables.
- Settings loaded from `.env` through `pydantic-settings`, free of filesystem side effects so tests can repoint the database before anything is imported.
- PostgreSQL in production (hosted on Neon) and SQLite for local development and tests, both accessed through async SQLAlchemy.
- Schema evolution managed with Alembic. The initial revision captures the existing tables, and `make migrations` applies the current head.
- SCSS stylesheets compiled to CSS by `scripts/styling.py` using the globally installed Dart Sass binary (`sass`).
- Compiled CSS committed to the repository, so a fresh clone runs without a build step.
- A seeding script that creates the first accounts and can optionally populate a plausible year of demo animals, weight logs, expenses, and sales.
- A test suite of 360 tests across authentication, animals, financials, the finance service, the dashboard, and admin user management.

**Interface**

- Server-rendered Jinja2 templates styled with Tailwind CSS (CDN) plus a compiled
  component stylesheet: a public landing page, a signed-in dashboard, and a
  responsive off-canvas sidebar on mobile.
- One-shot flash messages rendered as dismissible toasts, and a print stylesheet for the financials page.

**Deployment and storage**

- Deployed on Vercel as a Python serverless function; `vercel.json` rewrites every route to `api/index.py`.
- Runtime configuration (database URL, session signing key, S3 credentials, cookie flags) is supplied through environment variables, with `.env-example` as the checked-in template.
- Profile and animal images are validated, processed with Pillow (EXIF-corrected, resized to 300x300, converted to WebP), and stored in a Neon S3-compatible bucket under random filenames. Replacing or deleting an image removes the old stored object.

### 1.2 Honest assessment of the gaps

Two limitations are worth stating plainly, because they shape the MVP priorities.

**Audit logging is absent.** The application writes nothing to a structured log and records no history of who changed what. When two people share an account or a user disputes an entry, there is no way to answer the question.

**Money is recorded but not fully analysed.** Expenses and revenues can be attributed to an animal, but the application never actually computes what an individual animal cost or earned. The link exists in the schema and is simply not yet used for reporting.

### 1.3 Status legend

| Marker      | Meaning                                                  |
| ----------- | -------------------------------------------------------- |
| Done        | Implemented, tested, and working.                        |
| Partial     | The foundation is in place but the item is not finished. |
| Not started | Not begun.                                               |

---

## 2. MVP — Remaining Work

Everything in this part sits inside the agreed MVP boundary of authentication, animal records, and financials. None of it requires IoT hardware or machine learning.

### 2.1 Platform foundation

These items are unblocking: until they are done, the rest of the MVP is built on a base that cannot safely evolve or be operated.

#### 2.1.1 Database migrations with Alembic

**Status:** Done.

**What it is.** Alembic is the schema version control system for the application. It replaces the earlier pattern of creating tables at startup, and provides a linear, ordered history of schema changes with an explicit "current revision" pointer stored in the database itself.

**Why it matters.** Before this, adding a column meant wiping the database. That was survivable during development on a throwaway SQLite file and completely unacceptable on a farm's live records. Migrations turn the schema from an accident into a managed artefact.

**Delivered:**

- Alembic is configured against `src/database/config.py`, and the initial revision reproduces the existing tables exactly.
- Startup no longer calls `create_all`; the schema is applied as a deployment step with `alembic upgrade head` (or `make migrations`).
- Production runs on PostgreSQL, while SQLite remains the zero-configuration local and test database.

#### 2.1.2 Structured logging and audit trail

**Status:** Not started.

**What it is.** Two complementary things. Structured application logging, where every request, error, and background job emits a machine-readable record with a request id attached. And an audit trail, a set of database tables recording who performed which action on which record and when.

**Why it matters.** This is a shared system holding money records. When a figure looks wrong, the first question is always _who changed this and when_, and today there is no answer. The audit trail also gives the admin a view of activity without granting blanket access to every table.

**Done when:**

- A logging configuration exists with sensible levels, timestamps, and a request id that follows the user through every log line for that request.
- Audit records are written for every create, edit, and delete across animals, weight logs, expenses, revenues, and user accounts, capturing the actor, the action, the target record, and the timestamp.
- An admin-only page lists recent activity and filters it by actor, action type, and date.
- Audit writes happen in the same transaction as the change they describe, so a rolled-back change leaves no phantom audit entry.

#### 2.1.3 Password reset flow

**Status:** Not started.

**What it is.** A forgotten-password flow built on time-sensitive single-use tokens delivered by email. The user requests a reset, receives a link, sets a new password, and the token is invalidated.

**Why it matters.** This is the most common real-world support request for any application with passwords, and it is currently impossible to satisfy without direct database access. For a system whose users are busy farm workers, it is close to a requirement for the product being usable at all.

**Done when:**

- A reset request generates a cryptographically random, hashed-at-rest, single-use token that expires after a defined window.
- Tokens are stored hashed, so a database leak does not hand an attacker usable reset links.
- Submitting a token marks it consumed; replaying it fails.
- An email is sent through a pluggable provider interface, with a development mode that logs the link instead of sending mail.
- Rate limiting is applied per user and per source address to stop the endpoint being used to spam a mailbox.

#### 2.1.4 Two-factor authentication

**Status:** Not started.

**What it is.** A second verification step after the password, based on time-based one-time codes from an authenticator application. A user enrols by scanning a QR code, stores recovery codes, and is required to supply a valid code at each login.

**Why it matters.** The application's roles are meaningful — an admin can deactivate every other user and delete records — and a password alone is a weak perimeter for that level of authority.

**Done when:**

- An admin can require two-factor authentication for their own account, with the authenticator enrolment flow completed.
- Codes are verified with a small allowed time window to tolerate clock drift, and codes cannot be replayed within that window.
- Recovery codes are generated once, stored hashed, and single-use.
- Recovery codes can be regenerated, and doing so invalidates the previous set.
- A recovery code is consumed only on successful use, and the full set can be reissued if every code is exhausted.

#### 2.1.5 Session management hardening

**Status:** Partial. A signed session cookie with a configurable lifetime already exists; idle timeout and rotation do not.

**What it is.** The remaining session controls: an idle timeout that ends a session after a period of inactivity regardless of total lifetime, an absolute lifetime that caps how long a session can survive, and session rotation on privilege change so that a session identifier captured before login cannot be replayed afterwards.

**Why it matters.** The current eight-hour sliding window means a forgotten browser on a shared farm computer stays authenticated all day. Idle timeout is the control that closes that gap.

**Done when:**

- An idle timeout ends the session after a configurable period of inactivity, and the timer resets on each request.
- An absolute maximum lifetime is enforced independently of the idle timer.
- The session identifier is regenerated on login and on logout, and the previous value is invalidated.
- Logging out invalidates the session server-side rather than only clearing the cookie.
- Cookie flags are configured for the deployment target, with `Secure` and `HttpOnly` enabled and `Secure` required once served over TLS.

#### 2.1.6 Profile picture upload

**Status:** Done.

**What it is.** Profile picture upload, storage, and removal for the signed-in user. The account page exposes upload and delete controls, images are validated and processed before being stored in S3-compatible object storage, and the default avatar is used when no picture exists.

**Why it matters.** The scaffolding was built deliberately, with uploaded media separated from shipped assets so backups and deployments stay simple.

**Delivered:**

- Uploads are size-checked and decoded with Pillow; a rejected file never reaches storage.
- Images are EXIF-corrected, resized to 300x300, converted to WebP, and given a random UUID filename, so the original filename is never used as a path.
- Upload failures return a flash message rather than leaving the user with a broken avatar, and the previous file is removed after the new reference is committed.
- Deleting a picture clears the database reference, removes the stored object, and falls back to the default avatar.

#### 2.1.7 End-to-end test coverage

**Status:** Partial. Manual end-to-end flows have been exercised against the deployed application. The unit and integration suite is strong, but there is no automated headless-browser harness or CI job in the repository.

**What it is.** Browser-level tests that drive the real application through a browser: log in, create an animal, add a weight log, record an expense, and confirm the dashboard reflects it.

**Why it matters.** The existing tests verify each piece correctly. They cannot catch the failures that live between the pieces — a form that submits a field the controller does not read, a template referencing a context variable that is never passed, a redirect loop after login.

**Done when:**

- A headless browser harness runs in CI.
- Happy paths are covered for login, animal creation, weight logging, expense and revenue entry, and the dashboard.
- At least one test per RBAC boundary confirms that a `farmer` account cannot reach admin functionality.
- Tests run against the same seeded database as the existing suite, so failures point at behaviour rather than fixture drift.

Manual verification currently covers the happy paths; the automation and RBAC-boundary items above remain outstanding.

#### 2.1.8 Containerisation

**Status:** Not started.

**What it is.** Dockerfiles and a Compose file for the application and Postgres, plus a documented deployment path.

**Why it matters.** The application depends on a live database. Delivering it as a defined set of containers is what makes it installable on a farm machine that does not have a Python toolchain, and it makes rollback a matter of re-running an earlier image.

**Done when:**

- An application image and a Postgres image are defined, with a Compose file that starts both and a health check that gates the application on the database.
- Secrets are supplied through environment variables, never baked into an image layer.
- Data lives in a named volume, so rebuilding an image does not destroy records.
- A containerised application passes the full test suite.

### 2.2 Herd records

The animal module is functional. These items complete it.

#### 2.2.1 Body condition scoring

**Status:** Not started.

**What it is.** A simple ordinal score per animal per weigh-in, recorded alongside the weight.

**Why it matters.** Weight alone is an incomplete picture. An animal that is not gaining weight at an expected rate may still be at a good body condition, while one that is growing can still be over-fat. The score is what turns a weight into a management decision.

**Done when:**

- A score is captured on each weight log, on a fixed documented scale.
- The animal detail page shows the score history as a trend alongside the weight history.
- Animals whose score has fallen below a threshold are surfaced on the dashboard as needing attention.

#### 2.2.2 Pen transfer history

**Status:** Partial. The current pen is stored; history is not.

**What it is.** A movement table recording every transfer of an animal between pens and barns, with a timestamp, so the animal's location over time can be reconstructed.

**Why it matters.** Mixing is how disease spreads and how feed is double-counted. Without movement history, there is no way to answer "which animals were in Pen B last month, and does the illness match that".

**Done when:**

- Moving an animal between pens writes a movement record rather than only overwriting the current pen.
- The animal detail page shows the full movement history.
- Movements can be filtered by pen over a date range, so a pen's occupancy on any given day can be reconstructed.

#### 2.2.3 Stocking density

**Status:** Not started.

**What it is.** A view of animals per pen, compared against a configurable maximum per pen or per unit area.

**Why it matters.** Overcrowding is one of the most common causes of the respiratory problems and tail biting this system is meant to help prevent. Density is a number, and a number can be alerted on.

**Done when:**

- Each pen has a capacity that can be set and edited.
- Pen occupancy is displayed as both an absolute count and a percentage of capacity.
- Pens over capacity are highlighted on the dashboard and in the pen list.

#### 2.2.4 Animal list export and search

**Status:** Partial. The list renders; it does not export, and filtering is basic.

**What it is.** Filtering by status, pen, and sex; free-text search over tag and nickname; and export of the filtered result to CSV.

**Why it matters.** This is the screen a user works from daily. When a physical tag is read off an animal, finding that animal in the system should take one search, not a scroll.

**Done when:**

- Filters for status, pen, and sex can be combined and are reflected in the URL, so a filtered view can be bookmarked or shared.
- Free-text search matches tag number and nickname.
- The filtered result exports to CSV.
- Filter state survives a page reload.

### 2.3 Financials

The ledger is functional. These items turn recorded transactions into decisions.

#### 2.3.1 Per-animal costing

**Status:** Partial. The attribution column exists on both tables; no per-animal figure is computed.

**What it is.** A profit and loss statement per animal, summing expenses attributed to that animal against revenues attributed to it, and presenting the margin.

**Why it matters.** This is the payoff of the existing `animal_id` column on both tables. Right now a farm can tell you the herd is profitable overall but cannot tell you which animals to keep. Per-animal margin is what separates a record-keeping system from a management tool.

**Done when:**

- An animal's attributed expenses and revenues are totalled into net margin, with the currency and the calculation shown transparently.
- Unattributed expenses are reported explicitly rather than silently disappearing, so the reader can tell the difference between "this animal cost nothing" and "nothing was assigned".
- The animal detail page shows cost per kilogram of weight gained alongside revenue.
- A farm-level report ranks animals by margin, making the unprofitable ones obvious.

#### 2.3.2 Feed cost per kilogram of gain

**Status:** Not started.

**What it is.** For an animal with recorded weight logs, dividing attributed feed spend by weight gained over the same period to give a cost per kilogram of growth.

**Why it matters.** This is the single most important efficiency number in pig production, and it falls directly out of two things the system already stores: weight logs and feed expenses.

**Done when:**

- Feed cost per kilogram is computed per animal and per group, over a selectable date range.
- The calculation is derived at read time from existing data, with no new stored column to keep in step.
- Animals without sufficient weight history are excluded from the figure and reported as excluded, rather than shown as zero.

#### 2.3.3 Period comparison

**Status:** Partial. Date range filtering exists; comparison against a prior period does not.

**What it is.** Showing the current period's totals next to the immediately preceding period of equal length, with the absolute and percentage change.

**Why it matters.** A single number tells you where you are; the change tells you whether you are heading the right way. "Feed spend is 1,200" means nothing on its own, while "feed spend is 1,200, up 18% on last month" is actionable.

**Done when:**

- Any date-ranged view can be compared against the equivalent preceding window.
- Absolute and percentage deltas are shown for revenue, expenses, and margin.
- A negative movement is styled distinctly so a drop in margin cannot be mistaken for a rise.
- The comparison window is stated explicitly, so a reader is never guessing which dates were compared.

#### 2.3.4 Financial export

**Status:** Not started.

**What it is.** Export of the filtered ledger and the summary figures to CSV, with a printable summary view.

**Why it matters.** A bookkeeper or an accountant needs the numbers outside the application, and a farmer considering a loan needs a document rather than a screenshot.

**Done when:**

- The current filtered ledger exports to CSV with a header row and consistent date and decimal formatting.
- A printable summary view carries the period, the totals, and the breakdowns, and omits interactive controls when printed.
- Exported figures match the on-screen figures for the same filter exactly.

### 2.4 MVP completion criteria

The MVP is done when all of the following hold:

- Every create, edit, and delete across the system is attributable to a user and timestamped.
- A user who forgets their password can recover their account without administrator database access.
- Profit per animal and cost per kilogram of gain are visible without running a report by hand.
- The full suite passes, including end-to-end tests, in a container.

---

## 3. TODO — Post-MVP

Everything in this part was deliberately deferred to keep the MVP affordable and focused on record-keeping. Each item is described so it can be estimated and scheduled later, without committing to a sequence now.

### 3.1 Breeding and farrowing lifecycle

**Status:** Not started.

A complete reproductive record: heat and oestrus detection logs with re-check alerts; mating and insemination records carrying sire and dam pedigree links and distinguishing natural service from artificial insemination; gestation tracking with pregnancy status and automatically calculated expected farrowing dates; and farrowing and weaning operations recording litter size, total born, born alive, stillborn, weaning dates, and sow recovery.

**Why it was deferred.** This is the largest business module in the vision and the one with the most specialised domain logic. It is worthless without accurate animal records, so building it before the herd module is trustworthy would mean building it twice. Its calculations also depend on per-animal costing from the MVP.

### 3.2 Health and veterinary care

**Status:** Not started.

Vaccination and treatment schedules with recurring reminders; medical logs recording diagnosis and treatment protocol with withdrawal period warnings; and mortality tracking with cause-of-death capture and loss percentage metrics.

**Why it was deferred.** Health records are most valuable when they are complete over time, which makes them hard to retrofit. The MVP captures status changes including `culled` and `deceased`, so the essential end state is already reachable — it is the scheduled, preventive side that waits. Withdrawal period warnings are a food-safety feature and should not ship before the underlying medical log is reliable.

### 3.3 Feed and inventory management

**Status:** Not started.

Stage-based rations and daily consumption logs; inventory tracking for feed, supplements, and medications with reorder thresholds; and feed conversion ratio computed automatically from consumption against weight gained.

**Why it was deferred.** Inventory introduces stock-keeping semantics — units, opening balances, shrinkage — that the ledger does not currently model. The MVP already captures feed spend, which answers the money question; inventory answers the physical stock question, and the two can be built independently.

### 3.4 Social authentication

**Status:** Not started.

Login through third-party identity providers, primarily Google, with an architecture that permits additional providers later.

**Why it was deferred.** Password login is already working, and password reset and two-factor authentication address the same underlying risk at a fraction of the complexity. Social login is a convenience improvement rather than a security fix.

### 3.5 Machine learning

**Status:** Not started.

| Capability                        | Description                                                                         |
| --------------------------------- | ----------------------------------------------------------------------------------- |
| Human and animal detection        | Object detection flagging human motion in restricted zones.                         |
| Staff whitelisting                | Distinguish known staff from intruders, by facial recognition or other means.       |
| Pig re-identification             | Identify individuals by body markings, size, and snout geometry.                    |
| Tag OCR and RFID cross-validation | Read ear tags optically to back up visual identification predictions.               |
| Lethargy and inactivity tracking  | Alert when an animal stays motionless or isolates from the herd abnormally.         |
| Thermal and posture monitoring    | Detect fever symptoms or huddling indicating cold stress or illness.                |
| Automated headcount               | Line-crossing tracking across pens and onto transport vehicles.                     |
| Trough fill estimation            | Estimate consumption rate and leftover feed from camera feeds.                      |
| Predictive silo depletion         | Combine sensor data with historical consumption to warn days before stock runs out. |

**Why it was deferred.** This is the most expensive part of the vision by a wide margin: it needs labelled video data, training infrastructure, and evaluation hardware before it produces anything usable. Every item also depends on camera infrastructure that does not exist yet.

### 3.6 IoT and hardware

**Status:** Not started.

| Area                   | Description                                                                       |
| ---------------------- | --------------------------------------------------------------------------------- |
| Video streaming        | Low-latency RTSP and WebRTC feeds embedded in the dashboard.                      |
| Multi-camera support   | Switch between pen, feed store, and perimeter feeds.                              |
| Resilient connectivity | Primary wired or Wi-Fi link with cellular failover and a local access point mode. |
| Two-way audio          | WebRTC walkie-talkie audio between the web app and barn speakers.                 |
| Automated deterrents   | Trigger sirens or recorded instructions on intrusion events.                      |
| Environmental sensing  | Temperature, humidity, ammonia, and hydrogen sulfide monitoring.                  |
| Silo depth sensing     | Ultrasonic or optical sensors measuring remaining feed volume.                    |
| Notification gateway   | Push, SMS, and email dispatch for urgent events.                                  |

**Why it was deferred.** Hardware has procurement lead times, field-installation costs, and maintenance obligations that software does not. Cameras and sensors deployed across a farm also fail in ways a web server does not, which changes the reliability target for the whole system.

### 3.7 Advanced analytics

**Status:** Not started.

Year-on-year trends, seasonal comparison, breed and source performance comparison, and farm-level profitability reporting across periods, sitting on top of the per-animal costing delivered in the MVP.

**Why it was deferred.** Analytics built on unreliable source data produces confidently wrong conclusions. This should be the first thing reconsidered once several months of real records exist, and the first thing dropped if the MVP is under-used.

---

## 4. Sequencing and Priorities

If everything in Part 2 were attempted at once, the project would stall. The order below reflects dependencies rather than enthusiasm.

**First, make the foundation safe.** Audit logging is the remaining foundation item. Migrations are already in place; until audit logging exists, changes cannot be explained after the fact.

**Second, make accounts recoverable.** Password reset, then two-factor authentication, then session hardening. A shared system that locks people out of their own records creates pressure to share accounts, which undermines the entire role model.

**Third, complete the herd and financial picture.** Body condition, transfer history, and density for the herd; per-animal costing, feed cost per kilogram, comparison, and export for the financials. These are what a user would notice within a week of daily use.

**Fourth, make it operable and verifiable.** Containerisation and an automated end-to-end test harness. The application is already deployed on Vercel with Neon; containerisation is what makes it portable to a farm machine, and automated browser tests close the gap between unit coverage and real user flows.

---

## 5. Explicitly Out of Scope

To keep the boundary honest, the following are not planned at all in the foreseeable future:

- Multi-tenancy or support for more than one farm per deployment.
- A dedicated mobile application. The web interface is responsive; a native client is not a commitment.
- Public-facing or customer-facing access of any kind. This is a private operational tool.
- Integration with third-party accounting or invoicing systems.
- Offline-first operation. The application assumes connectivity; the connectivity failover described in section 3.6 is the mitigation when that assumption fails.
- Predictive analytics or machine learning forecasting of any kind, beyond the items already listed in section 3.5.
