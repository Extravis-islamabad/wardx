"""Fetch passwords and keys from PAMX at run time, instead of keeping them in files.

from pamx import Client

pamx = Client.from_env()
login = pamx.get("db-01", username="app")
connect(login.address, login.username, login.password)
"""

from pamx.client import (
    Client,
    ConfigError,
    Credential,
    PamxError,
    Refused,
    Unreachable,
)

__version__ = "1.0.0"
__all__ = ["Client", "ConfigError", "Credential", "PamxError", "Refused", "Unreachable"]
