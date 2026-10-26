# Hogwarts

A farm management system for pig production, built around the two questions a smallholder has to answer every day: **what is in the pens**, and **did this month make money**.

- [Introduction](#introduction)
- [Features](#features)
- [Tech Stack](#tech-stack)
- [Setup](#setup)
- [Project Layout](#project-layout)
- [Further Reading](#further-reading)

## Introduction

Ever wondered how you'd conduct surveillance farming? Look no further.

Hogwarts is a web application for running a pig farm, whether the farm is across the road or a thousand kilometres away. Every animal is tracked by ear tag from acquisition through sale or culling, with periodic weight logs so a growth stall is noticed weeks before it becomes a loss. Every shilling in and every shilling out is recorded against a category and date, which turns "I think we did well this month" into a number you can act on.

Access is role-scoped. Each farmer's animals and ledger are private to their own account: every query is filtered by the record owner, so one user cannot read, edit, or delete another user's data. An admin can see across all farms and manages accounts; a farmer records what actually happened in their own pens and gets on with the work. The dashboard rolls the numbers up into expenses versus revenue, net profit, and a month-by-month trend.

The larger ambition is a fully connected farm — cameras that count pigs, sensors that watch the climate, and models that spot a sick animal before a human would. That vision is scoped and sequenced in [docs/readme2.md](docs/readme2.md).

## Features

### Herd and animals

- Ear-tag identification with unique tag numbers, optional nicknames, and a searchable list.
- Animal profiles capturing breed, sex, birth date, acquisition date, source, and status (`active`, `sold`, `culled`, `deceased`).
- Periodic weight logs per animal, with average daily gain derived between consecutive weighings.
- Pen and barn assignment, so you can see who lives where.
- Age in days calculated automatically from the birth date.

### Money

- Categorized expenses: feed, veterinary and medication, labor, utilities, maintenance, other.
- Revenue tracking from live animal sales, breeding stock, carcass and meat, manure, and other farm outputs.
- Any expense or revenue entry can be attributed to a single animal, enabling per-animal costing.
- Money is stored as exact decimals rather than floats, so totals never drift by a rounding error.
- Dashboard with total expenses, total revenue, net profit or loss, and a monthly trend chart.

### Access and accounts

- Role-based access control with `admin` and `farmer` roles, enforced server-side on every route.
- Passwords hashed with bcrypt; session cookies signed with a configurable secret key.
- Admin area for changing a user's role, deactivating an account, or removing it.
- Friendly `403`, `404`, and `500` pages, with JSON responses for API clients.

## Tech Stack

| Layer | Choice |
| --- | --- |
| Backend | FastAPI |
| Frontend | Jinja2 templates, Bootstrap, custom SCSS compiled with libsass |
| Database | SQLAlchemy ORM over MariaDB / MySQL (SQLite by default for local work) |
| Auth | Signed session cookies, bcrypt password hashing, RBAC |
| Tests | pytest |
| Templating and assets | Jinja2, `scripts/build_css.py` |

## Setup

**Requirements:** Python 3.11 or newer. MariaDB is optional — the app runs on SQLite out of the box.

**1. Clone and create a virtual environment**

```bash
git clone <your-repo-url> hogwarts
cd hogwarts
python3 -m venv .venv
source .venv/bin/activate
```

**2. Install dependencies**

```bash
pip install -r requirements.txt
```

**3. Configure the environment**

```bash
cp .env-example .env
```

Then edit `.env` and set a real `SECRET_KEY`. Generate one with:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

`.env` is gitignored — never commit real secrets.

**4. Create the database and first accounts**

Tables are created automatically on startup. To create the initial admin and farmer accounts, and optionally a year of demo data so the dashboard is not empty:

```bash
python scripts/seed.py            # just the accounts
python scripts/seed.py --demo     # accounts + sample animals and ledger entries
python scripts/seed.py --reset    # drop existing tables first
```

The credentials come from `SEED_ADMIN_*` variables in `.env`, and the script prints what it used. The defaults are development-only — change them before deploying anywhere real.

**5. Run the application**

```bash
uvicorn src.main:app --reload
```

The app is then at `http://127.0.0.1:8000`, the API docs at `/api/docs`, and a liveness probe at `/health`.

### Optional: MariaDB / MySQL

```bash
pip install PyMySQL
```

Then point `DATABASE_URL` in `.env` at your server:

```bash
DATABASE_URL="mysql+pymysql://user:password@localhost:3306/hogwarts?charset=utf8mb4"
```

### Development tasks

Run the test suite:

```bash
pytest
```

Recompile the stylesheets after editing SCSS:

```bash
python scripts/build_css.py           # compile once
python scripts/build_css.py --watch   # recompile on change
```

Compiled CSS is committed, so a fresh clone runs without this step.

## Project Layout

```text
src/
  main.py              FastAPI app, lifespan, middleware, error handlers
  config.py            settings loaded from .env via pydantic-settings
  deps.py              shared dependencies (session user, RBAC guards)
  security.py          password hashing and verification
  templating.py        Jinja2 environment and globals
  controllers/         one router per domain area
  services/            business logic, kept out of the routes
  schemas/             Pydantic models, validators, and the domain enums
  database/            SQLAlchemy engine, session, Base, and table models
  templates/           Jinja2 templates and partials
  static/              SCSS sources and compiled CSS
scripts/
  seed.py              first-run accounts and optional demo data
  build_css.py         SCSS to CSS compiler
tests/                 pytest suite
docs/                  project documentation
```

## Further Reading

- [docs/readme2.md](docs/readme2.md) — full product scope, split into MVP work still to do and post-MVP TODOs.
- [CONTRIBUTING.md](.github/CONTRIBUTING.md) — how to propose a change.

The original MVP scope statement is preserved in the git history, in the commit before the roadmap replaced it.