"""Asking a company's own system whether someone passed the second step."""

from __future__ import annotations


class Unavailable(Exception):
    """The system gave no usable answer; says nothing about the person. User-facing."""


class Refused(Exception):
    """The system said no. The message is for the activity log, and user-facing."""
