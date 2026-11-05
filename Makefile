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
	@echo "  style          : Run scss styling script in watch mode."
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
	@echo "Running the application styling script"
	python -m scripts.styling --watch

seed:
	@echo "Running the application seed database script"
	python -m scripts.seed --reset
	python -m scripts.seed --demo

migrations:
	@echo "Running database migrations with alembic..."
	alembic upgrade head

test: install seed
	@echo "Running application test suit..."
	python -m scripts.test_database_connection

dev:
	@echo "Starting local development server with live reloads..."
	@fastapi dev src/main.py

prod:
	@echo "Starting production server..."
	@fastapi run src/main.py

