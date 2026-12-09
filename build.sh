#!/usr/bin/env bash
set -o errexit

pip install --upgrade pip
pip install -r requirements.txt

export DISABLE_AUTO_CHART=1
export AUTO_SEED=0
export AUTO_MIGRATE=0

flask db upgrade
python seed_data.py
