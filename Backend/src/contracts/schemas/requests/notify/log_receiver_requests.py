"""Log server request shapes."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

Host = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=253, pattern=r"^[A-Za-z0-9._:-]+$"
    ),
]


class LogReceiverSave(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)]
    enabled: bool = True
    host: Host
    port: int = Field(ge=1, le=65535)
    transport: Literal["udp", "tcp", "tls"] = "tls"
    format: Literal["cef", "leef", "json"] = "cef"
    counted: bool = False
    ca_pem: str | None = Field(None, max_length=50_000)
    with_views: bool = False
    from_start: bool = False
