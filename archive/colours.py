"""Keep colours from the old forum readable on the archive's dark background."""

from __future__ import annotations

import re

BACKGROUND_LUMINANCE = 0.0055  # the page background, #0b1016
MIN_CONTRAST = 4.5
HEX = re.compile(r"^#?([0-9a-fA-F]{6}|[0-9a-fA-F]{3})$")


def _channels(hex_colour: str) -> list[int] | None:
    match = HEX.match(hex_colour.strip())
    if not match:
        return None
    digits = match.group(1)
    if len(digits) == 3:
        digits = "".join(digit * 2 for digit in digits)
    return [int(digits[i:i + 2], 16) for i in (0, 2, 4)]


def _contrast(channels: list[int]) -> float:
    linear = [c / 255 for c in channels]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in linear]
    luminance = 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]
    return (luminance + 0.05) / (BACKGROUND_LUMINANCE + 0.05)


def readable(hex_colour: str) -> str | None:
    """The colour, lightened toward white until it reads on the background; None if not a hex colour."""
    channels = _channels(hex_colour)
    if channels is None:
        return None
    for step in range(11):
        mix = [round(c + (255 - c) * step / 10) for c in channels]
        if _contrast(mix) >= MIN_CONTRAST:
            return "#" + "".join(f"{c:02x}" for c in mix)
    return "#ffffff"
