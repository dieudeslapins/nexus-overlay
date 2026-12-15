#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Nexus Overlay
=============

Overlay de bureau léger, portable et toujours au premier plan pour Windows 10/11.

- Une fenêtre indépendante par widget, déplaçable et verrouillable.
- Barre façon Xbox Game Bar (Alt+G) : activation des widgets, paramètres.
- Clic-à-travers quand la barre est fermée ; widgets interactifs sinon.
- Widgets modulaires (BaseWidget + registre @register_widget).
- Widget Performances (CPU / RAM / GPU).
- Widget Multimédia (VLC direct, SMTC Windows) et Steam (détection + cover).
- Opacité par widget appliquée au fond uniquement (texte toujours opaque).
- Fenêtre de paramètres séparée (opacités, widgets, raccourcis, VLC).
- Raccourcis globaux configurables (Alt+G par défaut).
- Configuration 100 % locale dans config.json, à côté du script/exe.

Auteur : Nexus Overlay
Licence : MIT
"""

from __future__ import annotations

import asyncio
import base64
import copy
import ctypes
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path
from typing import Optional

# ---------------------------------------------------------------------------
# Dépendances obligatoires
# ---------------------------------------------------------------------------

def _fatal(message: str) -> None:
    """Affiche une erreur lisible même si la console se ferme (double-clic)."""
    print(message)
    try:
        if os.name == "nt":
            ctypes.windll.user32.MessageBoxW(
                None, message, "Nexus Overlay — dépendance manquante", 0x00000010
            )
    except Exception:
        pass
    raise SystemExit(1)


try:
    import psutil
except ImportError:  # pragma: no cover - message destiné à l'utilisateur
    _fatal("Le module 'psutil' est requis.\n\nInstallez-le avec :\n    pip install psutil")

# Avertissement Qt sans conséquence sur les profils ICC : on le tait pour ne
# pas polluer une éventuelle console.
os.environ.setdefault("QT_LOGGING_RULES", "qt.gui.icc=false")

try:
    from PyQt6.QtCore import (
        QEvent,
        QObject,
        QPoint,
        QPointF,
        QRectF,
        QSize,
        QThread,
        Qt,
        QTimer,
        pyqtSignal,
    )
    from PyQt6.QtGui import (
        QBrush,
        QColor,
        QFont,
        QFontMetrics,
        QIcon,
        QKeySequence,
        QLinearGradient,
        QPainter,
        QPainterPath,
        QPen,
        QPixmap,
        QShortcut,
    )
    from PyQt6.QtWidgets import (
        QAbstractButton,
        QApplication,
        QCheckBox,
        QFrame,
        QGraphicsDropShadowEffect,
        QHBoxLayout,
        QLabel,
        QLineEdit,
        QMessageBox,
        QProgressBar,
        QPushButton,
        QScrollArea,
        QSizePolicy,
        QSlider,
        QStackedWidget,
        QVBoxLayout,
        QWidget,
    )
except ImportError:  # pragma: no cover
    _fatal(
        "PyQt6 est requis.\n\nInstallez-le avec :\n    pip install PyQt6\n\n"
        "Puis relancez main.py."
    )

try:
    import winreg
except ImportError:  # pragma: no cover - hors Windows
    winreg = None

# Imports statiques (et non dynamiques) pour que PyInstaller embarque bien
# les modules WinRT/SMTC dans l'exécutable --onefile.
SMTC_MODULES = None
SMTC_BACKEND = None
try:
    from winsdk.windows.media.control import (
        GlobalSystemMediaTransportControlsSessionManager as _SMTCManager,
        GlobalSystemMediaTransportControlsSessionPlaybackStatus as _SMTCStatus,
    )
    from winsdk.windows.storage.streams import DataReader as _SMTCDataReader

    SMTC_MODULES = (_SMTCManager, _SMTCStatus, _SMTCDataReader)
    SMTC_BACKEND = "winsdk"
except Exception:
    try:
        from winrt.windows.media.control import (
            GlobalSystemMediaTransportControlsSessionManager as _SMTCManager,
            GlobalSystemMediaTransportControlsSessionPlaybackStatus as _SMTCStatus,
        )
        from winrt.windows.storage.streams import DataReader as _SMTCDataReader

        SMTC_MODULES = (_SMTCManager, _SMTCStatus, _SMTCDataReader)
        SMTC_BACKEND = "winrt"
    except Exception:
        SMTC_MODULES = None
        SMTC_BACKEND = None


# ---------------------------------------------------------------------------
# Constantes générales
# ---------------------------------------------------------------------------

APP_NAME = "Nexus Overlay"
APP_VERSION = "1.0.0"
APP_ID = "NexusOverlay.Widget.1"

WINDOW_WIDTH = 370
ACCENT = "#8b5cf6"
ACCENT_LIGHT = "#a78bfa"
CYAN = "#22d3ee"
GREEN = "#4ade80"
RED = "#f87171"
AMBER = "#fbbf24"
TEXT = "#e9e9f2"
MUTED = "#8d8da8"

DEFAULT_CONFIG = {
    "version": 2,
    "window": {
        # Conservé pour la migration des anciennes configurations.
        "x": None,
        "y": None,
        "opacity": 0.94,
        "locked": False,
    },
    "widgets": {},
    "hotkeys": {
        "toggle": "alt+g",
        "settings": "ctrl+alt+g",
    },
    "vlc": {
        "hide_window": True,
    },
}

# Rempli par le décorateur @register_widget, dans l'ordre de déclaration.
WIDGET_CLASSES: list[type] = []


# ---------------------------------------------------------------------------
# Chemins et configuration portable
# ---------------------------------------------------------------------------

def base_dir() -> Path:
    """Dossier du script ou de l'exécutable PyInstaller (jamais _MEIPASS)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


CONFIG_PATH = base_dir() / "config.json"


def normalize_hotkey(value: str) -> str:
    """Normalise une combinaison ('Ctrl + Shift + G' -> 'ctrl+shift+g')."""
    if not isinstance(value, str):
        return ""
    aliases = {
        "control": "ctrl",
        "strg": "ctrl",
        "option": "alt",
        "win": "windows",
        "super": "windows",
        "meta": "windows",
        "cmd": "windows",
        "escape": "esc",
        "return": "enter",
    }
    parts = []
    for part in value.lower().replace(" ", "").split("+"):
        if not part:
            continue
        parts.append(aliases.get(part, part))
    return "+".join(parts)


def build_default_config() -> dict:
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    cfg["widgets"] = {
        cls.id: {
            "enabled": bool(cls.default_enabled),
            "x": None,
            "y": None,
            "opacity": 0.94,
        }
        for cls in WIDGET_CLASSES
    }
    return cfg


def _deep_merge(base: dict, override: dict) -> None:
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _deep_merge(base[key], value)
        else:
            base[key] = value


def _sanitize_config(cfg: dict) -> dict:
    window = cfg.setdefault("window", {})
    try:
        legacy_opacity = float(window.get("opacity", 0.94))
    except (TypeError, ValueError):
        legacy_opacity = 0.94
    legacy_opacity = max(0.15, min(1.0, legacy_opacity))
    window["opacity"] = legacy_opacity
    window["locked"] = bool(window.get("locked", False))

    hotkeys = cfg.setdefault("hotkeys", {})
    for name, default in DEFAULT_CONFIG["hotkeys"].items():
        raw = hotkeys.get(name, default)
        hotkeys[name] = normalize_hotkey(raw) if isinstance(raw, str) else default

    widgets = cfg.setdefault("widgets", {})
    for cls in WIDGET_CLASSES:
        raw = widgets.get(cls.id, cls.default_enabled)
        entry = raw if isinstance(raw, dict) else {"enabled": bool(raw)}
        entry["enabled"] = bool(entry.get("enabled", cls.default_enabled))
        for axis in ("x", "y"):
            value = entry.get(axis)
            try:
                entry[axis] = int(value) if value is not None else None
            except (TypeError, ValueError):
                entry[axis] = None
        try:
            opacity = float(entry.get("opacity", legacy_opacity))
        except (TypeError, ValueError):
            opacity = legacy_opacity
        entry["opacity"] = max(0.15, min(1.0, opacity))
        widgets[cls.id] = entry

    # Migration v1 : la position globale devient celle de « performance ».
    perf = widgets.get("performance")
    if perf is not None and perf.get("x") is None and window.get("x") is not None:
        try:
            perf["x"] = int(window["x"])
            perf["y"] = int(window["y"]) if window.get("y") is not None else None
        except (TypeError, ValueError):
            perf["x"] = perf["y"] = None

    vlc = cfg.setdefault("vlc", {})
    vlc["hide_window"] = bool(vlc.get("hide_window", True))

    cfg["version"] = 2
    return cfg


def load_config() -> dict:
    cfg = build_default_config()
    if CONFIG_PATH.exists():
        try:
            raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                _deep_merge(cfg, raw)
        except (OSError, ValueError) as exc:
            print(f"[config] Lecture impossible ({exc}), valeurs par défaut utilisées.")
    return _sanitize_config(cfg)


def save_config(cfg: dict) -> bool:
    """Écriture atomique, uniquement dans le dossier de l'application."""
    try:
        tmp = CONFIG_PATH.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps(cfg, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        os.replace(tmp, CONFIG_PATH)
        return True
    except OSError as exc:
        print(f"[config] Écriture impossible : {exc}")
        return False


# ---------------------------------------------------------------------------
# Petits utilitaires UI
# ---------------------------------------------------------------------------

def format_gb(value: float) -> str:
    return f"{value:.1f}".replace(".", ",")


class ElidedLabel(QLabel):
    """QLabel qui tronque proprement son texte et conserve un tooltip complet."""

    def __init__(self, text: str = "", parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._full_text = text or ""
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setToolTip(self._full_text)
        self._apply_elide()

    def setText(self, text: str) -> None:  # noqa: N802 (API Qt)
        self._full_text = text or ""
        self.setToolTip(self._full_text)
        self._apply_elide()

    def fullText(self) -> str:  # noqa: N802
        return self._full_text

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._apply_elide()

    def _apply_elide(self) -> None:
        width = max(0, self.width() - 2)
        if width <= 0:
            super().setText("")
            return
        metrics = QFontMetrics(self.font())
        super().setText(
            metrics.elidedText(self._full_text, Qt.TextElideMode.ElideRight, width)
        )


def make_icon_button(text: str, tooltip: str, size: int = 28) -> QPushButton:
    button = QPushButton(text)
    button.setObjectName("IconButton")
    button.setFixedSize(size, size)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setToolTip(tooltip)
    button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    return button


def make_lock_icon(locked: bool, color: str = "#c9c9dd") -> QIcon:
    """Petit cadenas dessiné (monochrome), pour éviter les emojis colorés."""
    pixmap = QPixmap(32, 32)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    pen = QPen(QColor(color), 2.2)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    if locked:
        painter.drawArc(QRectF(10, 4, 12, 15), 0, 180 * 16)
        painter.drawLine(10, 11, 10, 17)
        painter.drawLine(22, 11, 22, 17)
    else:
        painter.drawArc(QRectF(12, 3, 12, 14), 0, 180 * 16)
        painter.drawLine(12, 10, 12, 17)
        painter.drawLine(24, 10, 24, 13)

    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(color))
    painter.drawRoundedRect(QRectF(7, 15, 18, 13), 3.5, 3.5)
    painter.setBrush(QColor("#101017"))
    painter.drawEllipse(QRectF(14.2, 18.8, 3.6, 3.6))
    painter.drawRoundedRect(QRectF(15.3, 21.3, 1.4, 4.2), 0.7, 0.7)
    painter.end()
    return QIcon(pixmap)


def _icon_from_painter(size: int, draw) -> QIcon:
    """Construit une QIcon en laissant le dessin à une fonction QPainter."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    try:
        draw(painter, float(size))
    finally:
        painter.end()
    return QIcon(pixmap)


def make_gear_icon(color: str = "#c9c9dd", size: int = 32) -> QIcon:
    """Engrenage dessiné à la main, sans icône système ni emoji."""

    def draw(painter: QPainter, s: float) -> None:
        painter.translate(s / 2.0, s / 2.0)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(color))
        for index in range(8):
            painter.save()
            painter.rotate(index * 45.0)
            painter.drawRoundedRect(
                QRectF(-s * 0.085, -s * 0.455, s * 0.17, s * 0.21),
                s * 0.035,
                s * 0.035,
            )
            painter.restore()
        painter.drawEllipse(QRectF(-s * 0.30, -s * 0.30, s * 0.60, s * 0.60))
        # Trou central réellement transparent (pas de couleur de fond supposée).
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QRectF(-s * 0.13, -s * 0.13, s * 0.26, s * 0.26))

    return _icon_from_painter(size, draw)


def make_power_icon(color: str = "#c9c9dd", size: int = 32) -> QIcon:
    """Bouton d'alimentation dessiné (arc + trait vertical)."""

    def draw(painter: QPainter, s: float) -> None:
        pen = QPen(QColor(color), max(1.6, s * 0.075))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawArc(QRectF(s * 0.22, s * 0.24, s * 0.56, s * 0.56), 135 * 16, 270 * 16)
        painter.drawLine(
            QPointF(s * 0.5, s * 0.16), QPointF(s * 0.5, s * 0.5)
        )

    return _icon_from_painter(size, draw)


def make_transport_icon(
    kind: str, color: str = "#e2e2f0", size: int = 32
) -> QIcon:
    """Icônes de lecture (play, pause, précédent, suivant) dessinées à la main."""

    def triangle(painter: QPainter, points: tuple[QPointF, QPointF, QPointF]) -> None:
        path = QPainterPath()
        path.moveTo(points[0])
        path.lineTo(points[1])
        path.lineTo(points[2])
        path.closeSubpath()
        painter.drawPath(path)

    def draw(painter: QPainter, s: float) -> None:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(color))
        if kind == "play":
            triangle(
                painter,
                (
                    QPointF(s * 0.36, s * 0.24),
                    QPointF(s * 0.36, s * 0.76),
                    QPointF(s * 0.76, s * 0.5),
                ),
            )
        elif kind == "pause":
            painter.drawRoundedRect(
                QRectF(s * 0.31, s * 0.25, s * 0.13, s * 0.50), s * 0.05, s * 0.05
            )
            painter.drawRoundedRect(
                QRectF(s * 0.56, s * 0.25, s * 0.13, s * 0.50), s * 0.05, s * 0.05
            )
        elif kind == "prev":
            painter.drawRoundedRect(
                QRectF(s * 0.24, s * 0.26, s * 0.10, s * 0.48), s * 0.04, s * 0.04
            )
            triangle(
                painter,
                (
                    QPointF(s * 0.78, s * 0.24),
                    QPointF(s * 0.78, s * 0.76),
                    QPointF(s * 0.40, s * 0.5),
                ),
            )
        elif kind == "next":
            painter.drawRoundedRect(
                QRectF(s * 0.66, s * 0.26, s * 0.10, s * 0.48), s * 0.04, s * 0.04
            )
            triangle(
                painter,
                (
                    QPointF(s * 0.22, s * 0.24),
                    QPointF(s * 0.22, s * 0.76),
                    QPointF(s * 0.60, s * 0.5),
                ),
            )

    return _icon_from_painter(size, draw)


def make_speaker_icon(
    color: str = "#c9c9dd", muted: bool = False, size: int = 32
) -> QIcon:
    """Petit haut-parleur dessiné ; une croix remplace les ondes si muet."""

    def draw(painter: QPainter, s: float) -> None:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(color))
        path = QPainterPath()
        path.moveTo(s * 0.14, s * 0.38)
        path.lineTo(s * 0.30, s * 0.38)
        path.lineTo(s * 0.48, s * 0.20)
        path.lineTo(s * 0.48, s * 0.80)
        path.lineTo(s * 0.30, s * 0.62)
        path.lineTo(s * 0.14, s * 0.62)
        path.closeSubpath()
        painter.drawPath(path)

        pen = QPen(QColor(color), max(1.3, s * 0.065))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if muted:
            painter.drawLine(
                QPointF(s * 0.60, s * 0.38), QPointF(s * 0.82, s * 0.62)
            )
            painter.drawLine(
                QPointF(s * 0.82, s * 0.38), QPointF(s * 0.60, s * 0.62)
            )
        else:
            painter.drawArc(QRectF(s * 0.48, s * 0.32, s * 0.20, s * 0.36), -55 * 16, 110 * 16)
            painter.drawArc(QRectF(s * 0.42, s * 0.22, s * 0.34, s * 0.56), -55 * 16, 110 * 16)

    return _icon_from_painter(size, draw)


def make_chevron_icon(
    expanded: bool = False, color: str = "#c9c9dd", size: int = 32
) -> QIcon:
    """Petit chevron vers le bas (ou vers le haut quand le panneau est ouvert)."""

    def draw(painter: QPainter, s: float) -> None:
        pen = QPen(QColor(color), max(1.6, s * 0.09))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if expanded:
            path = QPainterPath()
            path.moveTo(s * 0.26, s * 0.62)
            path.lineTo(s * 0.50, s * 0.36)
            path.lineTo(s * 0.74, s * 0.62)
        else:
            path = QPainterPath()
            path.moveTo(s * 0.26, s * 0.38)
            path.lineTo(s * 0.50, s * 0.64)
            path.lineTo(s * 0.74, s * 0.38)
        painter.drawPath(path)

    return _icon_from_painter(size, draw)


def make_eye_icon(
    hidden: bool = False, color: str = "#d8d8e8", size: int = 32
) -> QIcon:
    """Œil dessiné : ouvert = masquer la fenêtre, barré = la réafficher."""

    def draw(painter: QPainter, s: float) -> None:
        pen = QPen(QColor(color), max(1.5, s * 0.075))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        outline = QPainterPath()
        outline.moveTo(s * 0.09, s * 0.50)
        outline.cubicTo(s * 0.28, s * 0.20, s * 0.72, s * 0.20, s * 0.91, s * 0.50)
        outline.cubicTo(s * 0.72, s * 0.80, s * 0.28, s * 0.80, s * 0.09, s * 0.50)
        painter.drawPath(outline)
        if hidden:
            painter.drawLine(
                QPointF(s * 0.18, s * 0.18), QPointF(s * 0.82, s * 0.82)
            )
        else:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(color))
            painter.drawEllipse(QPointF(s * 0.50, s * 0.50), s * 0.135, s * 0.135)

    return _icon_from_painter(size, draw)


