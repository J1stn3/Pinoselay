"""Shared validators for names, network fields, and match settings."""

from __future__ import annotations

import ipaddress
import re

from corebreak.utilities.math_utils import finite

_NAME = re.compile(r"^[A-Za-z0-9 _\-]{3,16}$")


def clean_username(value: str) -> str:
    text = " ".join(str(value).strip().split())
    if not _NAME.match(text):
        raise ValueError("Use 3–16 letters, numbers, spaces, or hyphens.")
    return text


def clean_room_name(value: str) -> str:
    text = " ".join(str(value).strip().split())
    if not text or len(text) > 28:
        raise ValueError("Room name must be 1–28 characters.")
    if any(ord(ch) < 32 for ch in text):
        raise ValueError("Room name contains unsupported characters.")
    return text


def valid_port(value: object) -> int:
    try:
        port = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError) as exc:
        raise ValueError("Port must be a number.") from exc
    if port < 1 or port > 65535:
        raise ValueError("Port must be between 1 and 65535.")
    return port


def valid_ipv4(value: str) -> str:
    try:
        return str(ipaddress.IPv4Address(str(value).strip()))
    except ipaddress.AddressValueError as exc:
        raise ValueError("Enter a valid IPv4 address.") from exc


def bounded_number(value: object, low: float, high: float, label: str) -> float:
    if not finite(value):
        raise ValueError(f"{label} must be a finite number.")
    number = float(value)  # type: ignore[arg-type]
    if number < low or number > high:
        raise ValueError(f"{label} must be between {low:g} and {high:g}.")
    return number


def one_of(value: str, allowed: set[str], label: str) -> str:
    if value not in allowed:
        raise ValueError(f"Unknown {label}.")
    return value
