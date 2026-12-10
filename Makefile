# Common tasks. Docker targets work from a fresh clone; *-local targets use ./.venv.
COMPOSE = docker compose
MANAGE  = $(COMPOSE) run --rm web python manage.py
VENV    = .venv/bin

.PHONY: help dev down seed remove-samples test lint fmt migrate makemigrations superuser shell css css-watch \
        backup restore restore-check venv up-db test-local lint-local

help: ## List targets
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | sed 's/:.*## /\t/'

.env:
	cp .env.example .env

dev: .env ## Start web + db at http://localhost:8000
	$(COMPOSE) up --build

down: ## Stop containers
	$(COMPOSE) down

seed: .env ## Load sample data and one user per role (password: changeme)
	$(MANAGE) migrate --noinput
	$(MANAGE) createcachetable
	$(MANAGE) seed

remove-samples: ## Before launch: delete the sample data (dry run; add ARGS=--confirm)
	$(MANAGE) remove_sample_data $(ARGS)

test: .env ## Run the test suite in Docker
	$(COMPOSE) run --rm -e DJANGO_SETTINGS_MODULE=config.settings.test web pytest

lint: .env ## Ruff + Black check in Docker
	$(COMPOSE) run --rm web sh -c "ruff check . && black --check ."

fmt: ## Format code
	$(COMPOSE) run --rm web sh -c "ruff check --fix . && black ."

migrate: ## Apply migrations
	$(MANAGE) migrate

makemigrations: ## Create migrations
	$(MANAGE) makemigrations

superuser: ## Create a Super-admin
	$(MANAGE) createsuperuser

shell: ## Django shell
	$(MANAGE) shell

css: ## Rebuild Tailwind CSS (commit the output)
	$(VENV)/tailwindcss -i core/static/src/input.css -o core/static/css/app.css --minify

css-watch: ## Rebuild CSS on template changes
	$(VENV)/tailwindcss -i core/static/src/input.css -o core/static/css/app.css --watch

backup: ## One-off database backup into ./backups
	mkdir -p backups
	$(COMPOSE) exec -T db pg_dump -U cocis --no-owner --clean --if-exists cocis | gzip > "backups/cocis-$$(date +%Y%m%d-%H%M%S).sql.gz"
	@ls -1t backups | head -1

restore: ## Restore a backup: make restore FILE=backups/cocis-....sql.gz
	@test -n "$(FILE)" || (echo "Usage: make restore FILE=backups/<file>.sql.gz" && exit 1)
	gunzip -c "$(FILE)" | $(COMPOSE) exec -T db psql -U cocis -d cocis -v ON_ERROR_STOP=1

restore-check: ## Prove a backup restores: loads FILE into a throwaway database and counts rows
	@test -n "$(FILE)" || (echo "Usage: make restore-check FILE=backups/<file>.sql.gz" && exit 1)
	$(COMPOSE) exec -T db sh -c 'dropdb -U cocis --if-exists cocis_restore_check && createdb -U cocis cocis_restore_check'
	gunzip -c "$(FILE)" | $(COMPOSE) exec -T db psql -q -U cocis -d cocis_restore_check -v ON_ERROR_STOP=1 >/dev/null
	$(COMPOSE) exec -T db psql -U cocis -d cocis_restore_check -c "select (select count(*) from events_event) as events, (select count(*) from tickets_order) as orders, (select count(*) from accounts_user) as users, (select count(*) from django_migrations) as migrations;"
	$(COMPOSE) exec -T db dropdb -U cocis cocis_restore_check
	@echo "Restore check passed: $(FILE)"

venv: ## Create ./.venv with dev dependencies
	python3.12 -m venv .venv && $(VENV)/pip install -r requirements-dev.txt

up-db: ## Start only the database
	$(COMPOSE) up -d db

test-local: ## Run tests with ./.venv against the compose db (run make up-db first)
	$(VENV)/pytest

lint-local: ## Lint with ./.venv
	$(VENV)/ruff check . && $(VENV)/black --check .
