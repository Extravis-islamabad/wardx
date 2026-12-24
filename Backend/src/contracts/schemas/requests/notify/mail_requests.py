"""Mail request shapes."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

Host = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=253, pattern=r"^[A-Za-z0-9._:-]+$"
    ),
]


class MailServerSave(BaseModel):
    enabled: bool = True
    host: Host
    port: int = Field(ge=1, le=65535)
    security: Literal["tls", "starttls", "none"] = "starttls"
    ca_pem: str | None = Field(None, max_length=50_000)
    username: Annotated[str, StringConstraints(strip_whitespace=True, max_length=255)] = ""
    # A new one, or left out to keep the one there is.
    password: str | None = Field(None, min_length=1, max_length=500)
    from_address: Annotated[
        str,
        StringConstraints(strip_whitespace=True, max_length=255, pattern=r"^[^@\s<>]+@[^@\s<>]+$"),
    ]
    from_name: Annotated[
        str, StringConstraints(strip_whitespace=True, max_length=80, pattern=r"^[^\r\n]*$")
    ] = "PAMX"
    console_url: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=8, max_length=500)
    ]
    brief: bool = False


class MailWishes(BaseModel):
    """What about someone wants e-mail."""

    to_decide: bool = True
    my_requests: bool = True
    reports: bool = True
    events: bool = True
