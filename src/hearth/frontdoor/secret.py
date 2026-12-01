"""The secret only hearth and its front door share, which signs what hearth sends it
(see sending), so the front door takes nothing from anyone else.

It is made once, the first time it is needed, and kept in the data folder, readable
by this user alone where the system allows it. The front door run on this machine is
given it as it starts (see local); the real one has it in its settings on its host,
put there by hand when it goes live. It is never sent anywhere.
"""

import os
import secrets
from pathlib import Path

from hearth.config import ConfigError

# How many random bytes the secret is made of.
SECRET_BYTES = 32


def load_secret(path: Path) -> str:
    """The secret kept at `path`, made and kept there first if there is none yet.
    Raises ConfigError if the file there is empty."""
    try:
        kept = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        pass
    else:
        with os.fdopen(kept, "w", encoding="utf-8") as file:
            file.write(secrets.token_urlsafe(SECRET_BYTES) + "\n")
    secret = path.read_text(encoding="utf-8").strip()
    if not secret:
        raise ConfigError(
            f"The front door's secret, {path}, is empty. Delete it, and a new one "
            "is made; the front door on its host then needs the new one."
        )
    return secret
