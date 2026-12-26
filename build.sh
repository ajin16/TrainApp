#!/usr/bin/env bash
set -o errexit

pip install --upgrade pip
pip install -r requirements.txt

export DISABLE_AUTO_CHART=1
export SKIP_STARTUP_DB_SYNC=1

echo "[build] Bootstrapping PostgreSQL schema, Alembic migrations, and initial seed..."
python -c "from app import bootstrap_database; bootstrap_database()"
