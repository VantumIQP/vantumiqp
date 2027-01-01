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
"""Production Superset configuration for multi-service Dokploy deployments."""

from __future__ import annotations

import logging
import os
from typing import Any
from urllib.parse import quote_plus

from celery.schedules import crontab
from flask_caching.backends.rediscache import RedisCache

logger = logging.getLogger(__name__)


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _build_database_uri() -> str:
    direct_url = os.getenv("DATABASE_URL") or os.getenv(
        "SUPERSET__SQLALCHEMY_DATABASE_URI"
    )
    if direct_url:
        if direct_url.startswith("postgres://"):
            return "postgresql://" + direct_url[len("postgres://") :]
        return direct_url

    dialect = os.getenv("DATABASE_DIALECT", "postgresql")
    user = quote_plus(os.getenv("DATABASE_USER", "vantumiqp"))
    password = quote_plus(os.getenv("DATABASE_PASSWORD", ""))
    host = os.getenv("DATABASE_HOST", "localhost")
    port = os.getenv("DATABASE_PORT", "5432")
    db_name = os.getenv("DATABASE_DB", "vantumiqp")
    return f"{dialect}://{user}:{password}@{host}:{port}/{db_name}"


def _build_redis_url(db_index: int) -> str:
    host = os.getenv("REDIS_HOST", "localhost")
    port = os.getenv("REDIS_PORT", "6379")
    password = os.getenv("REDIS_PASSWORD", "")
    if password:
        return f"redis://:{quote_plus(password)}@{host}:{port}/{db_index}"
    return f"redis://{host}:{port}/{db_index}"


def _redis_cache_config(prefix: str, db_index: int, timeout: int = 300) -> dict[str, Any]:
    cfg: dict[str, Any] = {
        "CACHE_TYPE": "RedisCache",
        "CACHE_DEFAULT_TIMEOUT": timeout,
        "CACHE_KEY_PREFIX": prefix,
        "CACHE_REDIS_HOST": os.getenv("REDIS_HOST", "localhost"),
        "CACHE_REDIS_PORT": int(os.getenv("REDIS_PORT", "6379")),
        "CACHE_REDIS_DB": db_index,
    }
    password = os.getenv("REDIS_PASSWORD")
    if password:
        cfg["CACHE_REDIS_PASSWORD"] = password
    return cfg


SECRET_KEY = os.getenv("SUPERSET_SECRET_KEY") or os.getenv("SECRET_KEY", "")

SQLALCHEMY_DATABASE_URI = _build_database_uri()
SQLALCHEMY_EXAMPLES_URI = os.getenv(
    "SUPERSET__SQLALCHEMY_EXAMPLES_URI",
    SQLALCHEMY_DATABASE_URI,
)

# Proxy settings for Traefik / Cloudflare TLS termination
ENABLE_PROXY_FIX = _env_bool("ENABLE_PROXY_FIX", True)
PROXY_FIX_CONFIG = {
    "x_for": 1,
    "x_proto": 1,
    "x_host": 1,
    "x_port": 1,
    "x_prefix": 1,
}

# Redis caches shared across web, worker, and beat services
REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))
REDIS_PASSWORD = os.getenv("REDIS_PASSWORD") or None
REDIS_CELERY_DB = int(os.getenv("REDIS_CELERY_DB", "0"))
REDIS_RESULTS_DB = int(os.getenv("REDIS_RESULTS_DB", "1"))
REDIS_CACHE_DB = int(os.getenv("REDIS_CACHE_DB", "2"))

CACHE_CONFIG = _redis_cache_config("vantumiqp_cache_", REDIS_CACHE_DB, timeout=300)
DATA_CACHE_CONFIG = _redis_cache_config("vantumiqp_data_", REDIS_CACHE_DB, timeout=600)
FILTER_STATE_CACHE_CONFIG = _redis_cache_config(
    "vantumiqp_filter_", REDIS_CACHE_DB, timeout=86400
)
EXPLORE_FORM_DATA_CACHE_CONFIG = _redis_cache_config(
    "vantumiqp_explore_", REDIS_CACHE_DB, timeout=86400
)
THUMBNAIL_CACHE_CONFIG = _redis_cache_config(
    "vantumiqp_thumb_", REDIS_CACHE_DB, timeout=86400
)