def rounded_cover(
    data: Optional[bytes],
    size: int,
    glyph: str,
    color_a: str = "#312452",
    color_b: str = "#1a2233",
) -> QPixmap:
    """Construit une vignette arrondie à partir d'octets d'image."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

    radius = 12.0
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, size, size), radius, radius)
    painter.setClipPath(path)

    loaded = None
    if data:
        candidate = QPixmap()
        if candidate.loadFromData(data) and not candidate.isNull():
            loaded = candidate

    if loaded is not None:
        scaled = loaded.scaled(
            size,
            size,
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        )
        src_x = max(0, (scaled.width() - size) // 2)
        src_y = max(0, (scaled.height() - size) // 2)
        painter.drawPixmap(0, 0, scaled, src_x, src_y, size, size)
    else:
        gradient = QLinearGradient(0, 0, size, size)
        gradient.setColorAt(0.0, QColor(color_a))
        gradient.setColorAt(1.0, QColor(color_b))
        painter.fillPath(path, QBrush(gradient))
        painter.setPen(QColor(255, 255, 255, 105))
        font = QFont("Segoe UI", max(10, int(size * 0.34)))
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(
            QRectF(0, 0, size, size),
            Qt.AlignmentFlag.AlignCenter,
            glyph,
        )

    painter.setClipping(False)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(QColor(255, 255, 255, 32), 1))
    painter.drawRoundedRect(QRectF(0.5, 0.5, size - 1, size - 1), radius, radius)
    painter.end()
    return pixmap


def make_app_icon() -> QIcon:
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    gradient = QLinearGradient(0, 0, 64, 64)
    gradient.setColorAt(0.0, QColor(ACCENT))
    gradient.setColorAt(1.0, QColor(CYAN))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(gradient))
    painter.drawRoundedRect(QRectF(2, 2, 60, 60), 16, 16)
    painter.setPen(QColor("#ffffff"))
    font = QFont("Segoe UI", 30)
    font.setBold(True)
    painter.setFont(font)
    painter.drawText(
        QRectF(0, 0, 64, 64),
        Qt.AlignmentFlag.AlignCenter,
        "N",
    )
    painter.end()
    return QIcon(pixmap)


# ---------------------------------------------------------------------------
# Raccourcis clavier globaux
# ---------------------------------------------------------------------------

class HotkeyManager(QObject):
    toggle_requested = pyqtSignal()
    settings_requested = pyqtSignal()
    status_changed = pyqtSignal(bool, str)

    def __init__(self, parent: Optional[QObject] = None):
        super().__init__(parent)
        self._keyboard = None
        self._handles: dict[str, object] = {}
        self._current = {"toggle": "", "settings": ""}
        try:
            import keyboard  # import paresseux : le hook ne démarre qu'à l'enregistrement

            self._keyboard = keyboard
        except Exception:
            self._keyboard = None

    # -- API publique ------------------------------------------------------

    def register(self, toggle_spec: str, settings_spec: str) -> tuple[bool, str]:
        toggle_spec = normalize_hotkey(toggle_spec)
        settings_spec = normalize_hotkey(settings_spec)

        if not toggle_spec and not settings_spec:
            self.unregister_all()
            self._current = {"toggle": "", "settings": ""}
            message = "Aucun raccourci global actif."
            self.status_changed.emit(True, message)
            return True, message

        if self._keyboard is None:
            message = "Module 'keyboard' absent : pip install keyboard"
            self.status_changed.emit(False, message)
            return False, message

        modifiers = {"ctrl", "alt", "shift", "windows"}
        for name, spec in (("Afficher/masquer", toggle_spec), ("Paramètres", settings_spec)):
            if spec and not any(part not in modifiers for part in spec.split("+")):
                message = f"{name} : ajoutez une touche (ex. alt+g)."
                self.status_changed.emit(False, message)
                return False, message
        if toggle_spec and toggle_spec == settings_spec:
            message = "Les deux raccourcis doivent être différents."
            self.status_changed.emit(False, message)
            return False, message

        previous = dict(self._current)
        self.unregister_all()
        specs = {"toggle": toggle_spec, "settings": settings_spec}

        try:
            for spec in specs.values():
                if spec:
                    self._keyboard.parse_hotkey(spec)  # validation
            for name, spec in specs.items():
                if not spec:
                    continue
                callback = self._on_toggle if name == "toggle" else self._on_settings
                handle = self._keyboard.add_hotkey(spec, callback, suppress=False)
                self._handles[name] = handle
        except Exception as exc:
            self.unregister_all()
            self._restore(previous)
            message = f"Raccourci invalide ou déjà utilisé : {exc}"
            self.status_changed.emit(False, message)
            return False, message

        self._current = specs
        message = " | ".join(
            f"{'Afficher/masquer' if k == 'toggle' else 'Paramètres'} : {v}"
            for k, v in specs.items()
            if v
        )
        self.status_changed.emit(True, message)
        return True, message

    def unregister_all(self) -> None:
        if self._keyboard is None:
            self._handles.clear()
            return
        for handle in list(self._handles.values()):
            try:
                self._keyboard.remove_hotkey(handle)
            except Exception:
                try:
                    handle.remove()  # type: ignore[attr-defined]
                except Exception:
                    pass
        self._handles.clear()

    # -- interne -----------------------------------------------------------

    def _restore(self, specs: dict[str, str]) -> None:
        if self._keyboard is None:
            return
        restored: dict[str, object] = {}
        try:
            for name, spec in specs.items():
                if not spec:
                    continue
                callback = self._on_toggle if name == "toggle" else self._on_settings
                restored[name] = self._keyboard.add_hotkey(spec, callback, suppress=False)
            self._handles = restored
            self._current = dict(specs)
        except Exception:
            self.unregister_all()
            self._current = {"toggle": "", "settings": ""}
        if not specs:
            self._current = {"toggle": "", "settings": ""}

    def _on_toggle(self) -> None:
        self.toggle_requested.emit()

    def _on_settings(self) -> None:
        self.settings_requested.emit()


# ---------------------------------------------------------------------------
# Worker : performances système
# ---------------------------------------------------------------------------

def _gpu_display_name() -> Optional[str]:
    """Nom de la carte graphique principale, via EnumDisplayDevices."""
    if os.name != "nt":
        return None
    try:
        class _DISPLAY_DEVICEW(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.c_ulong),
                ("DeviceName", ctypes.c_wchar * 32),
                ("DeviceString", ctypes.c_wchar * 128),
                ("StateFlags", ctypes.c_ulong),
                ("DeviceID", ctypes.c_wchar * 128),
                ("DeviceKey", ctypes.c_wchar * 128),
            ]

        device = _DISPLAY_DEVICEW()
        device.cb = ctypes.sizeof(device)
        user32 = ctypes.windll.user32
        user32.EnumDisplayDevicesW.argtypes = [
            ctypes.c_wchar_p,
            ctypes.c_ulong,
            ctypes.POINTER(_DISPLAY_DEVICEW),
            ctypes.c_ulong,
        ]
        if user32.EnumDisplayDevicesW(None, 0, ctypes.byref(device), 0):
            name = device.DeviceString.strip()
            if name:
                return name
    except Exception:
        pass
    return None


class _PdhFmtValue(ctypes.Structure):
    _fields_ = [("status", ctypes.c_ulong), ("value", ctypes.c_double)]


class _PdhFmtItem(ctypes.Structure):
    _fields_ = [("name", ctypes.c_wchar_p), ("fmt", _PdhFmtValue)]


class GpuMonitor:
    """Utilisation GPU via PDH : fonctionne pour AMD, NVIDIA et Intel.

    Les compteurs « GPU Engine » exposent une instance par processus et par
    moteur (3D, copie, vidéo...). On additionne par type de moteur puis on
    garde le moteur le plus chargé, comme le Gestionnaire des tâches.
    """

    _PDH_FMT_DOUBLE = 0x00000200
    _PDH_MORE_DATA = 0x800007D2

    def __init__(self) -> None:
        self._pdh = None
        self._query = None
        self._engine = None
        self._memory = None
        self._ok = False
        self.name = _gpu_display_name()
        if os.name != "nt":
            return
        try:
            pdh = ctypes.WinDLL("pdh.dll")
            pdh.PdhOpenQueryW.argtypes = [
                ctypes.c_wchar_p,
                ctypes.c_size_t,
                ctypes.POINTER(ctypes.c_void_p),
            ]
            pdh.PdhOpenQueryW.restype = ctypes.c_ulong
            pdh.PdhAddEnglishCounterW.argtypes = [
                ctypes.c_void_p,
                ctypes.c_wchar_p,
                ctypes.c_size_t,
                ctypes.POINTER(ctypes.c_void_p),
            ]
            pdh.PdhAddEnglishCounterW.restype = ctypes.c_ulong
            pdh.PdhCollectQueryData.argtypes = [ctypes.c_void_p]
            pdh.PdhCollectQueryData.restype = ctypes.c_ulong
            pdh.PdhGetFormattedCounterArrayW.argtypes = [
                ctypes.c_void_p,
                ctypes.c_ulong,
                ctypes.POINTER(ctypes.c_ulong),
                ctypes.POINTER(ctypes.c_ulong),
                ctypes.POINTER(_PdhFmtItem),
            ]
            pdh.PdhGetFormattedCounterArrayW.restype = ctypes.c_ulong
            pdh.PdhCloseQuery.argtypes = [ctypes.c_void_p]

            query = ctypes.c_void_p()
            if pdh.PdhOpenQueryW(None, 0, ctypes.byref(query)) != 0:
                return
            engine = ctypes.c_void_p()
            memory = ctypes.c_void_p()
            engine_ok = (
                pdh.PdhAddEnglishCounterW(
                    query,
                    r"\GPU Engine(*)\Utilization Percentage",
                    0,
                    ctypes.byref(engine),
                )
                == 0
            )
            memory_ok = (
                pdh.PdhAddEnglishCounterW(
                    query,
                    r"\GPU Adapter Memory(*)\Dedicated Usage",
                    0,
                    ctypes.byref(memory),
                )
                == 0
            )
            if not engine_ok and not memory_ok:
                pdh.PdhCloseQuery(query)
                return

            self._pdh = pdh
            self._query = query
            self._engine = engine if engine_ok else None
            self._memory = memory if memory_ok else None
            # Deux relevés espacés : les compteurs de débit ont besoin d'un delta.
            pdh.PdhCollectQueryData(query)
            time.sleep(0.2)
            pdh.PdhCollectQueryData(query)
            self._ok = True
        except Exception:
            self.close()

    def _values(self, counter) -> list[tuple[str, float]]:
        if counter is None or self._pdh is None:
            return []
        try:
            size = ctypes.c_ulong(0)
            count = ctypes.c_ulong(0)
            status = self._pdh.PdhGetFormattedCounterArrayW(
                counter,
                self._PDH_FMT_DOUBLE,
                ctypes.byref(size),
                ctypes.byref(count),
                None,
            )
            if status != self._PDH_MORE_DATA or size.value <= 0:
                return []
            item_size = ctypes.sizeof(_PdhFmtItem)
            capacity = max(1, size.value // item_size + 1)
            buffer = (_PdhFmtItem * capacity)()
            status = self._pdh.PdhGetFormattedCounterArrayW(
                counter,
                self._PDH_FMT_DOUBLE,
                ctypes.byref(size),
                ctypes.byref(count),
                buffer,
            )
            if status != 0:
                return []
            values: list[tuple[str, float]] = []
            for index in range(min(count.value, capacity)):
                item = buffer[index]
                if item.fmt.status == 0:
                    values.append((item.name or "", float(item.fmt.value)))
            return values
        except Exception:
            return []

    def read(self) -> Optional[dict]:
        if not self._ok or self._pdh is None:
            return None
        try:
            self._pdh.PdhCollectQueryData(self._query)
            engines: dict[str, float] = {}
            for name, value in self._values(self._engine):
                match = re.search(r"engtype_(.+)$", name)
                key = match.group(1) if match else name
                engines[key] = engines.get(key, 0.0) + max(0.0, value)
            load = min(100.0, max(engines.values())) if engines else 0.0

            vram = None
            memory_values = self._values(self._memory)
            if memory_values:
                best = max(value for _name, value in memory_values)
                if best > 0:
                    vram = best / (1024 ** 3)

            return {
                "available": True,
                "name": self.name,
                "load": round(load, 1),
                "temp": None,
                "vram": round(vram, 2) if vram is not None else None,
            }
        except Exception:
            return None

    def close(self) -> None:
        if self._pdh is not None and self._query is not None:
            try:
                self._pdh.PdhCloseQuery(self._query)
            except Exception:
                pass
        self._pdh = None
        self._query = None
        self._engine = None
        self._memory = None
        self._ok = False


def query_gpu() -> dict:
    """Repli : NVIDIA via GPUtil, AMD via pyamdgpuinfo (dépendances optionnelles)."""
    # NVIDIA / GPUtil
    try:
        import GPUtil  # type: ignore

        gpus = GPUtil.getGPUs()
        if gpus:
            gpu = gpus[0]
            temperature = getattr(gpu, "temperature", None)
            return {
                "available": True,
                "name": getattr(gpu, "name", "GPU"),
                "load": round(float(getattr(gpu, "load", 0.0) or 0.0) * 100.0, 1),
                "temp": float(temperature) if temperature is not None else None,
                "vram": None,
            }
    except Exception:
        pass

    # AMD (dépendance optionnelle)
    try:
        import pyamdgpuinfo  # type: ignore

        if pyamdgpuinfo.get_gpu_count() > 0:
            gpu = pyamdgpuinfo.get_gpu(0)
            gpu.query_load()
            load = float(gpu.load) * 100.0
            temp = None
            try:
                gpu.query_temperature()
                temp = float(gpu.temperature)
            except Exception:
                temp = None
            return {
                "available": True,
                "name": getattr(gpu, "name", "GPU AMD"),
                "load": round(load, 1),
                "temp": temp,
                "vram": None,
            }
    except Exception:
        pass

    return {"available": False, "name": None, "load": None, "temp": None, "vram": None}


class StatsWorker(QThread):
    stats = pyqtSignal(dict)

    def __init__(self, parent: Optional[QObject] = None):
        super().__init__(parent)
        self._stop_event = threading.Event()
        self._gpu_cache = {"available": False, "name": None, "load": None, "temp": None}

    def stop(self) -> None:
        self._stop_event.set()
        if not self.wait(3000):
            self.terminate()
            self.wait(500)

    def run(self) -> None:  # noqa: D401
        psutil.cpu_percent(interval=None)  # amorce la mesure
        monitor: Optional[GpuMonitor] = None
        try:
            monitor = GpuMonitor()
        except Exception:
            monitor = None
        try:
            while not self._stop_event.is_set():
                try:
                    memory = psutil.virtual_memory()
                    gpu = monitor.read() if monitor is not None else None
                    if gpu is None:
                        gpu = query_gpu()
                    self._gpu_cache = gpu
                    data = {
                        "cpu": float(psutil.cpu_percent(interval=None)),
                        "ram_percent": float(memory.percent),
                        "ram_used": float(memory.used) / (1024 ** 3),
                        "ram_total": float(memory.total) / (1024 ** 3),
                        "gpu": dict(self._gpu_cache),
                    }
                    self.stats.emit(data)
                except Exception:
                    pass
                for _ in range(10):
                    if self._stop_event.is_set():
                        return
                    self.msleep(100)
        finally:
            if monitor is not None:
                monitor.close()


# ---------------------------------------------------------------------------
# Worker : SMTC (Windows System Media Transport Controls)
# ---------------------------------------------------------------------------

def get_smtc_modules():
    """Retourne les classes winsdk/winrt importées au démarrage du module."""
    return SMTC_MODULES


def friendly_source(app_id: str) -> str:
    source = (app_id or "").lower()
    mapping = (
        ("vlc", "VLC"),
        ("spotify", "Spotify"),
        ("msedge", "Edge"),
        ("chrome", "Chrome"),
        ("firefox", "Firefox"),
        ("opera", "Opera"),
        ("brave", "Brave"),
        ("foobar", "foobar2000"),
        ("music.ui", "Groove"),
        ("zunemusic", "Groove"),
        ("wmplayer", "Lecteur Windows"),
        ("potplayer", "PotPlayer"),
        ("mpc-hc", "MPC-HC"),
        ("tidal", "TIDAL"),
        ("deezer", "Deezer"),
        ("applemusic", "Apple Music"),
        ("aimp", "AIMP"),
    )
    for needle, label in mapping:
        if needle in source:
            return label
    tail = re.split(r"[!\\/]", app_id or "")[-1]
    return tail or "Média"


class SMTCWorker(QObject):
    """Lit la session SMTC active dans un thread asyncio dédié."""

    updated = pyqtSignal(object)

    def __init__(self, parent: Optional[QObject] = None):
        super().__init__(parent)
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._commands: queue.Queue[str] = queue.Queue()
        self._last_key = None
        self._last_cover: Optional[bytes] = None
        self._cover_attempts = 0

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run, name="nexus-smtc", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=2.5)
            self._thread = None

    def send(self, command: str) -> None:
        self._commands.put(command)

    # -- thread ------------------------------------------------------------

    def _run(self) -> None:
        co_initialized = False
        try:
            result = ctypes.windll.ole32.CoInitializeEx(None, 0)  # MTA
            co_initialized = result in (0, 1)
        except Exception:
            pass
        try:
            asyncio.run(self._main())
        except Exception as exc:
            self.updated.emit({"error": "runtime", "message": str(exc)})
        finally:
            if co_initialized:
                try:
                    ctypes.windll.ole32.CoUninitialize()
                except Exception:
                    pass

    async def _main(self) -> None:
        modules = get_smtc_modules()
        if modules is None:
            self.updated.emit(
                {
                    "error": "missing",
                    "message": "SMTC indisponible : pip install winsdk",
                }
            )
            return

        manager_class, status_enum, data_reader = modules
        try:
            manager = await manager_class.request_async()
        except Exception as exc:
            self.updated.emit({"error": "init", "message": str(exc)})
            return

        last_payload = "__initial__"
        while not self._stop_event.is_set():
            try:
                await self._process_commands(manager)
                payload = await self._read_session(manager, status_enum, data_reader)
            except Exception:
                payload = None
            if payload != last_payload:
                self.updated.emit(payload)
                last_payload = payload
            for _ in range(9):
                if self._stop_event.is_set():
                    return
                await asyncio.sleep(0.1)

    async def _process_commands(self, manager) -> None:
        while True:
            try:
                command = self._commands.get_nowait()
            except queue.Empty:
                return
            session = manager.get_current_session()
            if session is None:
                continue
            try:
                if command == "prev":
                    await session.try_skip_previous_async()
                elif command == "next":
                    await session.try_skip_next_async()
                elif command == "toggle":
                    await session.try_toggle_play_pause_async()
            except Exception:
                pass

    async def _read_session(self, manager, status_enum, data_reader):
        session = manager.get_current_session()
        if session is None:
            self._last_key = None
            self._last_cover = None
            self._cover_attempts = 0
            return None

        properties = await session.try_get_media_properties_async()
        if properties is None:
            return None

        title = (properties.title or "").strip()
        artist = (properties.artist or "").strip()
        album = (properties.album_title or "").strip()
        if not title and not artist:
            return None

        try:
            playback = session.get_playback_info()
            is_playing = playback.playback_status == status_enum.PLAYING
        except Exception:
            is_playing = False

        key = f"{title}|{artist}|{album}"
        if key != self._last_key:
            self._last_key = key
            self._last_cover = None
            self._cover_attempts = 0

        if (
            self._last_cover is None
            and self._cover_attempts < 3
            and properties.thumbnail is not None
        ):
            self._cover_attempts += 1
            try:
                self._last_cover = await self._read_thumbnail(
                    properties.thumbnail, data_reader
                )
            except Exception:
                self._last_cover = None

        return {
            "title": title or "Sans titre",
            "artist": artist or "Artiste inconnu",
            "album": album,
            "playing": is_playing,
            "source": friendly_source(session.source_app_user_model_id or ""),
            "cover": self._last_cover,
            "key": key,
        }

    @staticmethod
    async def _read_thumbnail(reference, data_reader_class) -> Optional[bytes]:
        stream = await reference.open_read_async()
        try:
            size = int(stream.size)
            if size <= 0 or size > 10 * 1024 * 1024:
                return None
            reader = data_reader_class(stream)
            await reader.load_async(size)
            buffer = reader.read_buffer(size)
            try:
                return bytes(buffer)
            except Exception:
                return memoryview(buffer).tobytes()
        finally:
            try:
                stream.close()
            except Exception:
                pass


# ---------------------------------------------------------------------------
# Worker : Steam (lecture seule)
# ---------------------------------------------------------------------------

STEAM_KEY = r"Software\Valve\Steam"


def _read_steam_value(name: str):
    if winreg is None:
        return None
    for key_path in (STEAM_KEY, r"Software\WOW6432Node\Valve\Steam"):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_READ) as key:
                value, _ = winreg.QueryValueEx(key, name)
                return value
        except OSError:
            continue
    return None


def _read_running_appid() -> Optional[int]:
    value = _read_steam_value("RunningAppID")
    try:
        appid = int(value)
        return appid if appid > 0 else None
    except (TypeError, ValueError):
        return None


def _steam_root() -> Optional[Path]:
    value = _read_steam_value("SteamPath")
    candidates = []
    if value:
        candidates.append(Path(str(value).replace("/", "\\")))
    program_files = os.environ.get("PROGRAMFILES", r"C:\Program Files")
    program_files_x86 = os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")
    candidates.extend(
        [
            Path(program_files_x86) / "Steam",
            Path(program_files) / "Steam",
            Path("C:/Steam"),
        ]
    )
    for candidate in candidates:
        try:
            if candidate.exists():
                return candidate
        except OSError:
            continue
    return None


def _steam_libraries(root: Path) -> list[Path]:
    libraries = [root]
    vdf = root / "steamapps" / "libraryfolders.vdf"
    if vdf.exists():
        try:
            text = vdf.read_text(encoding="utf-8", errors="ignore")
            for match in re.finditer(r'"path"\s+"([^"]+)"', text, re.IGNORECASE):
                path = Path(match.group(1).replace("\\\\", "\\"))
                if path.exists():
                    libraries.append(path)
        except OSError:
            pass
    unique: list[Path] = []
    seen = set()
    for library in libraries:
        marker = str(library).casefold()
        if marker not in seen:
            seen.add(marker)
            unique.append(library)
    return unique


def _name_from_manifest(appid: int, libraries: list[Path]) -> Optional[str]:
    for library in libraries:
        manifest = library / "steamapps" / f"appmanifest_{appid}.acf"
        if not manifest.exists():
            continue
        try:
            text = manifest.read_text(encoding="utf-8", errors="ignore")
            match = re.search(r'"name"\s+"([^"]+)"', text, re.IGNORECASE)
            if match:
                return match.group(1)
        except OSError:
            continue
    return None


def _name_from_librarycache(root: Path, appid: int) -> Optional[str]:
    cache = root / "appcache" / "librarycache"
    candidates = [cache / f"{appid}.json"]
    try:
        candidates.extend(cache.glob(f"{appid}*.json"))
    except OSError:
        pass
    for candidate in candidates:
        try:
            data = json.loads(candidate.read_text(encoding="utf-8", errors="ignore"))
            if isinstance(data, dict):
                for key in ("name", "app_name", "game_name"):
                    value = data.get(key)
                    if isinstance(value, str) and value.strip():
                        return value.strip()
                app = data.get("app")
                if isinstance(app, dict):
                    value = app.get("name")
                    if isinstance(value, str) and value.strip():
                        return value.strip()
        except (OSError, ValueError):
            continue
    return None


def _local_cover(root: Path, appid: int) -> Optional[bytes]:
    cache = root / "appcache" / "librarycache"
    candidates = [
        cache / f"{appid}_header.jpg",
        cache / f"{appid}_library_600x900.jpg",
        cache / f"{appid}_library_hero.jpg",
        cache / str(appid) / "header.jpg",
        cache / str(appid) / "library_600x900.jpg",
        cache / str(appid) / "library_hero.jpg",
        root / "config" / "grid" / f"{appid}.jpg",
        root / "config" / "grid" / f"{appid}.png",
        root / "config" / "grid" / f"{appid}_hero.jpg",
    ]
    try:
        candidates.extend(sorted(cache.glob(f"{appid}_*.jpg")))
    except OSError:
        pass
    for candidate in candidates:
        try:
            if candidate.exists() and candidate.stat().st_size > 0:
                data = candidate.read_bytes()
                if len(data) <= 10 * 1024 * 1024:
                    return data
        except OSError:
            continue
    return None


def _steam_api(appid: int) -> tuple[Optional[str], Optional[bytes]]:
    """API publique Steam (nom + header). Best-effort, jamais bloquante."""
    try:
        url = (
            f"https://store.steampowered.com/api/appdetails"
            f"?appids={appid}&l=french&cc=fr"
        )
        request = urllib.request.Request(
            url, headers={"User-Agent": f"{APP_NAME}/{APP_VERSION}"}
        )
        with urllib.request.urlopen(request, timeout=5) as response:
            payload = json.loads(response.read().decode("utf-8", "replace"))
        entry = payload.get(str(appid)) or {}
        if not entry.get("success"):
            return None, None
        data = entry.get("data") or {}
        name = data.get("name")
        name = name.strip() if isinstance(name, str) and name.strip() else None
        cover = None
        header = data.get("header_image")
        if isinstance(header, str) and header.startswith("http"):
            request = urllib.request.Request(
                header, headers={"User-Agent": f"{APP_NAME}/{APP_VERSION}"}
            )
            with urllib.request.urlopen(request, timeout=6) as response:
                cover = response.read(10 * 1024 * 1024)
        return name, cover
    except Exception:
        return None, None


def _find_appid_by_installdir(folder: str, libraries: list[Path]) -> Optional[int]:
    target = folder.casefold()
    for library in libraries:
        steamapps = library / "steamapps"
        try:
            manifests = steamapps.glob("appmanifest_*.acf")
        except OSError:
            continue
        for manifest in manifests:
            try:
                text = manifest.read_text(encoding="utf-8", errors="ignore")
                match = re.search(r'"installdir"\s+"([^"]+)"', text, re.IGNORECASE)
                if match and match.group(1).casefold() == target:
                    id_match = re.search(r"appmanifest_(\d+)\.acf", manifest.name)
                    if id_match:
                        return int(id_match.group(1))
            except OSError:
                continue
    return None


def _detect_game_from_processes(
    libraries: list[Path],
) -> tuple[Optional[int], Optional[str]]:
    try:
        for process in psutil.process_iter(["exe"]):
            try:
                exe = process.info.get("exe") or ""
            except (psutil.Error, OSError):
                continue
            lowered = exe.casefold()
            if "steamapps" not in lowered or "common" not in lowered:
                continue
            parts = Path(exe).parts
            for index, part in enumerate(parts):
                if part.casefold() == "common" and index + 1 < len(parts):
                    folder = parts[index + 1]
                    appid = _find_appid_by_installdir(folder, libraries)
                    return appid, folder
    except Exception:
        pass
    return None, None


class SteamWorker(QObject):
    """Surveille RunningAppID / les processus Steam et résout nom + cover."""

    updated = pyqtSignal(object)

    def __init__(self, parent: Optional[QObject] = None):
        super().__init__(parent)
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._cache: dict[int, dict] = {}
        self._process_tick = 0

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run, name="nexus-steam", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=2.0)
            self._thread = None

    def _run(self) -> None:
        last_payload = "__initial__"
        while not self._stop_event.is_set():
            try:
                payload = self._poll()
            except Exception:
                payload = None
            if self._stop_event.is_set():
                return
            if payload != last_payload:
                last_payload = payload
                self.updated.emit(payload)
            for _ in range(20):
                if self._stop_event.is_set():
                    return
                time.sleep(0.1)

    def _poll(self):
        appid = _read_running_appid()
        if appid:
            return self._build_payload(appid)

        # Repli : jeu lancé depuis un dossier steamapps\common.
        self._process_tick += 1
        if self._process_tick % 3 == 0:
            root = _steam_root()
            libraries = _steam_libraries(root) if root else []
            appid, folder = _detect_game_from_processes(libraries)
            if appid:
                return self._build_payload(appid)
            if folder:
                return {"appid": 0, "name": folder, "cover": None}
        return None

    def _build_payload(self, appid: int):
        now = time.time()
        cached = self._cache.get(appid)
        if cached:
            if cached.get("cover") is not None or now - cached.get("ts", 0) < 120:
                return {
                    "appid": appid,
                    "name": cached["name"],
                    "cover": cached.get("cover"),
                }

        root = _steam_root()
        libraries = _steam_libraries(root) if root else []

        name = None
        cover = None
        if root:
            name = _name_from_librarycache(root, appid)
            cover = _local_cover(root, appid)
        if not name:
            name = _name_from_manifest(appid, libraries)
        if not name or not cover:
            api_name, api_cover = _steam_api(appid)
            name = name or api_name
            cover = cover or api_cover

        name = name or f"Application Steam {appid}"
        self._cache[appid] = {"name": name, "cover": cover, "ts": now}
        return {"appid": appid, "name": name, "cover": cover}


# ---------------------------------------------------------------------------
# Architecture modulaire des widgets
# ---------------------------------------------------------------------------

class BaseWidget(QWidget):
    """Classe de base : un widget = une classe + un identifiant + start/stop."""

    id: str = ""
    display_name: str = "Widget"
    bar_label: str = ""
    description: str = ""
    default_enabled: bool = True

    def __init__(self, config: dict, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.config = config
        self.setObjectName("Widget")

    def start(self) -> None:
        """Démarre les workers / timers du widget."""

    def stop(self) -> None:
        """Arrête proprement les workers / timers du widget."""


def register_widget(cls: type) -> type:
    """Décorateur d'enregistrement, dans l'ordre d'affichage."""
    if cls not in WIDGET_CLASSES:
        WIDGET_CLASSES.append(cls)
    return cls


