#!/usr/bin/env bash
set -o errexit

pip install --upgrade pip
pip install -r requirements.txt

export DISABLE_AUTO_CHART=1
python -c "from app import bootstrap_database; bootstrap_database()"
python seed_data.py
