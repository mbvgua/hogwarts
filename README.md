# Sowcrates

A role-scoped pig farm management system for tracking animals, weights, transactions, and farm profitability.

- [Introduction](#introduction)
- [Architecture](#architecture)
- [Getting Started](#getting-started)
- [Development Tasks](#development-tasks)
- [Testing](#testing)

## Introduction

Sowcrates helps smallholder farmers manage pig production and understand farm performance.

Every animal is tracked by ear tag from acquisition through sale or culling. Periodic weight records make growth issues easier to identify early. Income and expenses are recorded by category and date, providing a clear view of monthly profitability.

The application also separates access between users:

- Farmers can view and manage only their own animals and financial records.
- Administrators can view farms across the system and manage accounts.
- Dashboard summaries show revenue, expenses, net profit, and month-by-month trends.

The longer-term vision for a fully connected farm is described in [project-overview.pdf](./docs/project-overview.pdf).

## Architecture

Sowcrates uses a Model-View-Template architecture:

| Layer            | Technology                                           |
| ---------------- | ---------------------------------------------------- |
| Frontend         | Jinja2, Tailwind CSS, SCSS                           |
| Backend          | FastAPI                                              |
| Database         | SQLAlchemy ORM over PostgreSQL(SQLite for local dev) |
| Authentication   | Signed session cookies, bcrypt                       |
| Authorisation    | Role-based access control                            |
| Containerisation | Docker and Docker Compose                            |
| CI/CD            | GitHub Actions                                       |
| Testing          | pytest                                               |

Farm data is scoped to the account that owns it. Database queries filter by record owner, preventing farmers from viewing or modifying another farmer's data.

## Getting Started

> [!NOTE]
>
> Requires: Python 3.13 or newer, Git, PostgreSQL is optional; SQLite is used by default
>
> Optional tools: Docker & PNPM when editing styles

### 1. Clone the repository

```bash
git clone https://github.com/mbvgua/sowcrates.git
cd sowcrates
```

### 2. Create a virtual environment

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install dependencies

```bash
make install
```

### 4. Configure the environment

```bash
cp .env-example .env
```

Update `.env` with the required application and database settings.

Generate a secure application secret:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

Set the generated value as the application secret key in `.env`.

### 5. Initialise the database

Database tables are created automatically when the application starts.

For migrations and demo data, run:

```bash
make migrations
python -m scripts.seed
```

Optional commands:

```bash
python -m scripts.seed --demo
```

Creates the demo account and one year of sample animals and ledger entries.

```bash
python -m scripts.seed --reset
```

Recreates only the demo account and its records. Other accounts, farms, and database tables are preserved.

Demo credentials are read from the `DEMO_*` variables in `.env`. The seed script prints the credentials it uses.

### 6. Run the application

```bash
make dev
```

The application will be available at:

- Application: http://127.0.0.1:8000
- API documentation: http://127.0.0.1:8000/docs
- Health check: http://127.0.0.1:8000/health

### Docker

Start the application with Docker:

```bash
make docker-run
```

## Development Tasks

### Styling

Tailwind is loaded from the CDN by `src/templates/base.html`. Reusable components, motion styles, and page styles are maintained in `src/static/scss/main.scss` and are compiled to `src/static/css/main.css` with the globally installed Dart Sass binary. Install Sass once if it is not already available:

```bash
pnpm add -g sass                    # once, if Sass is not already available
python -m scripts.styling           # compile once
python -m scripts.styling --watch   # recompile on changes to files
```

Compiled CSS is committed, so a fresh clone does not require a style build step.

### Changelog

The repository uses a local pre-commit hook to regenerate `CHANGELOG` from Git history. The hook is enabled when `make dev` is run.

Before each commit, the hook:

1. Rewrites `CHANGELOG`
2. Adds the updated file to the commit

`CHANGELOG` is an extensionless Markdown file rendered at `/changelog`. `PRIVACY.md` is rendered at `/privacy-policy`.

## Testing

Run the test suite:

```bash
make test
```