def _caption_row(text: str) -> tuple[QHBoxLayout, QLabel]:
    layout = QHBoxLayout()
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(6)
    caption = QLabel(text)
    caption.setObjectName("Caption")
    layout.addWidget(caption)
    layout.addStretch(1)
    badge = QLabel("—")
    badge.setObjectName("Badge")
    layout.addWidget(badge)
    return layout, badge


@register_widget
class PerformanceWidget(BaseWidget):
    id = "performance"
    display_name = "Performances système"
    bar_label = "Performances"
    description = "CPU, RAM, GPU et température"
    default_enabled = True

    def __init__(self, config: dict, parent: Optional[QWidget] = None):
        super().__init__(config, parent)
        self._worker: Optional[StatsWorker] = None
        self._rows: dict[str, tuple[QLabel, QProgressBar]] = {}
        self._bar_styles: dict[str, str] = {}
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)

        header, badge = _caption_row("PERFORMANCES")
        badge.setText("LIVE")
        badge.setStyleSheet(
            "font-size:8px; font-weight:700; letter-spacing:1px;"
            f" color:{GREEN}; background:rgba(74,222,128,30);"
            " border-radius:4px; padding:1px 5px;"
        )
        badge.setToolTip("Mise à jour chaque seconde")
        layout.addLayout(header)

        self._add_metric(layout, "cpu", "CPU", ACCENT)
        self._add_metric(layout, "ram", "RAM", CYAN)
        self._add_metric(layout, "gpu", "GPU", GREEN)

    def _add_metric(
        self, layout: QVBoxLayout, key: str, label: str, color: str
    ) -> None:
        row = QHBoxLayout()
        row.setContentsMargins(0, 1, 0, 0)
        row.setSpacing(6)

        name = QLabel(label)
        name.setObjectName("MetricName")
        value = QLabel("—")
        value.setObjectName("MetricValue")
        value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        row.addWidget(name)
        row.addStretch(1)
        row.addWidget(value)
        layout.addLayout(row)

        bar = QProgressBar()
        bar.setRange(0, 100)
        bar.setValue(0)
        bar.setTextVisible(False)
        bar.setFixedHeight(5)
        style = (
            "QProgressBar { background-color: rgba(255,255,255,16); border: none;"
            " border-radius: 2px; }"
            f"QProgressBar::chunk {{ background-color: {color}; border-radius: 2px; }}"
        )
        bar.setStyleSheet(style)
        layout.addWidget(bar)
        self._rows[key] = (value, bar)
        self._bar_styles[key] = style

    def _set_metric(self, key: str, percent: float, text: str, muted: bool = False) -> None:
        value, bar = self._rows[key]
        value.setText(text)
        bar.setValue(int(max(0, min(100, round(percent)))))
        if muted:
            bar.setStyleSheet(
                "QProgressBar { background-color: rgba(255,255,255,12); border: none;"
                " border-radius: 2px; }"
                "QProgressBar::chunk { background-color: rgba(255,255,255,45);"
                " border-radius: 2px; }"
            )
            value.setStyleSheet(f"color:{MUTED};")
        else:
            bar.setStyleSheet(self._bar_styles[key])
            value.setStyleSheet("")

    def _on_stats(self, data: dict) -> None:
        cpu = float(data.get("cpu", 0.0))
        self._set_metric("cpu", cpu, f"{cpu:.0f} %")

        ram_percent = float(data.get("ram_percent", 0.0))
        ram_used = float(data.get("ram_used", 0.0))
        ram_total = float(data.get("ram_total", 0.0))
        self._set_metric(
            "ram",
            ram_percent,
            f"{ram_percent:.0f} % · {format_gb(ram_used)} / {format_gb(ram_total)} Go",
        )

        gpu = data.get("gpu") or {}
        if gpu.get("available"):
            load = float(gpu.get("load") or 0.0)
            temp = gpu.get("temp")
            vram = gpu.get("vram")
            text = f"{load:.0f} %"
            if temp is not None:
                text += f" · {float(temp):.0f} °C"
            if vram:
                text += f" · {float(vram):.1f} Go"
            self._set_metric("gpu", load, text)
            value, _bar = self._rows["gpu"]
            value.setToolTip(str(gpu.get("name") or "GPU"))
        else:
            self._set_metric("gpu", 0, "Indisponible", muted=True)
            value, _bar = self._rows["gpu"]
            value.setToolTip(
                "GPU non détecté. Les compteurs Windows « GPU Engine » sont "
                "indisponibles sur cette configuration."
            )

    def start(self) -> None:
        if self._worker is not None:
            return
        self._worker = StatsWorker(self)
        self._worker.stats.connect(self._on_stats)
        self._worker.start()

    def stop(self) -> None:
        if self._worker is not None:
            self._worker.stop()
            self._worker.deleteLater()
            self._worker = None


# ---------------------------------------------------------------------------
# Worker : VLC (détection + commandes)
# ---------------------------------------------------------------------------

def _vlc_process_ids() -> set[int]:
    pids: set[int] = set()
    try:
        for proc in psutil.process_iter(["name"]):
            name = (proc.info.get("name") or "").lower()
            if name in ("vlc.exe", "vlc"):
                pids.add(proc.pid)
    except Exception:
        pass
    return pids


_VLC_TITLE_SUFFIX_RE = re.compile(
    r"\s+-\s+(?:lecteur multimédia\s+vlc|vlc media player|vlc)\s*$",
    re.IGNORECASE,
)
_VLC_EXACT_TITLES = {"vlc", "vlc media player", "lecteur multimédia vlc"}
_WINDOW_SKIP_CLASSES = {
    "ConsoleWindowClass",
    "PseudoConsoleWindow",
    "IME",
    "MSCTFIME UI",
    "QTrayIconMessageWindowClass",
    "tooltips_class32",
    "Progman",
    "Shell_TrayWnd",
    "WorkerW",
}


def _is_vlc_main_title(title: str) -> bool:
    """Vrai pour le titre de la fenêtre principale de VLC, pas un dialogue."""
    text = (title or "").strip()
    if not text:
        return False
    return text.lower() in _VLC_EXACT_TITLES or bool(_VLC_TITLE_SUFFIX_RE.search(text))


