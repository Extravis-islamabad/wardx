"""Request shapes of extra locks."""

from __future__ import annotations

import uuid

from pydantic import BaseModel, Field, SecretStr

_PASSWORD = Field(min_length=1, max_length=255)


class LockPasswordSet(BaseModel):
    new: SecretStr = Field(min_length=12, max_length=255)
    # To change one: the one so far.
    current: SecretStr | None = Field(None, max_length=255)


class ExtraLockCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100, pattern=r"\S")
    description: str | None = Field(None, max_length=1000)
    password: SecretStr = _PASSWORD


class ExtraLockMemberAdd(BaseModel):
    user_id: uuid.UUID
    password: SecretStr = _PASSWORD


class AccountLockPut(BaseModel):
    lock_id: uuid.UUID
    password: SecretStr = _PASSWORD


class AccountLockTakeOff(BaseModel):
    password: SecretStr | None = Field(None, max_length=255)
    # Without the lock password: the stored password is thrown away.
    discard: bool = False
