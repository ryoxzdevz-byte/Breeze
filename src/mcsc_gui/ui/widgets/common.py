"""Small helpers to build themed widgets consistently."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QAbstractButton,
    QFrame,
    QLabel,
    QPushButton,
    QSizePolicy,
    QWidget,
)

from mcsc_gui.ui.theme.icons import icon
from mcsc_gui.ui.theme.tokens import TOKENS


def repolish(widget: QWidget) -> None:
    """Re-apply the stylesheet after a dynamic property changed."""
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
    widget.update()


def set_prop(widget: QWidget, name: str, value) -> None:
    """Set a dynamic style property and refresh the widget's style."""
    if widget.property(name) != value:
        widget.setProperty(name, value)
        repolish(widget)


def button(
    text: str = "",
    icon_name: str | None = None,
    *,
    variant: str = "secondary",
    tooltip: str | None = None,
    parent: QWidget | None = None,
    icon_color: str | None = None,
    tone: str | None = None,
) -> QPushButton:
    """A themed push button (``variant``: primary, secondary, danger, ghost, icon, nav).

    ``tone`` tints the hover/pressed colors by intent: ``success`` (start),
    ``warning`` (restart, auto fix) or ``danger`` (delete, stop, backup).
    """
    btn = QPushButton(text, parent)
    btn.setProperty("variant", variant)
    if tone:
        btn.setProperty("tone", tone)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    if icon_name:
        from mcsc_gui.ui.theme.tokens import TOKENS  # pylint: disable=import-outside-toplevel

        color = icon_color
        if color is None:
            color = {
                "primary": TOKENS.palette.text_on_accent,
                "danger": "#ffffff",
            }.get(variant)
        btn.setIcon(icon(icon_name, color))
        btn.setIconSize(QSize(18, 18))
    if tooltip:
        btn.setToolTip(tooltip)
        btn.setAccessibleName(tooltip)
    elif text:
        btn.setAccessibleName(text)
    return btn


def icon_button(icon_name: str, tooltip: str, *, parent: QWidget | None = None,
                color: str | None = None) -> QPushButton:
    """A square, borderless icon button with a tooltip (required for accessibility)."""
    return button("", icon_name, variant="icon", tooltip=tooltip, parent=parent, icon_color=color)


def label(text: str = "", role: str | None = None, *, parent: QWidget | None = None,
          wrap: bool = False) -> QLabel:
    """A themed label (``role``: display, headline, title, muted, caption, error, overline)."""
    lbl = QLabel(text, parent)
    if role:
        lbl.setProperty("role", role)
    if wrap:
        lbl.setWordWrap(True)
    return lbl


class ToggleSwitch(QAbstractButton):
    """A real checkable button drawn as one switch (no text and no duplicate control)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("ToggleSwitch")
        self.setCheckable(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(44, 24)
        self.toggled.connect(self.update)

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt API
        return self.size()

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt API
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        palette = TOKENS.palette
        checked = self.isChecked()
        track = self.rect().adjusted(1, 1, -1, -1)
        painter.setPen(QColor(palette.accent_hover) if self.hasFocus()
                       else Qt.PenStyle.NoPen)
        painter.setBrush(QColor(palette.accent if checked else palette.text_disabled))
        painter.drawRoundedRect(track, track.height() / 2, track.height() / 2)
        diameter = min(self.height() - 8, self.width() // 2)
        inset = (self.height() - diameter) / 2
        left = self.width() - diameter - inset if checked else inset
        knob = QRectF(left, inset, diameter, diameter).adjusted(1, 1, -1, -1)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(palette.text_on_accent if checked else palette.surface_raised))
        painter.drawEllipse(knob)


def separator(parent: QWidget | None = None) -> QFrame:
    line = QFrame(parent)
    line.setObjectName("Separator")
    line.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    return line