def find_vlc_windows(include_hidden: bool = True) -> list[tuple[int, str, bool]]:
    """Fenêtres principales VLC : (hwnd, titre, visible), visibles d'abord.

    On s'appuie sur le titre localisé de VLC (« … - Lecteur multimédia VLC »,
    « … - VLC media player »…) pour ignorer les boîtes de dialogue
    (« Erreurs », « Préférences ») et les fenêtres d'aide.
    """
    pids = _vlc_process_ids()
    if not pids:
        return []
    user32 = ctypes.windll.user32
    user32.GetWindowThreadProcessId.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_uint32),
    ]
    user32.GetWindowTextW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
    user32.GetClassNameW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
    user32.IsWindowVisible.argtypes = [ctypes.c_void_p]
    enum_proc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    user32.EnumWindows.argtypes = [enum_proc, ctypes.c_void_p]
    found: list[tuple[int, str, bool]] = []

    @enum_proc
    def callback(hwnd, _lparam):
        pid = ctypes.c_uint32()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value not in pids:
            return True
        visible = bool(user32.IsWindowVisible(hwnd))
        if not include_hidden and not visible:
            return True
        title = ctypes.create_unicode_buffer(512)
        user32.GetWindowTextW(hwnd, title, 512)
        cls = ctypes.create_unicode_buffer(128)
        user32.GetClassNameW(hwnd, cls, 128)
        if cls.value in _WINDOW_SKIP_CLASSES:
            return True
        if _is_vlc_main_title(title.value):
            found.append((int(hwnd), title.value.strip(), visible))
        return True

    user32.EnumWindows(callback, 0)
    # Visibles d'abord, puis les plus récentes (les dernières créées).
    found.sort(key=lambda item: (not item[2], -item[0]))
    return found


def find_vlc_window(include_hidden: bool = True) -> Optional[int]:
    """Retourne le HWND de la fenêtre principale de VLC, si elle existe."""
    windows = find_vlc_windows(include_hidden=include_hidden)
    return windows[0][0] if windows else None


def find_app_windows(pid: int) -> list[int]:
    """Fenêtres principales visibles d'une application (pour la masquer)."""
    if os.name != "nt" or pid <= 0:
        return []
    user32 = ctypes.windll.user32
    user32.GetWindowThreadProcessId.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_uint32),
    ]
    user32.GetWindowTextW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
    user32.GetClassNameW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
    user32.IsWindowVisible.argtypes = [ctypes.c_void_p]
    get_long = getattr(user32, "GetWindowLongPtrW", user32.GetWindowLongW)
    get_long.restype = ctypes.c_ssize_t
    get_long.argtypes = [ctypes.c_void_p, ctypes.c_int]
    enum_proc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    user32.EnumWindows.argtypes = [enum_proc, ctypes.c_void_p]
    found: list[int] = []

    @enum_proc
    def callback(hwnd, _lparam):
        owner = ctypes.c_uint32()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value != pid:
            return True
        if not user32.IsWindowVisible(hwnd):
            return True
        title = ctypes.create_unicode_buffer(512)
        user32.GetWindowTextW(hwnd, title, 512)
        if not title.value.strip():
            return True
        cls = ctypes.create_unicode_buffer(128)
        user32.GetClassNameW(hwnd, cls, 128)
        if cls.value in _WINDOW_SKIP_CLASSES:
            return True
        if int(get_long(hwnd, -20)) & 0x00000080:  # WS_EX_TOOLWINDOW
            return True
        found.append(int(hwnd))
        return True

    user32.EnumWindows(callback, 0)
    return found


def hide_windows(hwnds: list[int]) -> list[int]:
    """Masque réellement des fenêtres (SW_HIDE), sans les réduire."""
    if os.name != "nt":
        return []
    hidden: list[int] = []
    try:
        user32 = ctypes.windll.user32
        user32.IsWindow.argtypes = [ctypes.c_void_p]
        user32.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
        for hwnd in hwnds:
            if hwnd and user32.IsWindow(ctypes.c_void_p(hwnd)):
                user32.ShowWindow(ctypes.c_void_p(hwnd), 0)  # SW_HIDE
                hidden.append(int(hwnd))
    except Exception:
        pass
    return hidden


def show_windows(hwnds) -> None:
    """Réaffiche des fenêtres masquées, sans les réduire ni voler le focus."""
    if os.name != "nt":
        return
    try:
        user32 = ctypes.windll.user32
        user32.IsWindow.argtypes = [ctypes.c_void_p]
        user32.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
        for hwnd in list(hwnds):
            if hwnd and user32.IsWindow(ctypes.c_void_p(hwnd)):
                user32.ShowWindow(ctypes.c_void_p(hwnd), 4)  # SW_SHOWNOACTIVATE
    except Exception:
        pass


def vlc_window_title(hwnd: int) -> str:
    try:
        buffer = ctypes.create_unicode_buffer(512)
        ctypes.windll.user32.GetWindowTextW(ctypes.c_void_p(hwnd), buffer, 512)
        return buffer.value.strip()
    except Exception:
        return ""


def _vlc_http_settings() -> tuple[int, str]:
    """Port et mot de passe de l'interface web VLC (vlcrc), sinon 8080/vide."""
    port, password = 8080, ""
    try:
        vlcrc = Path(os.environ.get("APPDATA", "")) / "vlc" / "vlcrc"
        if vlcrc.exists():
            text = vlcrc.read_text(encoding="utf-8", errors="ignore")
            for line in text.splitlines():
                stripped = line.strip()
                if not stripped or stripped.startswith("#") or "=" not in stripped:
                    continue
                key, value = stripped.split("=", 1)
                key = key.strip().lower()
                value = value.strip()
                if key == "http-port":
                    try:
                        parsed = int(value)
                        if 1 <= parsed <= 65535:
                            port = parsed
                    except ValueError:
                        pass
                elif key == "http-password" and value:
                    password = value
    except Exception:
        pass
    return port, password


class VLCWorker(QObject):
    """Détecte VLC via son interface web locale ou le titre de sa fenêtre."""

    updated = pyqtSignal(object)
    playing_changed = pyqtSignal(bool)

    _PAUSE_MARK_RE = re.compile(
        r"\s*[\(\[]\s*(?:paused|en pause)\s*[\)\]]", re.IGNORECASE
    )
    _MEDIA_EXT_RE = re.compile(
        r"\.(?:mp3|flac|wav|m4a|aac|ogg|oga|opus|wma|mp4|mkv|avi|mov|webm"
        r"|m3u|m3u8|xspf|pls)$",
        re.IGNORECASE,
    )

    def __init__(self, parent: Optional[QObject] = None):
        super().__init__(parent)
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._commands: queue.Queue[str] = queue.Queue()
        self._last_key = None
        self._last_playing = False
        self._http_ok = False
        self._next_http_probe = 0.0
        self._title_playing_override: Optional[bool] = None
        self._http_port, self._http_password = _vlc_http_settings()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run, name="nexus-vlc", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=2.0)
            self._thread = None

    def send(self, command: str) -> None:
        self._commands.put(command)

    def _run(self) -> None:
        while not self._stop_event.is_set():
            try:
                self._process_commands()
                payload = self._read()
            except Exception:
                payload = None
            playing = bool(payload.get("playing")) if payload else False
            key = payload.get("key") if payload else None
            if key != self._last_key or playing != self._last_playing:
                self._last_key = key
                self._last_playing = playing
                self.updated.emit(payload)
                self.playing_changed.emit(playing)
            for _ in range(10):
                if self._stop_event.is_set():
                    return
                time.sleep(0.1)

    def _read(self):
        now = time.monotonic()
        if self._http_ok or now >= self._next_http_probe:
            payload = self._read_http()
            self._next_http_probe = now + (1.0 if self._http_ok else 4.0)
            if self._http_ok:
                # Interface web disponible : elle seule fait foi (un état
                # « stopped » ne doit pas retomber sur un titre de fenêtre).
                return payload
        windows = find_vlc_windows(include_hidden=True)
        if not windows:
            self._title_playing_override = None
            return None
        payload = self._parse_title(windows[0][1])
        if payload is None:
            self._title_playing_override = None
            return None
        if payload.get("key") != self._last_key:
            # Nouvelle piste : on repart de l'état lu dans le titre.
            self._title_playing_override = None
        if self._title_playing_override is not None:
            payload = dict(payload, playing=bool(self._title_playing_override))
        return payload

    def _auth_header(self) -> str:
        raw = f":{self._http_password}".encode("utf-8")
        return "Basic " + base64.b64encode(raw).decode("ascii")

    def _read_http(self):
        try:
            request = urllib.request.Request(
                f"http://127.0.0.1:{self._http_port}/requests/status.json"
            )
            request.add_header("Authorization", self._auth_header())
            with urllib.request.urlopen(request, timeout=0.3) as response:
                data = json.loads(response.read().decode("utf-8", "replace"))
        except Exception:
            self._http_ok = False
            return None
        self._http_ok = True
        state = str(data.get("state") or "").lower()
        if state not in ("playing", "paused"):
            return None
        information = data.get("information") or {}
        meta: dict = {}
        for category in (information.get("category") or {}).values():
            if isinstance(category, dict) and isinstance(category.get("meta"), dict):
                meta.update(category["meta"])
        title = str(
            meta.get("title")
            or meta.get("filename")
            or information.get("title")
            or ""
        ).strip()
        if not title:
            return None
        title = self._clean_filename(title)
        artist = str(meta.get("artist") or "").strip()
        album = str(meta.get("album") or "").strip()
        return {
            "title": title,
            "artist": artist or "Artiste inconnu",
            "album": album,
            "playing": state == "playing",
            "source": "VLC",
            "cover": None,
            "key": f"vlc|{title}|{artist}|{album}",
        }

    @classmethod
    def _clean_filename(cls, text: str) -> str:
        """Chemin ou nom de fichier lisible (sans dossier ni extension)."""
        base = re.split(r"[\\/]", text)[-1].strip()
        if cls._MEDIA_EXT_RE.search(base):
            base = cls._MEDIA_EXT_RE.sub("", base).strip()
        return base

    def _parse_title(self, title: str):
        text = (title or "").strip()
        text = _VLC_TITLE_SUFFIX_RE.sub("", text).strip()
        if not text or text.lower() in _VLC_EXACT_TITLES:
            return None
        paused = False
        if self._PAUSE_MARK_RE.search(text):
            paused = True
            text = self._PAUSE_MARK_RE.sub("", text).strip()
        # VLC affiche souvent le chemin complet du fichier dans son titre.
        if re.match(r"^[a-zA-Z]:[\\/]", text) or text.startswith("\\\\"):
            text = self._clean_filename(text)
        elif self._MEDIA_EXT_RE.search(text):
            text = self._MEDIA_EXT_RE.sub("", text).strip()
        if not text:
            return None
        if " - " in text:
            artist, name = text.split(" - ", 1)
            artist = artist.strip()
            name = name.strip()
        else:
            artist, name = "", text.strip()
        if not name:
            return None
        return {
            "title": name,
            "artist": artist or "Artiste inconnu",
            "album": "",
            "playing": not paused,
            "source": "VLC",
            "cover": None,
            "key": f"vlc|{name}|{artist}",
        }

    def _process_commands(self) -> None:
        while True:
            try:
                command = self._commands.get_nowait()
            except queue.Empty:
                return
            if self._http_ok and self._http_command(command):
                continue
            self._window_command(command)

    def _http_command(self, command: str) -> bool:
        mapping = {"prev": "pl_previous", "next": "pl_next", "toggle": "pl_pause"}
        name = mapping.get(command)
        if not name:
            return False
        try:
            request = urllib.request.Request(
                f"http://127.0.0.1:{self._http_port}/requests/status.json?command={name}"
            )
            request.add_header("Authorization", self._auth_header())
            urllib.request.urlopen(request, timeout=0.4).read()
            return True
        except Exception:
            self._http_ok = False
            self._next_http_probe = time.monotonic() + 4.0
            return False

    def _window_command(self, command: str) -> bool:
        """Repli sans interface web : raccourcis clavier VLC (P, N, Espace).

        VLC traite ces messages même fenêtre masquée, contrairement aux
        touches multimédia globales qui exigent qu'il ait le focus.
        """
        vk = {"prev": 0x50, "next": 0x4E, "toggle": 0x20}.get(command)
        if vk is None:
            return False
        windows = find_vlc_windows(include_hidden=True)
        if not windows:
            self._media_key(command)
            return False
        hwnd = windows[0][0]
        try:
            user32 = ctypes.windll.user32
            user32.PostMessageW.argtypes = [
                ctypes.c_void_p,
                ctypes.c_uint,
                ctypes.c_size_t,
                ctypes.c_ssize_t,
            ]
            user32.PostMessageW.restype = ctypes.c_bool
            scan = int(user32.MapVirtualKeyW(vk, 0))
            down = 1 | (scan << 16)
            up = down | (1 << 30) | (1 << 31)
            ok_down = user32.PostMessageW(ctypes.c_void_p(hwnd), 0x0100, vk, down)
            ok_up = user32.PostMessageW(ctypes.c_void_p(hwnd), 0x0101, vk, up)
            if not (ok_down or ok_up):
                raise OSError("PostMessage a échoué")
            if command == "toggle":
                # Le titre de VLC ne change pas à la pause : on garde l'état
                # demandé jusqu'au prochain changement de piste.
                self._title_playing_override = not bool(self._last_playing)
            return True
        except Exception:
            self._media_key(command)
            return False

    @staticmethod
    def _media_key(command: str) -> None:
        key = {"prev": 0xB1, "next": 0xB0, "toggle": 0xB3}.get(command)
        if key is None:
            return
        try:
            user32 = ctypes.windll.user32
            user32.keybd_event(key, 0, 0, 0)
            user32.keybd_event(key, 0, 2, 0)  # KEYEVENTF_KEYUP
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Worker : volume des sessions audio Windows (une entrée par application)
# ---------------------------------------------------------------------------

MUSIC_APP_HINTS = (
    "vlc",
    "spotify",
    "music",
    "groove",
    "tidal",
    "deezer",
    "foobar",
    "aimp",
    "wmplayer",
    "applemusic",
    "itunes",
    "potplayer",
    "mpc-hc",
    "mediamonkey",
    "musicbee",
)

_AUDIO_SKIP = {
    "textinputhost",
    "shellexperiencehost",
    "searchhost",
    "startmenuexperiencehost",
    "audiodg",
}

_AUDIO_NAME_MAP = {
    "vlc": "VLC",
    "spotify": "Spotify",
    "music.ui": "Groove",
    "zunemusic": "Groove",
    "wmplayer": "Lecteur Windows",
    "foobar2000": "foobar2000",
    "tidal": "TIDAL",
    "deezer": "Deezer",
    "applemusic": "Apple Music",
    "aimp": "AIMP",
    "potplayer": "PotPlayer",
    "chrome": "Chrome",
    "msedge": "Edge",
    "firefox": "Firefox",
    "opera": "Opera",
    "brave": "Brave",
    "discord": "Discord",
}


def _pretty_process_name(name: str) -> str:
    stem = re.sub(r"\.exe$", "", (name or "").strip(), flags=re.IGNORECASE)
    if not stem:
        return "Application"
    mapped = _AUDIO_NAME_MAP.get(stem.lower())
    if mapped:
        return mapped
    return stem[:1].upper() + stem[1:]


class AudioSessionWorker(QObject):
    """Énumère et pilote le volume de chaque application qui utilise le son."""

    updated = pyqtSignal(object)

    def __init__(self, parent: Optional[QObject] = None):
        super().__init__(parent)
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._commands: queue.Queue[tuple[str, str, object]] = queue.Queue()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run, name="nexus-audio", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=2.0)
            self._thread = None

    def set_volume(self, session_id: str, percent: int) -> None:
        self._commands.put(("volume", session_id, int(percent)))

    def set_mute(self, session_id: str, muted: bool) -> None:
        self._commands.put(("mute", session_id, bool(muted)))

    def _run(self) -> None:
        comtypes_module = None
        try:
            import comtypes
            from pycaw.pycaw import AudioUtilities

            comtypes_module = comtypes
            comtypes.CoInitialize()
        except Exception as exc:
            self.updated.emit(
                {"available": False, "error": str(exc), "sessions": []}
            )
            return

        try:
            while not self._stop_event.is_set():
                sessions = self._collect(AudioUtilities)
                if self._apply_commands(sessions):
                    sessions = self._collect(AudioUtilities)
                if self._stop_event.is_set():
                    break
                self.updated.emit(
                    {
                        "available": True,
                        "error": None,
                        "sessions": [
                            {key: value for key, value in item.items() if key != "_session"}
                            for item in sessions
                        ],
                    }
                )
                for _ in range(7):
                    if self._stop_event.is_set():
                        return
                    time.sleep(0.1)
        finally:
            try:
                if comtypes_module is not None:
                    comtypes_module.CoUninitialize()
            except Exception:
                pass

    @staticmethod
    def _collect(AudioUtilities) -> list[dict]:
        sessions: list[dict] = []
        seen: set[str] = set()
        try:
            raw_sessions = AudioUtilities.GetAllSessions()
        except Exception:
            return sessions

        for session in raw_sessions:
            try:
                process = session.Process
                pid = int(session.ProcessId or 0)
                if process is None or pid <= 0:
                    continue
                name = process.name() or ""
                if re.sub(r"\.exe$", "", name.strip(), flags=re.IGNORECASE).lower() in _AUDIO_SKIP:
                    continue
                identifier = str(getattr(session, "Identifier", "") or "")
                key = identifier or f"{pid}|{name}"
                if key in seen:
                    continue
                volume = session.SimpleAudioVolume
                level = int(round(float(volume.GetMasterVolume()) * 100.0))
                muted = bool(volume.GetMute())
                state = int(getattr(session, "State", 0) or 0)
            except Exception:
                continue
            seen.add(key)
            sessions.append(
                {
                    "id": key,
                    "name": _pretty_process_name(name),
                    "pid": pid,
                    "volume": max(0, min(100, level)),
                    "muted": muted,
                    "active": state == 1,
                    "_session": session,
                }
            )

        sessions.sort(key=lambda item: (item["name"].lower(), item["pid"]))
        return sessions

    def _apply_commands(self, sessions: list[dict]) -> bool:
        by_id = {item["id"]: item for item in sessions}
        applied = False
        while True:
            try:
                command, session_id, value = self._commands.get_nowait()
            except queue.Empty:
                break
            item = by_id.get(session_id)
            if item is None:
                continue
            try:
                volume = item["_session"].SimpleAudioVolume
                if command == "volume":
                    level = max(0.0, min(1.0, float(value) / 100.0))
                    volume.SetMasterVolume(level, None)
                    if level > 0 and item.get("muted"):
                        volume.SetMute(False, None)
                elif command == "mute":
                    volume.SetMute(bool(value), None)
                applied = True
            except Exception:
                continue
        return applied


