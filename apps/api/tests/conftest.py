"""Test isolation.

Real environment variables take precedence over the root ``.env`` file, so pinning them here
stops the suite from reading ``STORAGE_BACKEND=postgres`` and writing test data into the
development database. PostgreSQL tests opt in explicitly through ``TEST_DATABASE_URL``.
"""

import os

os.environ["STORAGE_BACKEND"] = "memory"
os.environ["AGENT_BACKEND"] = "mock"
os.environ["AUTH_REQUIRED"] = "false"
os.environ["FREE_GENERATIONS_PER_DEVICE"] = "0"
