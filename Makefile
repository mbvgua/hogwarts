# not to be confused with real files
.PHONY: help install style seed migrations test dev prod lint

# default target when you just run "make"
.DEFAULT_GOAL: help
PROJECT=Hogwarts Farm Management System Makefile

help: ## Show this help message
	@command -v awk >/dev/null 2>&1 || { \
		printf >&2 '%s\n' "awk not found. Install gawk: https://www.gnu.org/software/gawk/"; \
		exit 1; \
	}
	@awk 'BEGIN { \
			FS = ":.*##"; \
			printf "$(PROJECT)\n"; \
			printf "\nUsage:\n  make \033[36m<target>\033[0m\n\n"; \
		} \
		/^##@/ { \
			line = $$0; \
			sub(/^##@[ \t]*/, "", line); \
			printf "\n\033[1m%s\033[0m\n", line; \
			next; \
		} \
		/^[a-zA-Z0-9_%\/.$$()-]+:.*##/ { \
			found = 1; \
			desc = $$2; \
			gsub(/^[ \t]+|[ \t]+$$/, "", desc); \
			printf "  \033[36m%-24s\033[0m %s\n", $$1, desc; \
		} \
		END { if (!found) printf "  (no documented targets)\n"; }' \
		$(MAKEFILE_LIST)

install: ## Install project dependecies
	@echo "Installing project dependecies..."
	pip install -r requirements.txt
	pre-commit install

style: ## Compile SCSS with dart scss in watch mode
	@echo "Compiling stylesheets with Dart Sass (install once: pnpm add -g sass)"
	python -m scripts.styling --watch

seed: ## run seed database script
	@echo "Seeding the application database..."
	python -m scripts.seed --demo

migrations: install ## run database migration with alembic
	@echo "Running database migrations..."
	alembic upgrade head

test: install ## run the pytest test suite
	@echo "Running application test suit..."
	pytest tests/ -v

dev: ## run application in development environment
	@echo "Starting local development server with live reloads..."
	@fastapi dev src/main.py

prod: ## run application in production environment
	@echo "Starting production server..."
	@fastapi run src/main.py

docker-build: ## build docker image
	@echo "Building docker image..."
	docker build . -t hogwarts

docker-push: ## push docker image
	@echo "Pushing docker image..."
	docker push mbvgua/hogwarts