@register_widget
class MediaWidget(BaseWidget):
    id = "media"
    display_name = "Multimédia & Steam"
    bar_label = "Média"
    description = "SMTC, VLC et jeux Steam"
    default_enabled = True
    vlc_playing_changed = pyqtSignal(bool)
    vlc_visibility_toggled = pyqtSignal()

    def __init__(self, config: dict, parent: Optional[QWidget] = None):
        super().__init__(config, parent)
        self._smtc: Optional[SMTCWorker] = None
        self._steam: Optional[SteamWorker] = None
        self._vlc: Optional[VLCWorker] = None
        self._audio: Optional[AudioSessionWorker] = None
        self._media_payload = None
        self._steam_payload = None
        self._vlc_payload = None
        self._media_cover_key = None
        self._media_cover_data = None
        self._steam_cover_key = None
        self._steam_cover_data = None
        self._audio_sessions: list[dict] = []
        self._volume_target: Optional[str] = None
        self._volume_rows: dict[str, tuple[QSlider, QLabel]] = {}
        self._volume_signature = None
        self._hidden_app: Optional[dict] = None
        self._vlc_hidden = False
        self._icons = {
            "play": make_transport_icon("play"),
            "pause": make_transport_icon("pause"),
            "prev": make_transport_icon("prev"),
            "next": make_transport_icon("next"),
            "eye": make_eye_icon(False),
            "eye_hidden": make_eye_icon(True),
        }
        self._build_ui()

    # -- construction ------------------------------------------------------

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)

        header, self.mode_badge = _caption_row("MÉDIA & STEAM")
        layout.addLayout(header)

        self.pages = QStackedWidget()
        self.pages.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.pages.addWidget(self._build_idle_page())
        self.pages.addWidget(self._build_media_page())
        self.pages.addWidget(self._build_steam_page())
        layout.addWidget(self.pages)

        self.volume_bar = self._build_volume_bar()
        self.volume_bar.hide()
        layout.addWidget(self.volume_bar)

        self.volume_panel = self._build_volume_panel()
        self.volume_panel.hide()
        layout.addWidget(self.volume_panel)

        self._show_idle("Aucun média détecté", "VLC, Spotify, navigateur ou jeu Steam")

    def _build_idle_page(self) -> QWidget:
        page = QWidget()
        row = QHBoxLayout(page)
        row.setContentsMargins(0, 2, 0, 0)
        row.setSpacing(10)

        self.idle_icon = QLabel("♪")
        self.idle_icon.setObjectName("IdleIcon")
        self.idle_icon.setFixedSize(56, 56)
        self.idle_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(self.idle_icon)

        text = QVBoxLayout()
        text.setSpacing(2)
        self.idle_title = ElidedLabel("Aucun média détecté")
        self.idle_title.setObjectName("MediaTitle")
        self.idle_subtitle = ElidedLabel("VLC, Spotify, navigateur ou jeu Steam")
        self.idle_subtitle.setObjectName("Muted")
        text.addWidget(self.idle_title)
        text.addWidget(self.idle_subtitle)
        text.addStretch(1)
        row.addLayout(text, 1)
        return page

    def _build_media_page(self) -> QWidget:
        page = QWidget()
        row = QHBoxLayout(page)
        row.setContentsMargins(0, 2, 0, 0)
        row.setSpacing(10)

        self.media_cover = QLabel()
        self.media_cover.setFixedSize(56, 56)
        self.media_cover.setPixmap(rounded_cover(None, 56, "♪"))
        row.addWidget(self.media_cover)

        text = QVBoxLayout()
        text.setSpacing(1)
        self.media_title = ElidedLabel("Titre")
        self.media_title.setObjectName("MediaTitle")
        self.media_meta = ElidedLabel("Artiste · Source")
        self.media_meta.setObjectName("Muted")
        text.addWidget(self.media_title)
        text.addWidget(self.media_meta)

        controls = QHBoxLayout()
        controls.setSpacing(3)
        self.btn_prev = make_icon_button("", "Piste précédente", 26)
        self.btn_prev.setObjectName("Transport")
        self.btn_prev.setIcon(self._icons["prev"])
        self.btn_prev.setIconSize(QSize(15, 15))
        self.btn_play = make_icon_button("", "Lecture / pause", 26)
        self.btn_play.setObjectName("Transport")
        self.btn_play.setProperty("play", True)
        self.btn_play.setIcon(self._icons["play"])
        self.btn_play.setIconSize(QSize(15, 15))
        self.btn_next = make_icon_button("", "Piste suivante", 26)
        self.btn_next.setObjectName("Transport")
        self.btn_next.setIcon(self._icons["next"])
        self.btn_next.setIconSize(QSize(15, 15))

        self.btn_prev.clicked.connect(lambda: self._send_command("prev"))
        self.btn_play.clicked.connect(lambda: self._send_command("toggle"))
        self.btn_next.clicked.connect(lambda: self._send_command("next"))

        controls.addWidget(self.btn_prev)
        controls.addWidget(self.btn_play)
        controls.addWidget(self.btn_next)
        controls.addStretch(1)
        text.addLayout(controls)
        row.addLayout(text, 1)
        return page

    def _build_steam_page(self) -> QWidget:
        page = QWidget()
        row = QHBoxLayout(page)
        row.setContentsMargins(0, 2, 0, 0)
        row.setSpacing(10)

        self.steam_cover = QLabel()
        self.steam_cover.setFixedSize(56, 56)
        self.steam_cover.setPixmap(
            rounded_cover(None, 56, "S", "#173042", "#0f2027")
        )
        row.addWidget(self.steam_cover)

        text = QVBoxLayout()
        text.setSpacing(2)
        badge = QLabel("●  EN JEU")
        badge.setStyleSheet(
            f"color:{GREEN}; font-size:8px; font-weight:700; letter-spacing:1px;"
        )
        self.steam_name = ElidedLabel("Jeu Steam")
        self.steam_name.setObjectName("MediaTitle")
        self.steam_source = ElidedLabel("Steam · jeu en cours")
        self.steam_source.setObjectName("Muted")
        text.addWidget(badge)
        text.addWidget(self.steam_name)
        text.addWidget(self.steam_source)
        text.addStretch(1)
        row.addLayout(text, 1)
        return page

    def _build_volume_bar(self) -> QWidget:
        bar = QWidget()
        row = QHBoxLayout(bar)
        row.setContentsMargins(0, 5, 0, 0)
        row.setSpacing(6)

        self.volume_mute = make_icon_button("", "Couper le son", 24)
        self.volume_mute.setObjectName("Transport")
        self.volume_mute.setIcon(make_speaker_icon("#d8d8e8"))
        self.volume_mute.setIconSize(QSize(15, 15))
        self.volume_mute.clicked.connect(self._toggle_mute)
        row.addWidget(self.volume_mute)

        self.volume_slider = QSlider(Qt.Orientation.Horizontal)
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setValue(100)
        self.volume_slider.setFixedHeight(18)
        self.volume_slider.setCursor(Qt.CursorShape.PointingHandCursor)
        self.volume_slider.setToolTip("Volume de l'application active")
        self.volume_slider.valueChanged.connect(self._on_volume_slider)
        row.addWidget(self.volume_slider, 1)

        self.volume_value = QLabel("—")
        self.volume_value.setObjectName("Tiny")
        self.volume_value.setFixedWidth(36)
        self.volume_value.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        row.addWidget(self.volume_value)

        self.hide_app_button = make_icon_button(
            "", "Masquer la fenêtre de l'application qui émet du son", 24
        )
        self.hide_app_button.setObjectName("Transport")
        self.hide_app_button.setIcon(self._icons["eye"])
        self.hide_app_button.setIconSize(QSize(15, 15))
        self.hide_app_button.clicked.connect(self._toggle_hide_app)
        row.addWidget(self.hide_app_button)

        self.volume_expand = make_icon_button("", "Toutes les applications audio", 22)
        self.volume_expand.setObjectName("Transport")
        self.volume_expand.setCheckable(True)
        self.volume_expand.setIcon(make_chevron_icon(False))
        self.volume_expand.setIconSize(QSize(12, 12))
        self.volume_expand.toggled.connect(self._toggle_volume_panel)
        self.volume_expand.hide()
        row.addWidget(self.volume_expand)
        return bar

    def _build_volume_panel(self) -> QWidget:
        panel = QFrame()
        panel.setObjectName("VolumePanel")
        outer = QVBoxLayout(panel)
        outer.setContentsMargins(8, 7, 8, 7)
        outer.setSpacing(4)

        caption = QLabel("VOLUME PAR APPLICATION")
        caption.setObjectName("Caption")
        outer.addWidget(caption)

        self.volume_rows_host = QWidget()
        self.volume_rows_layout = QVBoxLayout(self.volume_rows_host)
        self.volume_rows_layout.setContentsMargins(0, 0, 0, 0)
        self.volume_rows_layout.setSpacing(3)
        outer.addWidget(self.volume_rows_host)
        return panel

    # -- volume ------------------------------------------------------------

    def _on_audio(self, payload) -> None:
        available = bool(payload.get("available"))
        sessions = payload.get("sessions") or []
        self._audio_sessions = sessions

        was_visible = self.volume_bar.isVisible()
        self.volume_bar.setVisible(available and bool(sessions))
        if not available or not sessions:
            self._restore_hidden_app()
            self.volume_expand.hide()
            self.volume_panel.hide()
            self._refresh_hide_button()
            if was_visible:
                self._sync_window_size()
            return

        self.volume_expand.setVisible(len(sessions) > 1)
        if len(sessions) <= 1 and self.volume_expand.isChecked():
            self.volume_expand.setChecked(False)

        target = self._pick_volume_target(sessions)
        self._volume_target = target["id"] if target else None
        self._refresh_volume_rows(sessions)
        self._apply_target_volume(target)
        if self._hidden_app is not None:
            hidden_pid = self._hidden_app.get("pid")
            if not any(int(item.get("pid") or 0) == hidden_pid for item in sessions):
                # L'application masquée n'émet plus / a été fermée : on rend
                # sa fenêtre pour ne pas la laisser introuvable.
                self._restore_hidden_app()
        self._refresh_hide_button()
        if not was_visible:
            self._sync_window_size()

    @staticmethod
    def _session_score(session: dict) -> tuple[int, int, str]:
        name = str(session.get("name") or "").lower()
        if "vlc" in name:
            score = 0
        elif any(hint in name for hint in MUSIC_APP_HINTS):
            score = 1
        else:
            score = 2
        return (score, 0 if session.get("active") else 1, name)

    def _pick_volume_target(self, sessions: list[dict]) -> Optional[dict]:
        for session in sessions:
            if session["id"] == self._volume_target:
                return session
        if not sessions:
            return None
        return min(sessions, key=self._session_score)

    def _apply_target_volume(self, target: Optional[dict]) -> None:
        if target is None:
            self.volume_slider.setEnabled(False)
            self.volume_value.setText("—")
            return
        self.volume_slider.setEnabled(True)
        if not self.volume_slider.isSliderDown():
            self.volume_slider.blockSignals(True)
            self.volume_slider.setValue(int(target.get("volume", 0)))
            self.volume_slider.blockSignals(False)
        self.volume_value.setText(f"{int(target.get('volume', 0))} %")
        self.volume_mute.setIcon(
            make_speaker_icon("#d8d8e8", muted=bool(target.get("muted")))
        )
        self.volume_mute.setToolTip(
            "Rétablir le son" if target.get("muted") else "Couper le son"
        )
        self.volume_slider.setToolTip(f"Volume — {target.get('name', 'Application')}")

    def _refresh_volume_rows(self, sessions: list[dict]) -> None:
        signature = tuple(
            (session["id"], session["name"], bool(session.get("active")))
            for session in sessions
        )
        if signature != self._volume_signature:
            self._volume_signature = signature
            self._clear_volume_rows()
            for session in sessions:
                self.volume_rows_layout.addWidget(self._make_volume_row(session))
            if self.volume_panel.isVisible():
                self._sync_window_size()
        else:
            for session in sessions:
                entry = self._volume_rows.get(session["id"])
                if entry is None:
                    continue
                slider, label = entry
                if not slider.isSliderDown():
                    slider.blockSignals(True)
                    slider.setValue(int(session.get("volume", 0)))
                    slider.blockSignals(False)
                label.setText(f"{int(session.get('volume', 0))} %")

    def _clear_volume_rows(self) -> None:
        while self.volume_rows_layout.count():
            item = self.volume_rows_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._volume_rows = {}

    def _make_volume_row(self, session: dict) -> QWidget:
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        name = ElidedLabel(str(session.get("name") or "Application"))
        name.setObjectName("Tiny")
        name.setFixedWidth(88)
        name.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
        name.setToolTip(f"PID {session.get('pid')}")
        layout.addWidget(name)

        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(0, 100)
        slider.setValue(int(session.get("volume", 0)))
        slider.setFixedHeight(16)
        slider.setCursor(Qt.CursorShape.PointingHandCursor)
        slider.valueChanged.connect(
            lambda value, session_id=session["id"]: self._on_row_volume(
                session_id, value
            )
        )
        layout.addWidget(slider, 1)

        value = QLabel(f"{int(session.get('volume', 0))} %")
        value.setObjectName("Tiny")
        value.setFixedWidth(36)
        value.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        layout.addWidget(value)

        self._volume_rows[session["id"]] = (slider, value)
        return row

    def _on_volume_slider(self, value: int) -> None:
        self.volume_value.setText(f"{value} %")
        if self._audio is not None and self._volume_target:
            self._audio.set_volume(self._volume_target, value)
        entry = self._volume_rows.get(self._volume_target or "")
        if entry is not None:
            slider, label = entry
            slider.blockSignals(True)
            slider.setValue(value)
            slider.blockSignals(False)
            label.setText(f"{value} %")

    def _on_row_volume(self, session_id: str, value: int) -> None:
        entry = self._volume_rows.get(session_id)
        if entry is not None:
            entry[1].setText(f"{value} %")
        if self._audio is not None:
            self._audio.set_volume(session_id, value)
        if session_id == self._volume_target:
            self.volume_slider.blockSignals(True)
            self.volume_slider.setValue(value)
            self.volume_slider.blockSignals(False)
            self.volume_value.setText(f"{value} %")

    def _toggle_mute(self) -> None:
        if self._audio is None or not self._volume_target:
            return
        session = next(
            (
                item
                for item in self._audio_sessions
                if item["id"] == self._volume_target
            ),
            None,
        )
        if session is None:
            return
        self._audio.set_mute(self._volume_target, not bool(session.get("muted")))

    def _toggle_volume_panel(self, expanded: bool) -> None:
        self.volume_panel.setVisible(bool(expanded))
        self.volume_expand.setIcon(make_chevron_icon(bool(expanded)))
        self._sync_window_size()

    def _sync_window_size(self) -> None:
        window = self.window()
        prepare = getattr(window, "prepare_size", None)
        if callable(prepare):
            prepare()
            # Le layout n'a pas encore recalculé son sizeHint à cet instant :
            # un second passage, après l'événement de layout, fait rétrécir la
            # fenêtre quand la liste se referme.
            QTimer.singleShot(60, prepare)

    # -- masquer la fenêtre de l'application qui émet du son ----------------

    @staticmethod
    def _is_vlc_target(target: Optional[dict]) -> bool:
        return bool(target) and "vlc" in str(target.get("name") or "").lower()

    def _sound_target(self) -> Optional[dict]:
        """Application qui émet réellement du son (sinon la cible prioritaire)."""
        if not self._audio_sessions:
            return None
        active = [item for item in self._audio_sessions if item.get("active")]
        pool = active or self._audio_sessions
        return min(pool, key=self._session_score)

    def set_vlc_hidden(self, hidden: bool) -> None:
        """Appelé par NexusApp quand VLC est masqué / réaffiché par l'auto-masquage."""
        hidden = bool(hidden)
        if hidden == self._vlc_hidden:
            return
        self._vlc_hidden = hidden
        self._refresh_hide_button()

    def _refresh_hide_button(self) -> None:
        if not hasattr(self, "hide_app_button"):
            return
        target = self._sound_target()
        name = (
            str(target.get("name") or "Application")
            if target is not None
            else "l'application audio"
        )
        hidden = bool(self._hidden_app) or (
            self._is_vlc_target(target) and self._vlc_hidden
        )
        self.hide_app_button.setIcon(self._icons["eye_hidden" if hidden else "eye"])
        if target is None:
            tip = "Masquer la fenêtre de l'application qui émet du son"
        elif hidden:
            tip = f"Afficher la fenêtre — {name}"
        else:
            tip = f"Masquer la fenêtre — {name}"
        self.hide_app_button.setToolTip(tip)

    def _toggle_hide_app(self) -> None:
        if self._hidden_app is not None:
            self._restore_hidden_app()
            return
        target = self._sound_target()
        if target is None:
            return
        is_vlc = self._is_vlc_target(target)
        if is_vlc and bool(self.config.get("vlc", {}).get("hide_window", True)):
            # L'auto-masquage de VLC est actif : on délègue à NexusApp pour
            # restaurer / masquer sans que le garde-fou ne re-masque aussitôt.
            self.vlc_visibility_toggled.emit()
            return
        if is_vlc:
            hwnds = [
                hwnd for hwnd, _title, _visible in find_vlc_windows(include_hidden=False)
            ]
        else:
            hwnds = find_app_windows(int(target.get("pid") or 0))
        hidden = hide_windows(hwnds)
        if not hidden:
            self.hide_app_button.setToolTip(
                f"Aucune fenêtre visible à masquer — {target.get('name', 'Application')}"
            )
            return
        self._hidden_app = {
            "pid": int(target.get("pid") or 0),
            "name": str(target.get("name") or "Application"),
            "hwnds": hidden,
        }
        self._refresh_hide_button()

    def _restore_hidden_app(self) -> None:
        app = self._hidden_app
        self._hidden_app = None
        if app:
            show_windows(app.get("hwnds") or [])
        if hasattr(self, "hide_app_button"):
            self._refresh_hide_button()

    # -- cycle de vie ------------------------------------------------------

    def start(self) -> None:
        self._media_cover_key = None
        self._media_cover_data = None
        self._steam_cover_key = None
        self._steam_cover_data = None
        self._show_idle("Aucun média détecté", "VLC, Spotify, navigateur ou jeu Steam")
        if self._steam is None:
            self._steam = SteamWorker(self)
            self._steam.updated.connect(self._on_steam)
            self._steam.start()
        if self._smtc is None:
            self._smtc = SMTCWorker(self)
            self._smtc.updated.connect(self._on_media)
            self._smtc.start()
        if self._vlc is None:
            self._vlc = VLCWorker(self)
            self._vlc.updated.connect(self._on_vlc)
            self._vlc.playing_changed.connect(self._on_vlc_playing)
            self._vlc.start()
        if self._audio is None:
            self._audio = AudioSessionWorker(self)
            self._audio.updated.connect(self._on_audio)
            self._audio.start()

    def stop(self) -> None:
        if self._smtc is not None:
            self._smtc.stop()
            self._smtc = None
        if self._steam is not None:
            self._steam.stop()
            self._steam = None
        if self._vlc is not None:
            self._vlc.stop()
            self._vlc = None
        if self._audio is not None:
            self._audio.stop()
            self._audio = None
        self._media_payload = None
        self._steam_payload = None
        self._vlc_payload = None
        self._audio_sessions = []
        self._volume_target = None
        self._volume_signature = None
        self._restore_hidden_app()
        self._clear_volume_rows()
        self.volume_panel.hide()
        self.volume_bar.hide()
        self._refresh_hide_button()
        self.vlc_playing_changed.emit(False)

    # -- données -----------------------------------------------------------

    def _on_media(self, payload) -> None:
        self._media_payload = payload
        self._update_view()

    def _on_steam(self, payload) -> None:
        self._steam_payload = payload
        self._update_view()

    def _on_vlc(self, payload) -> None:
        self._vlc_payload = payload
        self._update_view()

    def _on_vlc_playing(self, playing: bool) -> None:
        self.vlc_playing_changed.emit(bool(playing))

    def _send_command(self, command: str) -> None:
        # VLC est prioritaire : ses commandes passent par son interface web,
        # avec repli sur les touches multimédia Windows.
        if self._vlc_payload and self._vlc is not None:
            self._vlc.send(command)
            return
        if self._smtc is not None:
            self._smtc.send(command)

    def _update_view(self) -> None:
        if self._vlc_payload:
            self._show_media(self._vlc_payload)
            return
        if self._steam_payload:
            self._show_steam(self._steam_payload)
            return
        if self._media_payload:
            if isinstance(self._media_payload, dict) and self._media_payload.get("error"):
                error = self._media_payload
                if error.get("error") == "missing":
                    self._show_idle(
                        "SMTC indisponible",
                        "Installez winsdk : pip install winsdk",
                    )
                else:
                    self._show_idle("SMTC indisponible", "Erreur de communication Windows")
                return
            self._show_media(self._media_payload)
            return
        self._show_idle("Aucun média détecté", "VLC, Spotify, navigateur ou jeu Steam")

    # -- affichage ---------------------------------------------------------

    def _show_idle(self, title: str, subtitle: str) -> None:
        self.pages.setCurrentIndex(0)
        self.idle_title.setText(title)
        self.idle_subtitle.setText(subtitle)
        self.idle_icon.setText("♪")
        self._set_badge("—", "#8d8da8", "rgba(255,255,255,18)")

    def _show_media(self, payload: dict) -> None:
        self.pages.setCurrentIndex(1)
        self.media_title.setText(str(payload.get("title") or "Sans titre"))
        meta = str(payload.get("artist") or "Artiste inconnu")
        source = str(payload.get("source") or "Média")
        self.media_meta.setText(f"{meta} · {source}")
        playing = bool(payload.get("playing"))
        self.btn_play.setIcon(self._icons["pause" if playing else "play"])
        self.btn_play.setToolTip("Pause" if playing else "Lecture")

        key = payload.get("key")
        cover = payload.get("cover")
        if key != self._media_cover_key or cover is not self._media_cover_data:
            self._media_cover_key = key
            self._media_cover_data = cover
            self.media_cover.setPixmap(rounded_cover(cover, 56, "♪"))
        if source.lower() == "vlc":
            self._set_badge("VLC", CYAN, "rgba(34,211,238,32)")
        else:
            self._set_badge("SMTC", ACCENT_LIGHT, "rgba(139,92,246,38)")

    def _show_steam(self, payload: dict) -> None:
        self.pages.setCurrentIndex(2)
        self.steam_name.setText(str(payload.get("name") or "Jeu Steam"))
        appid = payload.get("appid")
        self.steam_source.setText(
            "Steam · jeu en cours" if not appid else f"Steam · AppID {appid}"
        )
        key = (payload.get("appid"), payload.get("name"))
        cover = payload.get("cover")
        if key != self._steam_cover_key or cover is not self._steam_cover_data:
            self._steam_cover_key = key
            self._steam_cover_data = cover
            self.steam_cover.setPixmap(
                rounded_cover(cover, 56, "S", "#173042", "#0f2027")
            )
        self._set_badge("STEAM", GREEN, "rgba(74,222,128,30)")

    def _set_badge(self, text: str, color: str, background: str) -> None:
        self.mode_badge.setText(text)
        self.mode_badge.setStyleSheet(
            "font-size:8px; font-weight:700; letter-spacing:1px;"
            f" color:{color}; background:{background}; border-radius:4px;"
            " padding:1px 5px;"
        )


