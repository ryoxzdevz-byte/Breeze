"""
Design tokens: the single source of truth for the look of the app (FR-027).

Widgets never hard-code colors or sizes: they read them from :data:`TOKENS`, and
the global stylesheet is generated from them (see :mod:`.qss`). A light theme
would be another :class:`Palette` instance.

Style "Aurora": calm, rounded surfaces, hairline borders and one indigo accent.
It is intentionally different from the chunky pixel/blocks style Crafty used to
share with MCSC: display text is a clean UI sans, cards are soft panels and the
only strong color is the accent.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Palette:
    """Colors (hex or rgba strings understood by both QSS and QColor)."""

    background: str = "#0e1116"
    surface: str = "#141924"          # sidebar, title bar, inset panels
    surface_raised: str = "#1a2130"   # cards, tiles, toasts
    surface_hover: str = "#232c3e"
    surface_sunken: str = "#0a0d13"   # inputs, empty segments, bevel edge
    border: str = "#2a3448"
    border_strong: str = "#3d4a63"
    overlay: str = "rgba(4, 6, 10, 195)"

    text: str = "#eef2f8"
    text_muted: str = "#9aa6bd"
    text_disabled: str = "#5a6478"
    text_on_accent: str = "#0b1020"

    accent: str = "#6d8bff"           # periwinkle: the one strong color
    accent_hover: str = "#8aa2ff"
    accent_pressed: str = "#5878f0"
    accent_shadow: str = "#2d3f8f"    # pressed edge of accent blocks
    accent_soft: str = "rgba(109, 139, 255, 38)"
    accent_text: str = "#aebcff"

    danger: str = "#ff5c6c"
    danger_hover: str = "#ff7583"
    danger_shadow: str = "#8f2a33"
    danger_text: str = "#ff9aa3"
    danger_soft: str = "rgba(255, 92, 108, 35)"
    warning: str = "#ffb454"
    warning_text: str = "#ffc97a"
    warning_shadow: str = "#5c4320"
    warning_soft: str = "rgba(255, 180, 84, 30)"
    info: str = "#56c8ff"
    success: str = "#46d39a"
    dirt: str = "#c08457"             # secondary decorative color

    console_background: str = "#080a0f"
    console_border: str = "#1f2736"


@dataclass(frozen=True)
class Radii:
    card: int = 12
    dialog: int = 16
    control: int = 8
    pill: int = 999


@dataclass(frozen=True)
class Borders:
    width: int = 1       # every outline
    bevel: int = 2       # subtle bottom edge of buttons
    card_bevel: int = 2  # subtle bottom edge of cards


@dataclass(frozen=True)
class Spacing:
    xs: int = 4
    sm: int = 8
    md: int = 12
    lg: int = 16
    xl: int = 24
    xxl: int = 32


@dataclass(frozen=True)
class Typography:
    # Bundled in static/fonts (OFL), with system fallbacks if missing.
    display_family: str = '"Segoe UI Variable Display", "Inter", "Segoe UI", sans-serif'
    family: str = '"Segoe UI Variable Text", "Inter", "Segoe UI", sans-serif'
    mono_family: str = '"Cascadia Mono", "Consolas", "DejaVu Sans Mono", monospace'
    # Scale (px): caption, body, title, headline, display
    caption: int = 12
    body: int = 14
    title: int = 16
    headline: int = 24
    display: int = 30


@dataclass(frozen=True)
class Motion:
    fast_ms: int = 150
    normal_ms: int = 180
    slow_ms: int = 200


@dataclass(frozen=True)
class Tokens:
    palette: Palette = field(default_factory=Palette)
    radii: Radii = field(default_factory=Radii)
    borders: Borders = field(default_factory=Borders)
    spacing: Spacing = field(default_factory=Spacing)
    typography: Typography = field(default_factory=Typography)
    motion: Motion = field(default_factory=Motion)

    sidebar_width: int = 244
    title_bar_height: int = 52
    control_height: int = 36
    # Inner padding of a full page. Embedded widgets use zero, so their content
    # lines up with the page header instead of being inset twice.
    page_padding_x: int = 28
    page_padding_y: int = 22


TOKENS = Tokens()
