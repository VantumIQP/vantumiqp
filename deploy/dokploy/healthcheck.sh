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

ROLE="${VANTUMIQP_ROLE:-web}"

case "${ROLE}" in
  web)
    curl -fsS "http://localhost:${SUPERSET_PORT:-8088}/health" > /dev/null
    ;;
  worker)
    celery --app=superset.tasks.celery_app:app inspect ping -d "celery@${HOSTNAME}" --timeout 10 > /dev/null
    ;;
  beat)
    test -f /tmp/celerybeat.pid && kill -0 "$(cat /tmp/celerybeat.pid)"
    ;;
  mcp)
    curl -fsS "http://localhost:${MCP_PORT:-5008}/health" > /dev/null
    ;;
  *)
    exit 0
    ;;
esac