# ---------------------------------------------------------------------------
# Panneau de paramètres
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Fenêtres de widgets indépendantes
# ---------------------------------------------------------------------------

class _WinMSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", ctypes.c_void_p),
        ("message", ctypes.c_uint),
        ("wParam", ctypes.c_size_t),
        ("lParam", ctypes.c_ssize_t),
        ("time", ctypes.c_uint),
        ("pt_x", ctypes.c_long),
        ("pt_y", ctypes.c_long),
        ("lPrivate", ctypes.c_uint),
    ]


def _set_click_through(widget: QWidget, enabled: bool) -> None:
    """Compatibilité : le clic-à-travers est géré par WM_NCHITTEST.

    On s'assure seulement que l'ancien style WS_EX_TRANSPARENT (qui bloquait
    *tous* les clics, y compris sur les boutons) ne reste jamais appliqué.
    """
    if os.name != "nt":
        return
    try:
        hwnd = ctypes.c_void_p(int(widget.winId()))
        user32 = ctypes.windll.user32
        get_long = getattr(user32, "GetWindowLongPtrW", user32.GetWindowLongW)
        set_long = getattr(user32, "SetWindowLongPtrW", user32.SetWindowLongW)
        get_long.restype = ctypes.c_ssize_t
        get_long.argtypes = [ctypes.c_void_p, ctypes.c_int]
        set_long.restype = ctypes.c_ssize_t
        set_long.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]

        gwl_exstyle = -20
        ws_ex_transparent = 0x00000020
        ws_ex_layered = 0x00080000

        style = get_long(hwnd, gwl_exstyle)
        style &= ~ws_ex_transparent
        style |= ws_ex_layered
        set_long(hwnd, gwl_exstyle, style)
    except Exception:
        pass


def _container_style(opacity: float) -> str:
    """Fond translucide seul : le texte des widgets reste toujours opaque."""
    alpha = max(0, min(255, int(round(255 * float(opacity)))))
    return (
        "QFrame#Container {"
        f" background-color: rgba(16, 16, 23, {alpha});"
        " border: 1px solid rgba(255, 255, 255, 22);"
        " border-radius: 18px;"
        " }"
    )


class WidgetWindow(QWidget):
    """Une fenêtre autonome par widget, déplaçable et toujours au premier plan."""

    moved = pyqtSignal()

    def __init__(self, widget_cls: type, config: dict, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.widget_id = widget_cls.id
        self.config = config
        self._drag_offset: Optional[QPoint] = None
        self._locked = bool(config["window"].get("locked", False))
        self._ready = False
        self._click_through = False

        self.setWindowTitle(
            f"{APP_NAME} — {widget_cls.bar_label or widget_cls.display_name}"
        )
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedWidth(WINDOW_WIDTH)
        self.setWindowIcon(make_app_icon())

        self.widget = widget_cls(config)

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 22, 22, 22)
        root.setSpacing(0)

        self.container = QFrame()
        self.container.setObjectName("Container")
        shadow = QGraphicsDropShadowEffect(self.container)
        shadow.setBlurRadius(30)
        shadow.setOffset(0, 7)
        shadow.setColor(QColor(0, 0, 0, 165))
        self.container.setGraphicsEffect(shadow)
        root.addWidget(self.container)

        layout = QVBoxLayout(self.container)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(0)
        layout.addWidget(self.widget)

        entry = config["widgets"].get(self.widget_id, {})
        self.set_opacity(float(entry.get("opacity", 0.94)))

    # -- cycle de vie ------------------------------------------------------

    def start_widget(self) -> None:
        self.widget.start()

    def stop_widget(self) -> None:
        self.widget.stop()

    def set_opacity(self, value: float) -> None:
        value = max(0.15, min(1.0, float(value)))
        self.container.setStyleSheet(_container_style(value))

    def set_locked(self, locked: bool) -> None:
        self._locked = bool(locked)

    def prepare_size(self) -> None:
        if self.layout() is not None:
            self.layout().activate()
        self.adjustSize()
        if self.isVisible():
            self._keep_on_screen()

    def mark_ready(self) -> None:
        self._ready = True

    def apply_click_through(self, enabled: bool) -> None:
        self._click_through = bool(enabled)
        _set_click_through(self, False)

    # -- clic-à-travers ----------------------------------------------------

    def nativeEvent(self, event_type, message):  # noqa: N802
        """Laisse passer les clics hors des contrôles interactifs.

        WM_NCHITTEST est évalué à chaque mouvement de souris : seuls les
        boutons et les curseurs renvoient HTCLIENT, le reste renvoie
        HTTRANSPARENT et le clic atteint la fenêtre située dessous.
        """
        if self._click_through and os.name == "nt":
            try:
                msg = ctypes.cast(
                    int(message), ctypes.POINTER(_WinMSG)
                ).contents
                if msg.message == 0x0084:  # WM_NCHITTEST
                    packed = int(msg.lParam)
                    x = ctypes.c_short(packed & 0xFFFF).value
                    y = ctypes.c_short((packed >> 16) & 0xFFFF).value
                    # Le message Windows est en pixels physiques, Qt en pixels
                    # logiques : on convertit avant le test de survol.
                    ratio = self.devicePixelRatioF() or 1.0
                    if ratio != 1.0:
                        x = int(round(x / ratio))
                        y = int(round(y / ratio))
                    if not self._hits_interactive(QPoint(x, y)):
                        return True, -1  # HTTRANSPARENT
            except Exception:
                pass
        return False, 0

    def _hits_interactive(self, global_pos: QPoint) -> bool:
        local = self.mapFromGlobal(global_pos)
        if not self.rect().contains(local):
            return False
        child = self.childAt(local)
        while child is not None and child is not self:
            if isinstance(child, (QAbstractButton, QSlider)):
                return bool(child.isVisible() and child.isEnabled())
            child = child.parentWidget()
        return False

    # -- position ----------------------------------------------------------

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.prepare_size()
        self._keep_on_screen()

    def moveEvent(self, event) -> None:  # noqa: N802
        super().moveEvent(event)
        if not self._ready:
            return
        entry = self.config["widgets"].setdefault(self.widget_id, {})
        entry["x"] = self.x()
        entry["y"] = self.y()
        self.moved.emit()

    def _keep_on_screen(self) -> None:
        screen = QApplication.screenAt(self.frameGeometry().center())
        if screen is None:
            screen = QApplication.primaryScreen()
        if screen is None:
            return
        available = screen.availableGeometry()
        max_x = max(available.left(), available.right() - self.width() + 1)
        max_y = max(available.top(), available.bottom() - self.height() + 1)
        x = min(max(self.x(), available.left()), max_x)
        y = min(max(self.y(), available.top()), max_y)
        if x != self.x() or y != self.y():
            self.move(x, y)

    # -- déplacement -------------------------------------------------------

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and not self._locked:
            self._drag_offset = (
                event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            )
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if (
            self._drag_offset is not None
            and not self._locked
            and event.buttons() & Qt.MouseButton.LeftButton
        ):
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._drag_offset is not None:
            self._drag_offset = None
            event.accept()
            return
        super().mouseReleaseEvent(event)


# ---------------------------------------------------------------------------
# Barre façon Xbox Game Bar
# ---------------------------------------------------------------------------

class GameBar(QWidget):
    widget_toggled = pyqtSignal(str, bool)
    settings_requested = pyqtSignal()
    lock_toggled = pyqtSignal()
    quit_requested = pyqtSignal()
    bar_hidden = pyqtSignal()

    def __init__(self, config: dict, widget_classes: list[type], parent=None):
        super().__init__(parent)
        self.config = config
        self.widget_classes = widget_classes
        self._chips: dict[str, QPushButton] = {}
        self._locked = bool(config["window"].get("locked", False))
        self._build_ui()

    def _build_ui(self) -> None:
        self.setWindowTitle(f"{APP_NAME} — Barre")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setWindowIcon(make_app_icon())

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 18)
        root.setSpacing(0)

        self.container = QFrame()
        self.container.setObjectName("BarContainer")
        shadow = QGraphicsDropShadowEffect(self.container)
        shadow.setBlurRadius(26)
        shadow.setOffset(0, 6)
        shadow.setColor(QColor(0, 0, 0, 150))
        self.container.setGraphicsEffect(shadow)
        root.addWidget(self.container)

        row = QHBoxLayout(self.container)
        row.setContentsMargins(14, 9, 12, 9)
        row.setSpacing(7)

        mark = QLabel("◆")
        mark.setStyleSheet(f"color:{ACCENT_LIGHT}; font-size:12px;")
        title = QLabel("NEXUS")
        title.setObjectName("AppTitle")
        row.addWidget(mark)
        row.addWidget(title)

        separator = QFrame()
        separator.setObjectName("BarSep")
        separator.setFixedSize(1, 20)
        row.addWidget(separator)

        for cls in self.widget_classes:
            chip = QPushButton(cls.bar_label or cls.display_name)
            chip.setObjectName("Chip")
            chip.setCheckable(True)
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            enabled = bool(
                self.config["widgets"].get(cls.id, {}).get(
                    "enabled", cls.default_enabled
                )
            )
            chip.setChecked(enabled)
            chip.toggled.connect(
                lambda checked, widget_id=cls.id: self.widget_toggled.emit(
                    widget_id, bool(checked)
                )
            )
            self._chips[cls.id] = chip
            row.addWidget(chip)

        row.addStretch(1)

        self.lock_button = make_icon_button("", "Verrouiller les widgets")
        self.lock_button.setIcon(make_lock_icon(False))
        self.lock_button.setIconSize(QSize(16, 16))
        self.lock_button.clicked.connect(self.lock_toggled.emit)
        row.addWidget(self.lock_button)

        self.gear_button = make_icon_button("", "Paramètres")
        self.gear_button.setIcon(make_gear_icon())
        self.gear_button.setIconSize(QSize(16, 16))
        self.gear_button.clicked.connect(self.settings_requested.emit)
        row.addWidget(self.gear_button)

        self.quit_button = make_icon_button("", "Quitter Nexus Overlay")
        self.quit_button.setIcon(make_power_icon())
        self.quit_button.setIconSize(QSize(15, 15))
        self.quit_button.setProperty("danger", True)
        self.quit_button.clicked.connect(self.quit_requested.emit)
        row.addWidget(self.quit_button)

        shortcut = QShortcut(QKeySequence("Escape"), self)
        shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        shortcut.activated.connect(self.hide_bar)

        self.set_locked(self._locked)

    # -- API ---------------------------------------------------------------

    def set_widget_enabled_state(self, widget_id: str, enabled: bool) -> None:
        chip = self._chips.get(widget_id)
        if chip is None:
            return
        chip.blockSignals(True)
        chip.setChecked(bool(enabled))
        chip.blockSignals(False)

    def set_locked(self, locked: bool) -> None:
        self._locked = bool(locked)
        self.lock_button.setIcon(
            make_lock_icon(self._locked, AMBER if self._locked else "#c9c9dd")
        )
        self.lock_button.setIconSize(QSize(16, 16))
        self.lock_button.setToolTip(
            "Déverrouiller les widgets" if self._locked else "Verrouiller les widgets"
        )
        self.lock_button.setProperty("locked", self._locked)
        self.lock_button.style().unpolish(self.lock_button)
        self.lock_button.style().polish(self.lock_button)

    def set_settings_hotkey(self, spec: str) -> None:
        self.gear_button.setToolTip(f"Paramètres ({spec or 'non défini'})")

    def show_bar(self) -> None:
        self.adjustSize()
        self._position()
        self.show()
        self.raise_()
        self.activateWindow()

    def hide_bar(self) -> None:
        if not self.isVisible():
            return
        self.hide()
        self.bar_hidden.emit()

    def _position(self) -> None:
        screen = QApplication.screenAt(self.frameGeometry().center())
        if screen is None:
            screen = QApplication.primaryScreen()
        if screen is None:
            return
        available = screen.availableGeometry()
        x = available.center().x() - self.width() // 2
        y = available.top() + 12
        self.move(max(available.left(), x), y)


# ---------------------------------------------------------------------------
# Paramètres
# ---------------------------------------------------------------------------

