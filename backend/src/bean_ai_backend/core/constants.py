from datetime import timedelta
from pathlib import Path

POOL_SIZE = 5
POOL_TIMEOUT_SECONDS = 10
CONNECT_TIMEOUT_SECONDS = 10

# Postgres's own default names, so models and migrations agree on every constraint's name.
NAMING_CONVENTION = {
    "pk": "%(table_name)s_pkey",
    "fk": "%(table_name)s_%(column_0_name)s_fkey",
    "uq": "%(table_name)s_%(column_0_N_name)s_key",
}

# Relative to the working directory, like models.yaml: backend/ locally, /app in the image.
ALEMBIC_INI = Path("alembic.ini")
ALEMBIC_VERSION_TABLE = "alembic_version"
# Pods starting at the same time wait for each other on this.
MIGRATION_LOCK_KEY = 7_317_291_004
MIGRATION_LOCK_TIMEOUT = "30s"

# The GPU lock frees itself this long after the holder's last message.
MODEL_LOCK_DURATION = timedelta(minutes=30)
# What the countdown for a model switch starts from. Measured 2026-12-30: 66 s to the coder, 41 s to
# the 14B.
MODEL_SWITCH_DURATION = timedelta(seconds=70)

REQUEST_ID_HEADER = "X-Request-ID"
# Asked for every few seconds, so only their failures are logged.
QUIET_PATHS = frozenset({"/api/health", "/api/gpu-lock", "/api/gpu-stats"})

# When the nightly jobs start, in settings.timezone.
NIGHTLY_HOUR = 3
NIGHTLY_MINUTE = 30
