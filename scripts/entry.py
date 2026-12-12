"""Resolve file-mounted Compose secrets without printing them."""

import os
import sys
from pathlib import Path

if Path("/keys/jwt").exists():
    os.environ["JWT_SECRET"] = Path("/keys/jwt").read_text().strip()
    password = Path("/keys/postgres").read_text().strip()
    os.environ["DATABASE_URL"] = f"postgresql+psycopg://matinee:{password}@postgres/matinee"
os.execvp(sys.argv[1], sys.argv[1:])