class SettingsPage(QWidget):
    widget_toggled = pyqtSignal(str, bool)
    widget_opacity_changed = pyqtSignal(str, int)
    hotkeys_applied = pyqtSignal(str, str)
    vlc_hide_changed = pyqtSignal(bool)
    recenter_requested = pyqtSignal()
    reset_opacity_requested = pyqtSignal()
    closed = pyqtSignal()

    def __init__(
        self,
        config: dict,
        widget_classes: list[type],
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.config = config
        self.widget_classes = widget_classes
        self._checkboxes: dict[str, QCheckBox] = {}
        self._opacity_sliders: dict[str, QSlider] = {}
        self._opacity_values: dict[str, QLabel] = {}
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(9)

        header = QHBoxLayout()
        title = QLabel("PARAMÈTRES")
        title.setObjectName("Caption")
        close = make_icon_button("✕", "Fermer les paramètres", 26)
        close.clicked.connect(self.closed.emit)
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(close)
        layout.addLayout(header)

        # Fond des widgets --------------------------------------------------
        caption = QLabel("FOND DES WIDGETS")
        caption.setObjectName("Caption")
        layout.addWidget(caption)

        note = QLabel(
            "L'opacité ne s'applique qu'au fond : le texte reste toujours net et opaque."
        )
        note.setObjectName("Tiny")
        note.setWordWrap(True)
        layout.addWidget(note)

        for cls in self.widget_classes:
            entry = self.config["widgets"].get(cls.id, {})
            card = QFrame()
            card.setObjectName("Card")
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(10, 9, 10, 10)
            card_layout.setSpacing(6)

            top = QHBoxLayout()
            checkbox = QCheckBox(cls.display_name.replace("&", "&&"))
            checkbox.setCursor(Qt.CursorShape.PointingHandCursor)
            checkbox.setChecked(
                bool(entry.get("enabled", cls.default_enabled))
            )
            checkbox.toggled.connect(
                lambda checked, widget_id=cls.id: self.widget_toggled.emit(
                    widget_id, bool(checked)
                )
            )
            value = QLabel("94 %")
            value.setObjectName("MetricValue")
            top.addWidget(checkbox)
            top.addStretch(1)
            top.addWidget(value)
            card_layout.addLayout(top)

            description = QLabel(cls.description)
            description.setObjectName("Tiny")
            description.setWordWrap(True)
            card_layout.addWidget(description)

            slider = QSlider(Qt.Orientation.Horizontal)
            slider.setRange(15, 100)
            slider.setValue(
                int(round(float(entry.get("opacity", 0.94)) * 100))
            )
            slider.setCursor(Qt.CursorShape.PointingHandCursor)
            slider.valueChanged.connect(
                lambda value_int, widget_id=cls.id: self._on_opacity(
                    widget_id, int(value_int)
                )
            )
            card_layout.addWidget(slider)

            self._checkboxes[cls.id] = checkbox
            self._opacity_sliders[cls.id] = slider
            self._opacity_values[cls.id] = value
            value.setText(f"{slider.value()} %")
            layout.addWidget(card)

        layout.addWidget(self._separator())

        # VLC ---------------------------------------------------------------
        vlc_caption = QLabel("VLC")
        vlc_caption.setObjectName("Caption")
        layout.addWidget(vlc_caption)

        self.vlc_checkbox = QCheckBox(
            "Masquer la fenêtre VLC pendant la lecture".replace("&", "&&")
        )
        self.vlc_checkbox.setCursor(Qt.CursorShape.PointingHandCursor)
        self.vlc_checkbox.setChecked(
            bool(self.config.get("vlc", {}).get("hide_window", True))
        )
        self.vlc_checkbox.toggled.connect(
            lambda checked: self.vlc_hide_changed.emit(bool(checked))
        )
        layout.addWidget(self.vlc_checkbox)

        vlc_note = QLabel(
            "Le morceau reste affiché dans le widget Média ; la fenêtre VLC est "
            "restaurée dès que la lecture s'arrête."
        )
        vlc_note.setObjectName("Tiny")
        vlc_note.setWordWrap(True)
        layout.addWidget(vlc_note)

        layout.addWidget(self._separator())

        # Raccourcis --------------------------------------------------------
        hotkeys_caption = QLabel("RACCOURCIS GLOBAUX")
        hotkeys_caption.setObjectName("Caption")
        layout.addWidget(hotkeys_caption)

        toggle_row = QHBoxLayout()
        toggle_label = QLabel("Barre des widgets")
        toggle_label.setObjectName("MetricName")
        self.toggle_edit = QLineEdit(
            normalize_hotkey(self.config["hotkeys"].get("toggle", "alt+g"))
        )
        self.toggle_edit.setPlaceholderText("alt+g")
        self.toggle_edit.setClearButtonEnabled(True)
        self.toggle_edit.setFixedWidth(142)
        toggle_row.addWidget(toggle_label)
        toggle_row.addStretch(1)
        toggle_row.addWidget(self.toggle_edit)
        layout.addLayout(toggle_row)

        settings_row = QHBoxLayout()
        settings_label = QLabel("Paramètres")
        settings_label.setObjectName("MetricName")
        self.settings_edit = QLineEdit(
            normalize_hotkey(self.config["hotkeys"].get("settings", "ctrl+alt+g"))
        )
        self.settings_edit.setPlaceholderText("ctrl+alt+g")
        self.settings_edit.setClearButtonEnabled(True)
        self.settings_edit.setFixedWidth(142)
        settings_row.addWidget(settings_label)
        settings_row.addStretch(1)
        settings_row.addWidget(self.settings_edit)
        layout.addLayout(settings_row)

        apply_row = QHBoxLayout()
        self.hotkey_status = QLabel("")
        self.hotkey_status.setObjectName("Tiny")
        self.hotkey_status.setWordWrap(True)
        apply = QPushButton("Appliquer")
        apply.setObjectName("Primary")
        apply.setCursor(Qt.CursorShape.PointingHandCursor)
        apply.clicked.connect(self._apply_hotkeys)
        self.toggle_edit.returnPressed.connect(self._apply_hotkeys)
        self.settings_edit.returnPressed.connect(self._apply_hotkeys)
        apply_row.addWidget(self.hotkey_status, 1)
        apply_row.addWidget(apply)
        layout.addLayout(apply_row)

        layout.addWidget(self._separator())

        # Actions -----------------------------------------------------------
        actions = QHBoxLayout()
        recenter = QPushButton("Recentrer les widgets")
        recenter.setObjectName("Ghost")
        recenter.setCursor(Qt.CursorShape.PointingHandCursor)
        recenter.clicked.connect(self.recenter_requested.emit)
        reset = QPushButton("Opacité par défaut")
        reset.setObjectName("Ghost")
        reset.setCursor(Qt.CursorShape.PointingHandCursor)
        reset.clicked.connect(self.reset_opacity_requested.emit)
        actions.addWidget(recenter)
        actions.addWidget(reset)
        actions.addStretch(1)
        layout.addLayout(actions)

        self.config_label = ElidedLabel(f"Config : {CONFIG_PATH}")
        self.config_label.setObjectName("Tiny")
        self.config_label.setToolTip(str(CONFIG_PATH))
        layout.addWidget(self.config_label)

        layout.addStretch(1)

    @staticmethod
    def _separator() -> QFrame:
        line = QFrame()
        line.setObjectName("Sep")
        line.setFixedHeight(1)
        return line

    # -- états -------------------------------------------------------------

    def _on_opacity(self, widget_id: str, value: int) -> None:
        label = self._opacity_values.get(widget_id)
        if label is not None:
            label.setText(f"{value} %")
        self.widget_opacity_changed.emit(widget_id, value)

    def set_widget_enabled_state(self, widget_id: str, enabled: bool) -> None:
        checkbox = self._checkboxes.get(widget_id)
        if checkbox is None:
            return
        checkbox.blockSignals(True)
        checkbox.setChecked(bool(enabled))
        checkbox.blockSignals(False)

    def set_widget_opacity_state(self, widget_id: str, percent: int) -> None:
        slider = self._opacity_sliders.get(widget_id)
        label = self._opacity_values.get(widget_id)
        if slider is not None:
            slider.blockSignals(True)
            slider.setValue(int(percent))
            slider.blockSignals(False)
        if label is not None:
            label.setText(f"{int(percent)} %")

    def _apply_hotkeys(self) -> None:
        self.hotkeys_applied.emit(
            self.toggle_edit.text().strip(),
            self.settings_edit.text().strip(),
        )

    def set_hotkey_status(self, ok: bool, message: str) -> None:
        color = GREEN if ok else RED
        self.hotkey_status.setStyleSheet(f"color:{color}; font-size:9px;")
        self.hotkey_status.setText(message)

    def refresh_from_config(self) -> None:
        for cls in self.widget_classes:
            entry = self.config["widgets"].get(cls.id, {})
            checkbox = self._checkboxes.get(cls.id)
            if checkbox is not None:
                checkbox.blockSignals(True)
                checkbox.setChecked(
                    bool(entry.get("enabled", cls.default_enabled))
                )
                checkbox.blockSignals(False)
            slider = self._opacity_sliders.get(cls.id)
            label = self._opacity_values.get(cls.id)
            if slider is not None:
                slider.blockSignals(True)
                slider.setValue(
                    int(round(float(entry.get("opacity", 0.94)) * 100))
                )
                slider.blockSignals(False)
            if label is not None:
                label.setText(f"{slider.value()} %" if slider is not None else "—")

        self.vlc_checkbox.blockSignals(True)
        self.vlc_checkbox.setChecked(
            bool(self.config.get("vlc", {}).get("hide_window", True))
        )
        self.vlc_checkbox.blockSignals(False)

        self.toggle_edit.setText(
            normalize_hotkey(self.config["hotkeys"].get("toggle", "alt+g"))
        )
        self.settings_edit.setText(
            normalize_hotkey(self.config["hotkeys"].get("settings", "ctrl+alt+g"))
        )


class SettingsWindow(QWidget):
    closed = pyqtSignal()

    def __init__(
        self,
        config: dict,
        widget_classes: list[type],
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self._emitting_close = False

        self.setWindowTitle(f"{APP_NAME} — Paramètres")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedWidth(452)
        self.setWindowIcon(make_app_icon())

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 24, 24, 24)
        root.setSpacing(0)

        self.container = QFrame()
        self.container.setObjectName("Container")
        shadow = QGraphicsDropShadowEffect(self.container)
        shadow.setBlurRadius(30)
        shadow.setOffset(0, 7)
        shadow.setColor(QColor(0, 0, 0, 165))
        self.container.setGraphicsEffect(shadow)
        root.addWidget(self.container)

        layout = QVBoxLayout(self.container)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(0)

        self.page = SettingsPage(config, widget_classes)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.scroll.setWidget(self.page)
        layout.addWidget(self.scroll)

        self.page.closed.connect(self.close)

        shortcut = QShortcut(QKeySequence("Escape"), self)
        shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        shortcut.activated.connect(self.close)

    def show_centered(self) -> None:
        self.page.refresh_from_config()
        self.adjustSize()

        screen = QApplication.screenAt(self.frameGeometry().center())
        if screen is None:
            screen = QApplication.primaryScreen()
        if screen is not None:
            available = screen.availableGeometry()
            max_height = int(available.height() * 0.86)
            desired = self.page.sizeHint().height() + 2
            height = min(max(300, desired), max_height)
            self.setFixedHeight(height)
            x = available.center().x() - self.width() // 2
            y = available.center().y() - height // 2
            self.move(max(available.left(), x), max(available.top(), y))

        self.show()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, event) -> None:  # noqa: N802
        self.scroll.verticalScrollBar().setValue(0)
        super().closeEvent(event)
        if not self._emitting_close:
            self._emitting_close = True
            self.closed.emit()
            self._emitting_close = False


# ---------------------------------------------------------------------------
# Orchestrateur
# ---------------------------------------------------------------------------

class NexusApp(QObject):
    """Assemble les fenêtres de widgets, la barre et les paramètres."""

    def __init__(self, config: dict, parent: Optional[QObject] = None):
        super().__init__(parent)
        self.config = config
        self.widget_windows: dict[str, WidgetWindow] = {}
        self._bar_visible = False
        self._click_through = True
        self._locked = bool(config["window"].get("locked", False))
        self._vlc_playing = False
        self._vlc_hidden: set[int] = set()
        self._vlc_autohide_suspended = False
        self._shutdown_done = False

        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.timeout.connect(self._flush_save)

        self._show_event_timer = QTimer(self)
        self._show_event_timer.setInterval(250)
        self._show_event_timer.timeout.connect(self._poll_show_event)
        self._show_event_timer.start()

        # Garde-fou : masque aussi toute nouvelle fenêtre VLC ouverte pendant
        # la lecture (plusieurs morceaux ouverts depuis l'Explorateur…).
        self._vlc_guard_timer = QTimer(self)
        self._vlc_guard_timer.setInterval(800)
        self._vlc_guard_timer.timeout.connect(self._guard_vlc_hidden)
        self._vlc_guard_timer.start()

        self._build_widgets()
        self._build_bar()
        self._build_settings()
        self._setup_hotkeys()
        self._place_windows()
        self._apply_visibility()
        self._set_bar_visible(True)

    # -- construction ------------------------------------------------------

    def _build_widgets(self) -> None:
        for cls in WIDGET_CLASSES:
            window = WidgetWindow(cls, self.config)
            window.moved.connect(self._schedule_save)
            window.set_locked(self._locked)
            self.widget_windows[cls.id] = window

        media = self.widget_windows.get("media")
        if media is not None:
            media.widget.vlc_playing_changed.connect(self._on_vlc_playing)
            media.widget.vlc_visibility_toggled.connect(self._toggle_vlc_hidden)

    def _build_bar(self) -> None:
        self.bar = GameBar(self.config, WIDGET_CLASSES)
        self.bar.widget_toggled.connect(self._set_widget_enabled)
        self.bar.settings_requested.connect(self.show_settings)
        self.bar.lock_toggled.connect(self._toggle_lock)
        self.bar.quit_requested.connect(self.quit)
        self.bar.bar_hidden.connect(self._on_bar_hidden)
        self.bar.set_locked(self._locked)
        self.bar.set_settings_hotkey(
            self.config["hotkeys"].get("settings", "ctrl+alt+g")
        )

    def _build_settings(self) -> None:
        self.settings = SettingsWindow(self.config, WIDGET_CLASSES)
        page = self.settings.page
        page.widget_toggled.connect(self._set_widget_enabled)
        page.widget_opacity_changed.connect(self._set_widget_opacity)
        page.hotkeys_applied.connect(self._apply_hotkeys)
        page.vlc_hide_changed.connect(self._set_vlc_hide)
        page.recenter_requested.connect(self._recenter)
        page.reset_opacity_requested.connect(self._reset_opacity)

    def _setup_hotkeys(self) -> None:
        self.hotkeys = HotkeyManager(self)
        self.hotkeys.toggle_requested.connect(self._on_toggle_hotkey)
        self.hotkeys.settings_requested.connect(self.show_settings)
        self.hotkeys.status_changed.connect(self._on_hotkey_status)
        ok, message = self.hotkeys.register(
            self.config["hotkeys"].get("toggle", "alt+g"),
            self.config["hotkeys"].get("settings", "ctrl+alt+g"),
        )
        self.settings.page.set_hotkey_status(ok, message)

    # -- affichage ---------------------------------------------------------

    def show(self) -> None:
        for widget_id, window in self.widget_windows.items():
            entry = self.config["widgets"].get(widget_id, {})
            if entry.get("enabled", True):
                window.show()
                window.raise_()
        if self._bar_visible:
            self.bar.raise_()
        self._apply_click_through(self._click_through)

    def _place_windows(self, reset: bool = False) -> None:
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        available = screen.availableGeometry()
        default_x = available.right() - WINDOW_WIDTH - 24
        cursor_y = available.top() + 24

        for cls in WIDGET_CLASSES:
            window = self.widget_windows[cls.id]
            window.prepare_size()
            entry = self.config["widgets"].setdefault(cls.id, {})
            x, y = entry.get("x"), entry.get("y")
            if reset or x is None or y is None:
                window.move(default_x, cursor_y)
            else:
                window.move(int(x), int(y))
            window.mark_ready()
            cursor_y += window.height() + 12

    def _apply_visibility(self) -> None:
        for cls in WIDGET_CLASSES:
            window = self.widget_windows[cls.id]
            entry = self.config["widgets"].setdefault(cls.id, {})
            if bool(entry.get("enabled", cls.default_enabled)):
                window.start_widget()
                window.show()
            else:
                window.stop_widget()
                window.hide()

    # -- barre -------------------------------------------------------------

    def _on_toggle_hotkey(self) -> None:
        self._set_bar_visible(not self._bar_visible)

    def _on_bar_hidden(self) -> None:
        self._set_bar_visible(False)

    def _set_bar_visible(self, visible: bool) -> None:
        visible = bool(visible)
        self._bar_visible = visible
        self._click_through = not visible

        if visible:
            for widget_id, window in self.widget_windows.items():
                entry = self.config["widgets"].get(widget_id, {})
                if entry.get("enabled", True):
                    window.show()
                    window.raise_()
            self.bar.show_bar()
            self.bar.raise_()
        else:
            self.bar.hide()

        self._apply_click_through(self._click_through)

    def _apply_click_through(self, enabled: bool) -> None:
        for window in self.widget_windows.values():
            if window.isVisible():
                window.apply_click_through(enabled)

    # -- widgets -----------------------------------------------------------

    def _set_widget_enabled(self, widget_id: str, enabled: bool) -> None:
        window = self.widget_windows.get(widget_id)
        if window is None:
            return
        enabled = bool(enabled)
        entry = self.config["widgets"].setdefault(widget_id, {})
        if bool(entry.get("enabled", False)) == enabled:
            return
        entry["enabled"] = enabled

        if enabled:
            window.start_widget()
            window.show()
            window.prepare_size()
            window.apply_click_through(self._click_through)
        else:
            window.stop_widget()
            window.hide()

        self.bar.set_widget_enabled_state(widget_id, enabled)
        self.settings.page.set_widget_enabled_state(widget_id, enabled)
        self._schedule_save()

    def _set_widget_opacity(self, widget_id: str, percent: int) -> None:
        window = self.widget_windows.get(widget_id)
        if window is None:
            return
        value = max(0.15, min(1.0, percent / 100.0))
        entry = self.config["widgets"].setdefault(widget_id, {})
        entry["opacity"] = value
        window.set_opacity(value)
        self.settings.page.set_widget_opacity_state(widget_id, percent)
        self._schedule_save()

    def _reset_opacity(self) -> None:
        for cls in WIDGET_CLASSES:
            entry = self.config["widgets"].setdefault(cls.id, {})
            entry["opacity"] = 0.94
            window = self.widget_windows.get(cls.id)
            if window is not None:
                window.set_opacity(0.94)
        self.settings.page.refresh_from_config()
        self._schedule_save()

    def _recenter(self) -> None:
        self._place_windows(reset=True)
        self._schedule_save()

    # -- VLC ---------------------------------------------------------------

    def _vlc_hide_enabled(self) -> bool:
        return bool(self.config.get("vlc", {}).get("hide_window", True))

    def _on_vlc_playing(self, playing: bool) -> None:
        self._vlc_playing = bool(playing)
        self._vlc_autohide_suspended = False
        if not self._vlc_playing or not self._vlc_hide_enabled():
            self._restore_vlc()
            return
        self._hide_vlc()

    def _set_vlc_hide(self, enabled: bool) -> None:
        self.config.setdefault("vlc", {})["hide_window"] = bool(enabled)
        self._vlc_autohide_suspended = False
        if not enabled:
            self._restore_vlc()
        elif self._vlc_playing:
            self._hide_vlc()
        self._schedule_save()

    def _guard_vlc_hidden(self) -> None:
        if (
            self._vlc_playing
            and not self._vlc_autohide_suspended
            and self._vlc_hide_enabled()
        ):
            self._hide_vlc()

    def _hide_vlc(self, force: bool = False) -> None:
        """Masque toutes les fenêtres principales VLC visibles (SW_HIDE)."""
        if not force:
            if self._vlc_autohide_suspended or not self._vlc_playing:
                return
            if not self._vlc_hide_enabled():
                return
        windows = find_vlc_windows(include_hidden=False)
        if not windows:
            return
        hidden = hide_windows([hwnd for hwnd, _title, _visible in windows])
        if hidden:
            self._vlc_hidden.update(hidden)
            self._notify_vlc_hidden(True)

    def _restore_vlc(self) -> None:
        hidden = list(self._vlc_hidden)
        self._vlc_hidden.clear()
        if hidden:
            show_windows(hidden)
        self._notify_vlc_hidden(False)

    def _toggle_vlc_hidden(self) -> None:
        """Bouton œil du widget Média pour VLC (auto-masquage actif)."""
        if self._vlc_hidden:
            # L'utilisateur veut revoir VLC : on suspend l'auto-masquage
            # jusqu'à la prochaine transition lecture/pause.
            self._vlc_autohide_suspended = True
            self._restore_vlc()
        else:
            self._vlc_autohide_suspended = False
            self._hide_vlc(force=True)

    def _notify_vlc_hidden(self, hidden: bool) -> None:
        window = self.widget_windows.get("media")
        if window is None:
            return
        widget = window.widget
        setter = getattr(widget, "set_vlc_hidden", None)
        if callable(setter):
            setter(bool(hidden))

    # -- paramètres --------------------------------------------------------

    def show_settings(self) -> None:
        self.settings.show_centered()

    def _apply_hotkeys(self, toggle_spec: str, settings_spec: str) -> None:
        ok, message = self.hotkeys.register(toggle_spec, settings_spec)
        self.settings.page.set_hotkey_status(ok, message)
        if not ok:
            return
        self.config["hotkeys"]["toggle"] = normalize_hotkey(toggle_spec)
        self.config["hotkeys"]["settings"] = normalize_hotkey(settings_spec)
        self.settings.page.toggle_edit.setText(self.config["hotkeys"]["toggle"])
        self.settings.page.settings_edit.setText(self.config["hotkeys"]["settings"])
        self.bar.set_settings_hotkey(self.config["hotkeys"]["settings"])
        self._schedule_save()

    def _on_hotkey_status(self, ok: bool, message: str) -> None:
        self.settings.page.set_hotkey_status(ok, message)

    def _toggle_lock(self) -> None:
        self._locked = not self._locked
        self.config["window"]["locked"] = self._locked
        for window in self.widget_windows.values():
            window.set_locked(self._locked)
        self.bar.set_locked(self._locked)
        self._schedule_save()

    # -- second lancement --------------------------------------------------

    def _poll_show_event(self) -> None:
        if not _SHOW_EVENT_HANDLE:
            return
        try:
            result = ctypes.windll.kernel32.WaitForSingleObject(
                _SHOW_EVENT_HANDLE, 0
            )
        except Exception:
            return
        if result == 0:  # WAIT_OBJECT_0
            self._bring_to_front()

    def _bring_to_front(self) -> None:
        self._set_bar_visible(True)
        for widget_id, window in self.widget_windows.items():
            entry = self.config["widgets"].get(widget_id, {})
            if entry.get("enabled", True):
                window.show()
                window.raise_()
        try:
            user32 = ctypes.windll.user32
            user32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
            user32.SetForegroundWindow(ctypes.c_void_p(int(self.bar.winId())))
        except Exception:
            pass

    # -- arrêt -------------------------------------------------------------

    def quit(self) -> None:
        QApplication.quit()

    def shutdown(self) -> None:
        if self._shutdown_done:
            return
        self._shutdown_done = True
        self._save_timer.stop()
        self._vlc_guard_timer.stop()
        self._flush_save()
        for window in self.widget_windows.values():
            window.stop_widget()
            window.hide()
        self._restore_vlc()
        self.hotkeys.unregister_all()
        self.bar.hide()
        self.settings.close()

    # -- sauvegarde --------------------------------------------------------

    def _schedule_save(self) -> None:
        self._save_timer.start(350)

    def _flush_save(self) -> None:
        save_config(self.config)

