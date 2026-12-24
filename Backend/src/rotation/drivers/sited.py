"""Lets every driver reach targets in sites (src/transport/sites.py) without knowing of them."""

from __future__ import annotations

import inspect
from typing import Any

from src.rotation.drivers.base import DriverError, Outcome, StepResult, TargetRef
from src.transport.sites import SiteOffline, reached


class SitedDriver:
    """The driver, whose calls about a target in a site go through that site's engine."""

    def __init__(self, driver: Any) -> None:
        self._driver = driver

    def __getattr__(self, name: str) -> Any:
        found = getattr(self._driver, name)
        if not inspect.iscoroutinefunction(found):
            return found

        async def call(*args, **kwargs):
            if not (args and isinstance(args[0], TargetRef) and args[0].site_id):
                return await found(*args, **kwargs)
            try:
                async with reached(args[0]) as near:
                    return await found(near, *args[1:], **kwargs)
            except SiteOffline as exc:
                result = StepResult(Outcome.UNREACHABLE, f"Could not reach {args[0].name}: {exc}")
                if name == "verify":
                    return result
                raise DriverError(result) from exc

        return call
