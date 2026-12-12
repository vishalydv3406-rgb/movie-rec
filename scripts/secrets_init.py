"""Generate installation-specific keys once on private Compose volumes."""

import os
from pathlib import Path
from secrets import token_urlsafe

for name in ("postgres", "jwt"):
    path = Path("/keys") / name
    if not path.exists():
        path.write_text(token_urlsafe(48))
    os.chown(path, 10001, 10001)
    path.chmod(0o400)
