# not to be confused with real files
.PHONY: help install style seed dev prod lint update-deps test

# default target when you just run "make"
.DEFAULT_GOAL: help

help:
	@echo "------------------------------------------------------------------"
	@echo " Hogwarts Farm Management System Makefile                         "
	@echo "------------------------------------------------------------------"
	@echo "Usage: make [target]"
	@echo ""
	@echo "Targets:"
	@echo "  help           : Show this help message."
	@echo "  install        : Install dependecies in requirements.txt file."
	@echo "  style          : Compile SCSS with Dart Sass in watch mode."
	@echo "  seed           : Run seed database scripts."
	@echo "  migrations     : Run database migrations with alembic."
	@echo "  test           : Run the pytest test suite."
	@echo "  dev            : Run app in development environment."
	@echo "  prod           : Run app in production environment."
	@echo "------------------------------------------------------------------"

install:
	@echo "Installing project dependecies..."
	@pip install -r requirements.txt

style:
	@echo "Compiling stylesheets with Dart Sass (install once: pnpm add -g sass)"
	python -m scripts.styling --watch

seed:
	@echo "Running the application seed database script"
	python -m scripts.seed --demo

migrations: install
	@echo "Running database migrations with alembic..."
	alembic upgrade head

test: install
	@echo "Running application test suit..."
	pytest tests/ -v

dev:
	@echo "Starting local development server with live reloads..."
	@fastapi dev src/main.py

prod:
	@echo "Starting production server..."
	@fastapi run src/main.py

