#!/usr/bin/env bash
# Licensed to the Apache Software Foundation (ASF) under one
# or more contributor license agreements.  See the NOTICE file
# distributed with this work for additional information
# regarding copyright ownership.  The ASF licenses this file
# to you under the Apache License, Version 2.0 (the
# "License"); you may not use this file except in compliance
# with the License.  You may obtain a copy of the License at
#
#   http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing,
# software distributed under the License is distributed on an
# "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY
# KIND, either express or implied.  See the License for the
# specific language governing permissions and limitations
# under the License.

set -euo pipefail

ROLE="${1:-${VANTUMIQP_ROLE:-web}}"

wait_for_tcp() {
  local host="$1"
  local port="$2"
  local label="$3"
  local timeout="${4:-60}"
  echo "[vantumiqp:${ROLE}] Waiting for ${label} at ${host}:${port}..."
  python3 - "$host" "$port" "$timeout" <<'PY'
import socket, sys, time
host, port, timeout = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
deadline = time.time() + timeout
while True:
    try:
        with socket.create_connection((host, port), timeout=3):
            sys.exit(0)
    except OSError as exc:
        if time.time() >= deadline:
            print(f"Timed out waiting for {host}:{port}: {exc}", file=sys.stderr)
            sys.exit(1)
        time.sleep(2)
PY
}

wait_for_schema() {
  echo "[vantumiqp:${ROLE}] Waiting for database migrations to complete..."
  python3 - <<'PY'
import sys, time
from sqlalchemy import create_engine, inspect
import superset_config

engine = create_engine(superset_config.SQLALCHEMY_DATABASE_URI)
deadline = time.time() + 300
while True:
    try:
        tables = set(inspect(engine).get_table_names())
        if "ab_user" in tables and "dbs" in tables:
            sys.exit(0)
    except Exception:
        pass
    if time.time() >= deadline:
        print("Timed out waiting for database schema initialization.", file=sys.stderr)
        sys.exit(1)
    time.sleep(3)
PY
}

run_init() {
  echo "[vantumiqp:${ROLE}] Running database upgrade and initialization..."
  python3 - <<'PY'
import os, subprocess, sys
from sqlalchemy import create_engine, text
import superset_config

engine = create_engine(superset_config.SQLALCHEMY_DATABASE_URI)
with engine.connect() as conn:
    conn.execute(text("SELECT pg_advisory_lock(742819)"))
    try:
        subprocess.run(["superset", "db", "upgrade"], check=True)

        admin_password = os.getenv("ADMIN_PASSWORD", "")
        if admin_password:
            admin_user = os.getenv("ADMIN_USERNAME", "admin")
            admin_email = os.getenv("ADMIN_EMAIL", "admin@vantumiqp.com")
            admin_first = os.getenv("ADMIN_FIRSTNAME", "VantumIQP")
            admin_last = os.getenv("ADMIN_LASTNAME", "Admin")
            res = subprocess.run(
                [
                    "superset", "fab", "create-admin",
                    "--username", admin_user,
                    "--email", admin_email,
                    "--password", admin_password,
                    "--firstname", admin_first,
                    "--lastname", admin_last,
                ],
                capture_output=True,
                text=True,
            )
            if res.returncode != 0 and "already exists" not in (res.stdout + res.stderr).lower():
                print(res.stdout, res.stderr, file=sys.stderr)
                sys.exit(res.returncode)

        subprocess.run(["superset", "init"], check=True)

        if os.getenv("SUPERSET_LOAD_EXAMPLES", "no").strip().lower() in {"yes", "true", "1"}:
            exists = conn.execute(
                text("SELECT 1 FROM dbs WHERE database_name = 'examples' LIMIT 1")
            ).first()
            if not exists:
                print("[vantumiqp] Loading example datasets and dashboards...")
                subprocess.run(["superset", "load_examples"], check=True)
            else:
                print("[vantumiqp] Example datasets already loaded; skipping.")
    finally:
        conn.execute(text("SELECT pg_advisory_unlock(742819)"))
PY
  echo "[vantumiqp:${ROLE}] Initialization complete."
}

if [[ -n "${DATABASE_HOST:-}" ]]; then
  wait_for_tcp "${DATABASE_HOST}" "${DATABASE_PORT:-5432}" "PostgreSQL" 90
fi

if [[ -n "${REDIS_HOST:-}" ]]; then
  wait_for_tcp "${REDIS_HOST}" "${REDIS_PORT:-6379}" "Redis" 90
fi

case "${ROLE}" in
  web)
    if [[ "${VANTUMIQP_AUTO_INIT:-true}" == "true" ]]; then
      run_init
    fi
    echo "[vantumiqp:web] Starting Gunicorn server..."
    exec /app/docker/entrypoints/run-server.sh
    ;;
  worker)
    wait_for_schema
    echo "[vantumiqp:worker] Starting Celery worker..."
    exec celery --app=superset.tasks.celery_app:app worker \
      --pool=prefork \
      -O fair \
      -l "${CELERY_LOG_LEVEL:-INFO}" \
      --concurrency="${CELERYD_CONCURRENCY:-2}" \
      --max-tasks-per-child="${CELERY_MAX_TASKS_PER_CHILD:-100}"
    ;;
  beat)
    wait_for_schema
    echo "[vantumiqp:beat] Starting Celery beat..."
    rm -f /tmp/celerybeat.pid
    exec celery --app=superset.tasks.celery_app:app beat \
      --pidfile /tmp/celerybeat.pid \
      -l "${CELERY_LOG_LEVEL:-INFO}" \
      -s /tmp/celerybeat-schedule
    ;;
  mcp)
    wait_for_schema
    echo "[vantumiqp:mcp] Starting FastMCP service on 0.0.0.0:${MCP_PORT:-5008}..."
    exec superset mcp run --host 0.0.0.0 --port "${MCP_PORT:-5008}"
    ;;
  init)
    run_init
    ;;
  *)
    echo "[vantumiqp] Unknown VANTUMIQP_ROLE='${ROLE}'. Expected: web, worker, beat, mcp, init." >&2
    exit 1
    ;;
esac
