.PHONY: dev dev-backend dev-frontend install check check-backend check-frontend down deploy db-migrate backup

# Local native development: backend (uvicorn --reload) + frontend (Vite dev
# server) running concurrently, no Docker involved.
dev:
	@trap 'kill 0' EXIT INT TERM; \
	$(MAKE) dev-backend & \
	$(MAKE) dev-frontend & \
	wait

dev-backend:
	cd backend && uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

dev-frontend:
	cd frontend && npm run dev

install:
	cd backend && uv sync
	cd frontend && npm install

# Everything a change has to pass before it's done: type-check, lint and
# tests for both halves. Run it and report the result before calling a
# change finished (ai-project-standards testing/requirements.md).
check: check-backend check-frontend

check-backend:
	cd backend && uv run ruff check . && uv run ruff format --check . && uv run pytest -q

check-frontend:
	cd frontend && npm run typecheck && npm run lint

# Stop the container (dev or prod).
down:
	docker compose down

# Deploy in production: pull the latest CI-built image from GHCR and
# (re)start the container -- no local build. Requires `docker login
# ghcr.io` once beforehand (the image is private). Building your own image
# is a dev-only workflow -- see "Local development" in the README
# (`docker compose up -d --build`).
deploy:
	docker compose pull
	docker compose up -d

# Apply Alembic migrations. Runs locally against DATABASE_PATH from
# backend/.env by default; against a running prod container, use:
#   docker compose exec app alembic upgrade head
db-migrate:
	cd backend && uv run alembic upgrade head

# Tarball the SQLite DB + app-internal state for backup. Deliberately
# excludes the Plex-export/derivatives media tree (see FAMILY_MEDIA_HOST_PATH
# in .env) -- that's fully regenerable from the DB + originals via a re-scan
# and re-convert, so backing it up would just be wasted space and time.
backup:
	mkdir -p backups
	tar -czf backups/photomanagrr-data-$$(date +%Y%m%d-%H%M%S).tar.gz data