# ---------------------------------------------------------------------------
# Styles
# ---------------------------------------------------------------------------

STYLESHEET = f"""
QWidget {{
    color: {TEXT};
    font-family: "Segoe UI", "Segoe UI Variable Text", sans-serif;
    font-size: 12px;
}}
QFrame#Container {{
    background-color: rgba(16, 16, 23, 247);
    border: 1px solid rgba(255, 255, 255, 22);
    border-radius: 18px;
}}
QFrame#Sep {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 rgba(255, 255, 255, 0),
        stop:0.12 rgba(255, 255, 255, 46),
        stop:0.88 rgba(255, 255, 255, 46),
        stop:1 rgba(255, 255, 255, 0));
    border: none;
}}
QLabel#AppTitle {{
    font-size: 12px;
    font-weight: 700;
    letter-spacing: 2px;
    color: #f2f2fa;
}}
QLabel#AppSub {{
    font-size: 8px;
    font-weight: 600;
    letter-spacing: 2px;
    color: {MUTED};
}}
QLabel#Caption {{
    font-size: 8px;
    font-weight: 700;
    letter-spacing: 1.5px;
    color: #85859f;
}}
QLabel#MetricName {{
    font-size: 11px;
    color: #b9b9cd;
}}
QLabel#MetricValue {{
    font-size: 11px;
    font-weight: 600;
    color: #f2f2fa;
}}
QLabel#Muted {{
    font-size: 11px;
    color: #9494ad;
}}
QLabel#Tiny {{
    font-size: 9px;
    color: #85859f;
}}
QLabel#StatusDot {{
    font-size: 8px;
}}
QLabel#Badge {{
    font-size: 8px;
    font-weight: 700;
    letter-spacing: 1px;
    color: {ACCENT_LIGHT};
    background-color: rgba(139, 92, 246, 38);
    border-radius: 4px;
    padding: 1px 5px;
}}
QLabel#MediaTitle {{
    font-size: 13px;
    font-weight: 600;
    color: #f5f5ff;
}}
QLabel#IdleIcon {{
    font-size: 22px;
    color: #a9a9c2;
    background-color: rgba(255, 255, 255, 10);
    border: 1px solid rgba(255, 255, 255, 16);
    border-radius: 12px;
}}
QFrame#VolumePanel {{
    background-color: rgba(255, 255, 255, 9);
    border: 1px solid rgba(255, 255, 255, 18);
    border-radius: 10px;
}}
QPushButton#IconButton {{
    background-color: transparent;
    border: none;
    border-radius: 7px;
    color: #c9c9dd;
    font-size: 13px;
    padding: 0px;
}}
QPushButton#IconButton:hover {{
    background-color: rgba(255, 255, 255, 22);
    color: #ffffff;
}}
QPushButton#IconButton:pressed {{
    background-color: rgba(255, 255, 255, 38);
}}
QPushButton#IconButton[danger="true"]:hover {{
    background-color: rgba(239, 68, 68, 95);
    color: #ffffff;
}}
QPushButton#IconButton[locked="true"] {{
    color: {AMBER};
    background-color: rgba(251, 191, 36, 28);
}}
QPushButton#Transport {{
    background-color: transparent;
    border: none;
    border-radius: 13px;
    color: #d8d8e8;
    font-size: 12px;
    padding: 0px;
}}
QPushButton#Transport:hover {{
    background-color: rgba(255, 255, 255, 28);
    color: #ffffff;
}}
QPushButton#Transport[play="true"] {{
    background-color: rgba(139, 92, 246, 70);
    color: #ffffff;
}}
QPushButton#Transport[play="true"]:hover {{
    background-color: rgba(139, 92, 246, 105);
}}
QCheckBox {{
    spacing: 8px;
    color: {TEXT};
    font-size: 11px;
}}
QCheckBox::indicator {{
    width: 15px;
    height: 15px;
    border-radius: 4px;
    border: 1px solid rgba(255, 255, 255, 55);
    background-color: rgba(255, 255, 255, 8);
}}
QCheckBox::indicator:hover {{
    border-color: {ACCENT_LIGHT};
}}
QCheckBox::indicator:checked {{
    background-color: {ACCENT};
    border: 1px solid {ACCENT};
}}
QSlider::groove:horizontal {{
    height: 4px;
    background-color: rgba(255, 255, 255, 20);
    border-radius: 2px;
}}
QSlider::sub-page:horizontal {{
    background-color: {ACCENT};
    border-radius: 2px;
}}
QSlider::handle:horizontal {{
    width: 14px;
    height: 14px;
    margin: -5px 0px;
    border-radius: 7px;
    background-color: #f5f5ff;
}}
QLineEdit {{
    background-color: rgba(255, 255, 255, 12);
    border: 1px solid rgba(255, 255, 255, 25);
    border-radius: 7px;
    padding: 4px 8px;
    color: {TEXT};
    selection-background-color: {ACCENT};
}}
QLineEdit:focus {{
    border-color: {ACCENT};
}}
QPushButton#Primary {{
    background-color: {ACCENT};
    border: none;
    border-radius: 8px;
    padding: 6px 14px;
    color: #ffffff;
    font-weight: 600;
}}
QPushButton#Primary:hover {{
    background-color: #9d6fff;
}}
QPushButton#Primary:pressed {{
    background-color: #7c4ded;
}}
QPushButton#Ghost {{
    background-color: rgba(255, 255, 255, 12);
    border: 1px solid rgba(255, 255, 255, 18);
    border-radius: 8px;
    padding: 6px 12px;
    color: #c9c9dd;
}}
QPushButton#Ghost:hover {{
    background-color: rgba(255, 255, 255, 22);
    color: #ffffff;
}}
QFrame#BarContainer {{
    background-color: rgba(18, 18, 26, 242);
    border: 1px solid rgba(255, 255, 255, 28);
    border-radius: 14px;
}}
QFrame#Card {{
    background-color: rgba(255, 255, 255, 8);
    border: 1px solid rgba(255, 255, 255, 14);
    border-radius: 10px;
}}
QFrame#BarSep {{
    background-color: rgba(255, 255, 255, 30);
    border: none;
}}
QPushButton#Chip {{
    background-color: rgba(255, 255, 255, 10);
    border: 1px solid rgba(255, 255, 255, 16);
    border-radius: 10px;
    padding: 5px 11px;
    color: #c9c9dd;
    font-size: 11px;
}}
QPushButton#Chip:hover {{
    background-color: rgba(255, 255, 255, 20);
    color: #ffffff;
}}
QPushButton#Chip:checked {{
    background-color: rgba(139, 92, 246, 80);
    border: 1px solid rgba(167, 139, 250, 150);
    color: #ffffff;
    font-weight: 600;
}}
QPushButton#Chip:checked:hover {{
    background-color: rgba(139, 92, 246, 110);
}}
QScrollArea {{
    background: transparent;
    border: none;
}}
QScrollArea > QWidget > QWidget {{
    background: transparent;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 0px;
}}
QScrollBar::handle:vertical {{
    background-color: rgba(255, 255, 255, 38);
    border-radius: 4px;
    min-height: 24px;
}}
QScrollBar::handle:vertical:hover {{
    background-color: rgba(255, 255, 255, 60);
}}
QScrollBar::add-line:vertical,
QScrollBar::sub-line:vertical {{
    height: 0px;
    background: transparent;
}}
QScrollBar::add-page:vertical,
QScrollBar::sub-page:vertical {{
    background: transparent;
}}
QToolTip {{
    background-color: #1c1c26;
    color: {TEXT};
    border: 1px solid rgba(255, 255, 255, 30);
    padding: 4px 6px;
}}
"""


# ---------------------------------------------------------------------------
# Instance unique
# ---------------------------------------------------------------------------

_MUTEX_HANDLE = None
_SHOW_EVENT_NAME = f"Local\\{APP_ID}.Show"
_SHOW_EVENT_HANDLE = None


def acquire_single_instance() -> bool:
    global _MUTEX_HANDLE
    try:
        kernel32 = ctypes.windll.kernel32
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        kernel32.CreateMutexW.argtypes = [
            ctypes.c_void_p,
            ctypes.c_bool,
            ctypes.c_wchar_p,
        ]
        kernel32.SetLastError(0)
        _MUTEX_HANDLE = kernel32.CreateMutexW(None, False, f"Local\\{APP_ID}")
        return kernel32.GetLastError() != 183  # ERROR_ALREADY_EXISTS
    except Exception:
        return True


def create_show_event() -> None:
    """Crée l'événement qui permet à un 2e lancement de réafficher l'overlay."""
    global _SHOW_EVENT_HANDLE
    try:
        kernel32 = ctypes.windll.kernel32
        kernel32.CreateEventW.restype = ctypes.c_void_p
        kernel32.CreateEventW.argtypes = [
            ctypes.c_void_p,
            ctypes.c_bool,
            ctypes.c_bool,
            ctypes.c_wchar_p,
        ]
        kernel32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        kernel32.WaitForSingleObject.restype = ctypes.c_uint32
        _SHOW_EVENT_HANDLE = kernel32.CreateEventW(
            None, False, False, _SHOW_EVENT_NAME
        )
    except Exception:
        _SHOW_EVENT_HANDLE = None


def signal_existing_instance() -> bool:
    """Demande à l'instance déjà lancée de revenir au premier plan."""
    try:
        kernel32 = ctypes.windll.kernel32
        kernel32.OpenEventW.restype = ctypes.c_void_p
        kernel32.OpenEventW.argtypes = [
            ctypes.c_uint32,
            ctypes.c_bool,
            ctypes.c_wchar_p,
        ]
        kernel32.SetEvent.argtypes = [ctypes.c_void_p]
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        handle = kernel32.OpenEventW(0x0002, False, _SHOW_EVENT_NAME)  # MODIFY_STATE
        if not handle:
            return False
        kernel32.SetEvent(handle)
        kernel32.CloseHandle(handle)
        return True
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Point d'entrée
# ---------------------------------------------------------------------------

def _install_excepthook() -> None:
    """Rend les erreurs visibles même sans console (double-clic / pythonw)."""

    def hook(exc_type, exc, tb):
        import traceback

        text = "".join(traceback.format_exception(exc_type, exc, tb))
        print(text)
        try:
            if os.name == "nt":
                ctypes.windll.user32.MessageBoxW(
                    None, text[-1800:], "Nexus Overlay — erreur inattendue", 0x00000010
                )
        except Exception:
            pass

    sys.excepthook = hook


def _launched_from_explorer() -> bool:
    """Indique si le script a été ouvert par un double-clic (Explorateur).

    On remonte au plus deux niveaux pour gérer l'alias Python du Microsoft
    Store, qui interpose parfois un petit lanceur ``python.exe`` entre
    l'Explorateur et le vrai interpréteur.
    """
    try:
        parent = psutil.Process().parent()
        for _ in range(2):
            if parent is None:
                return False
            name = parent.name().lower()
            if name == "explorer.exe":
                return True
            if name.startswith("python"):
                parent = parent.parent()
                continue
            return False
        return False
    except Exception:
        return False


def _find_pythonw() -> Optional[str]:
    try:
        candidate = Path(sys.executable).with_name("pythonw.exe")
        if candidate.is_file():
            return str(candidate)
    except Exception:
        pass
    return shutil.which("pythonw.exe") or shutil.which("pythonw")


def _relaunch_without_console() -> bool:
    """Relance l'application avec ``pythonw`` pour un double-clic sans console.

    La console d'origine se ferme alors immédiatement et l'overlay continue de
    tourner dans un processus GUI : la fermer n'arrête plus les widgets.
    """
    if os.name != "nt" or os.environ.get("NEXUS_RELAUNCHED") == "1":
        return False
    try:
        if not ctypes.windll.kernel32.GetConsoleWindow():
            return False  # déjà lancé sans console (pythonw)
    except Exception:
        pass
    if not _launched_from_explorer():
        return False
    pythonw = _find_pythonw()
    if not pythonw:
        return False
    script = Path(__file__).resolve()
    env = dict(os.environ)
    env["NEXUS_RELAUNCHED"] = "1"
    try:
        subprocess.Popen(
            [pythonw, str(script), *sys.argv[1:]],
            cwd=str(script.parent),
            env=env,
            close_fds=True,
            creationflags=getattr(subprocess, "DETACHED_PROCESS", 0),
        )
        return True
    except Exception:
        return False


def _hide_own_console() -> None:
    """Détache l'application de la console dédiée créée par un double-clic.

    Si la console est partagée avec un terminal existant (lancement depuis
    cmd/PowerShell), elle n'est pas touchée. Sinon ``FreeConsole`` ferme la
    fenêtre — y compris un onglet Windows Terminal — sans arrêter le processus.
    """
    if os.name != "nt":
        return
    try:
        kernel32 = ctypes.windll.kernel32
        hwnd = kernel32.GetConsoleWindow()
        if not hwnd:
            return
        buffer = (ctypes.c_uint * 4)()
        count = kernel32.GetConsoleProcessList(buffer, 4)
        if count != 1:
            return
        kernel32.FreeConsole()
        try:
            devnull = open(os.devnull, "w", encoding="utf-8")
            sys.stdout = devnull
            sys.stderr = devnull
        except Exception:
            pass
    except Exception:
        pass


def main() -> int:
    if sys.platform != "win32":
        print("Nexus Overlay est conçu pour Windows 10/11.")
        return 1

    # Double-clic : on bascule tout de suite sur pythonw (aucune console).
    if _relaunch_without_console():
        return 0

    _install_excepthook()
    _hide_own_console()

    # Une seule instance : un second lancement réaffiche l'overlay existant
    # puis se termine immédiatement, sans boîte de dialogue bloquante.
    if not acquire_single_instance():
        if signal_existing_instance():
            return 0
        app = QApplication(sys.argv)
        app.setStyle("Fusion")
        QMessageBox.information(
            None,
            APP_NAME,
            "Nexus Overlay est déjà en cours d'exécution.\n"
            "Utilisez le raccourci global pour le réafficher.",
        )
        return 0

    create_show_event()

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName("Nexus")
    app.setStyle("Fusion")
    app.setFont(QFont("Segoe UI", 9))
    app.setStyleSheet(STYLESHEET)
    app.setWindowIcon(make_app_icon())
    # Les fenêtres de widgets peuvent être masquées : l'application ne doit pas
    # se fermer quand la barre ou les paramètres disparaissent.
    app.setQuitOnLastWindowClosed(False)

    config = load_config()
    nexus = NexusApp(config)
    app.aboutToQuit.connect(nexus.shutdown)
    nexus.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

