# Hogwarts

Ever wondered how you'd conduct surveillance farming? Look no further. Hogwarts is a farm management system for pig production, built around the two questions a smallholder has to answer every day: **what is in the pens**, and **did this month make money**.

- [Introduction](#introduction)
- [Tech Stack](#tech-stack)
- [Setup](#setup)

## Introduction

Hogwarts is a web application for running a pig farm, whether the farm is across the road or a thousand kilometres away. Every animal is tracked by ear tag from acquisition through sale or culling, with periodic weight logs so a growth stall is noticed weeks before it becomes a loss. Every shilling in and every shilling out is recorded against a category and date, which turns "I think we did well this month" into a number you can act on.

Access is role-scoped. Each farmer's animals and ledger are private to their own account: every query is filtered by the record owner, so one user cannot read, edit, or delete another user's data. An admin can see across all farms and manages accounts; a farmer records what actually happened in their own pens and gets on with the work. The dashboard rolls the numbers up into expenses versus revenue, net profit, and a month-by-month trend.

The larger ambition is a fully connected farm — cameras that count pigs, sensors that watch the climate, and models that spot a sick animal before a human would. That vision is scoped and sequenced in [here](./docs/project-overview.pdf).

## Tech Stack

| Layer    | Choice                                                          |
| -------- | --------------------------------------------------------------- |
| Backend  | FastAPI                                                         |
| Frontend | Jinja2 templates, Bootstrap, custom SCSS compiled with libsass  |
| Database | SQLAlchemy ORM over Postgres (SQLite by default for local work) |
| Auth     | Signed session cookies, bcrypt password hashing, RBAC           |
| Tests    | pytest                                                          |

## Setup

> [!NOTE]
>
> Requires Python 3.11 or newer.
> Postgres is optional — the app runs on SQLite out of the box.

**1. Clone and create a virtual environment**

```bash
git clone https://github.com/mbvgua/hogwarts.git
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

Then edit `.env` and set needed environmental variables.

**4. Create the database, run migrations and first accounts**

Tables are created automatically on startup. To create the initial admin account, and optionally a year of demo data so the dashboard is not empty:

```bash
alembic upgrade head
python -m scripts.seed            # just the accounts
python -m scripts.seed --demo     # accounts + sample animals and ledger entries
python -m scripts.seed --reset    # drop existing tables first
```

The credentials come from `SEED_ADMIN_*` variables in `.env`, and the script prints what it used. The defaults are development-only — change them before deploying anywhere real.

**5. Run the application**

```bash
make dev    # using preset makefile
```

The app is then at `http://127.0.0.1:8000`, the API docs at `/api/docs`, and a liveness probe at `/health`.

### Development tasks

Recompile the stylesheets after editing SCSS. Compiled CSS is committed, so a fresh clone runs without this step.

```bash
python -m scripts.styling           # compile once
python -m scripts.styling --watch   # recompile on change
```

Generate a secure secret key for your app:

```python
python -c "import secrets; print(secrets.token_hex(32))"
```

Run the test suite:

```bash
pytest
```
