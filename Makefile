# default target to run if none is passed in
.DEFAULT_GOAL := help

# project name
PROJECT := Sowcrates Farm Management System

# Configurable tools (can be overridden from the command line).
PYTHON  ?= python
FASTAPI ?= fastapi
COMPOSE ?= docker compose

# Declare targets that do not represent actual files.
.PHONY: help install hooks lint style seed migrations test dev prod \
        docker-build docker-push docker-publish docker-run docker-logs \
        docker-ps docker-down docker-clean


# ============================================================================
# Help
# ============================================================================

help: ## Show this help message
	@awk 'BEGIN { \
			FS = ":.*##"; \
			printf "%s\n", "$(PROJECT)"; \
			printf "\nUsage:\n  make \033[36m<target>\033[0m\n\n"; \
		} \
		/^##@/ { \
			line = $$0; \
			sub(/^##@[ \t]*/, "", line); \
			printf "\n\033[1m%s\033[0m\n", line; \
			next; \
		} \
		/^[a-zA-Z0-9_.-]+:.*##/ { \
			target = $$1; \
			desc = $$2; \
			gsub(/^[ \t]+|[ \t]+$$/, "", desc); \
			printf "  \033[36m%-24s\033[0m %s\n", target, desc; \
			found = 1; \
		} \
		END { \
			if (!found) printf "  (no documented targets)\n"; \
		}' $(MAKEFILE_LIST)


# ============================================================================
##@ Setup and Dependencies
# ============================================================================

hooks: ## Install Git pre-commit hooks
	$(PYTHON) -m pre_commit install

install: ## Install project dependencies & git commit hooks
	$(PYTHON) -m pre_commit install
	$(PYTHON) -m pip install -r requirements.txt

# ============================================================================
##@ Development
# ============================================================================

dev: ## Start the development server with live reloading
	$(FASTAPI) dev src/main.py

prod: ## Start the production-mode server
	$(FASTAPI) run src/main.py

style: ## Compile SCSS and watch for changes
	$(PYTHON) -m scripts.styling --watch

# ============================================================================
##@ Database
# ============================================================================

revision: ## Generate a new Alembic migration (usage: make revision m="message")
	$(PYTHON) -m alembic revision --autogenerate -m "$(m)"

migrations: ## Apply pending database migrations
	$(PYTHON) -m alembic upgrade head

seed: ## Seed the database with demo data
	$(PYTHON) -m scripts.seed --demo

# ============================================================================
##@ Quality Assurance
# ============================================================================

test: ## Run the application test suite
	$(PYTHON) -m pytest tests/ -v

lint: ## Run configured pre-commit checks against all files
	pre-commit run --all-files

# ============================================================================
##@ Docker
# ============================================================================

docker-build: ## Build Docker images
	$(COMPOSE) build

docker-push: ## Push previously built images to their registries
	$(COMPOSE) push

docker-publish: ## Build and push images in one operation
	$(COMPOSE) build --push

docker-run: ## Build and start application containers
	$(COMPOSE) up --build --detach

docker-logs: ## Follow container logs (last 100 lines)
	$(COMPOSE) logs --follow --tail=100

docker-ps: ## List running containers
	$(COMPOSE) ps

docker-down: ## Stop and remove containers and networks
	$(COMPOSE) down --remove-orphans

docker-clean: ## Remove containers, networks and volumes (DELETES DATA!)
	$(COMPOSE) down --volumes --remove-orphans
