#!/bin/sh
# Refuse to start a public server with the built-in demo secrets.
missing=""
for v in COGRADE_JWT_SECRET COGRADE_SECRET_KEY COGRADE_DEMO_PASSWORD; do
  eval "val=\${$v}"
  [ -z "$val" ] && missing="$missing $v"
done
if [ -n "$missing" ]; then
  echo "CoGrade will not start. Set these variables first:$missing" >&2
  exit 1
fi
mkdir -p "$COGRADE_DATA_DIR"
python -m app.seed            # creates the demo camp only when the database has no users yet
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