RESULTS_BACKEND = RedisCache(
    host=REDIS_HOST,
    port=REDIS_PORT,
    db=REDIS_RESULTS_DB,
    password=REDIS_PASSWORD,
    key_prefix="vantumiqp_sqllab_",
)


class CeleryConfig:
    broker_url = _build_redis_url(REDIS_CELERY_DB)
    imports = (
        "superset.sql_lab",
        "superset.tasks.deletion_retention",
        "superset.tasks.scheduler",
        "superset.tasks.thumbnails",
        "superset.tasks.cache",
        "superset.tasks.export_dashboard_excel",
    )
    result_backend = _build_redis_url(REDIS_RESULTS_DB)
    worker_prefetch_multiplier = 1
    task_acks_late = False
    beat_schedule = {
        "reports.scheduler": {
            "task": "reports.scheduler",
            "schedule": crontab(minute="*", hour="*"),
        },
        "reports.prune_log": {
            "task": "reports.prune_log",
            "schedule": crontab(minute=10, hour=0),
        },
        "deletion_retention.purge_soft_deleted": {
            "task": "deletion_retention.purge_soft_deleted",
            "schedule": crontab(minute=0, hour=0),
        },
    }


CELERY_CONFIG = CeleryConfig

FEATURE_FLAGS = {
    "ALERT_REPORTS": True,
    "DATASET_FOLDERS": True,
    "ENABLE_EXTENSIONS": True,
    "MOBILE_CONSUMPTION_MODE": True,
    "SEMANTIC_LAYERS": True,
}

ALERT_REPORTS_NOTIFICATION_DRY_RUN = _env_bool(
    "ALERT_REPORTS_NOTIFICATION_DRY_RUN", True
)
SQLLAB_CTAS_NO_LIMIT = True
SCARF_ANALYTICS = _env_bool("SCARF_ANALYTICS", False)

WEBDRIVER_BASEURL = os.getenv(
    "WEBDRIVER_BASEURL",
    f"http://vantumiqp-web:{os.getenv('SUPERSET_PORT', '8088')}/",
)
WEBDRIVER_BASEURL_USER_FRIENDLY = os.getenv(
    "WEBDRIVER_BASEURL_USER_FRIENDLY",
    "https://demo.vantumiqp.com/",
)

# MCP service settings (shared by web API keys and the dedicated MCP service)
SUPERSET_WEBSERVER_ADDRESS = os.getenv(
    "SUPERSET_WEBSERVER_ADDRESS",
    WEBDRIVER_BASEURL_USER_FRIENDLY.rstrip("/"),
)
FAB_API_KEY_ENABLED = _env_bool("FAB_API_KEY_ENABLED", True)
MCP_API_KEY_ENABLED = _env_bool("MCP_API_KEY_ENABLED", True)
MCP_AUTH_ENABLED = _env_bool("MCP_AUTH_ENABLED", False)
MCP_STATELESS_HTTP = _env_bool("MCP_STATELESS_HTTP", True)

if MCP_AUTH_ENABLED:
    MCP_JWT_ALGORITHM = os.getenv("MCP_JWT_ALGORITHM", "HS256")
    MCP_JWT_ISSUER = os.getenv("MCP_JWT_ISSUER", SUPERSET_WEBSERVER_ADDRESS)
    MCP_JWT_AUDIENCE = os.getenv("MCP_JWT_AUDIENCE", "vantumiqp-mcp")
    if os.getenv("MCP_JWT_SECRET"):
        MCP_JWT_SECRET: str | None = os.getenv("MCP_JWT_SECRET")
    if os.getenv("MCP_JWKS_URI"):
        MCP_JWKS_URI: str | None = os.getenv("MCP_JWKS_URI")
    if os.getenv("MCP_JWT_PUBLIC_KEY"):
        MCP_JWT_PUBLIC_KEY: str | None = os.getenv("MCP_JWT_PUBLIC_KEY")

LOG_LEVEL = getattr(
    logging, os.getenv("SUPERSET_LOG_LEVEL", "INFO").upper(), logging.INFO
)

# Optional runtime override hook
try:
    import superset_config_docker  # type: ignore[import-not-found]
    from superset_config_docker import *  # noqa: F403

    logger.info(
        "Loaded runtime override configuration at [%s]",
        superset_config_docker.__file__,
    )
except ImportError:
    pass
