# SPDX-License-Identifier: GPL-3.0-or-later
"""Create GLB-exportable perimeter, arc, radius, diameter, and angle dimensions."""

from __future__ import annotations

import copy
import json
import logging
import math
import uuid

from PySide6.QtCore import QPointF, Qt
try:
    from PySide6.QtCore import QTimer
except Exception:
    QTimer = None
from PySide6.QtGui import (
    QColor,
    QMatrix4x4,
    QPainterPath,
    QPen,
    QVector3D,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QColorDialog,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from core.group import Group
from core.history import Command
from core.layers import DEFAULT_LAYER, active_layer
from core.mesh import Edge, Face, Mesh
from tools.base import Tool, ToolContext

KEY = "special_dimensions_3d"
GUIDE_DATA_KEY = "special_guides"
# Click reach, in screen pixels, for grabbing the start point
# with Drag start point: three times the former 16 pixel reach,
# so the start arrow is far easier to pick. Drag text keeps its
# own separate reach (the text box expanded by 6 pixels).
START_DRAG_HIT_PIXELS = 48.0
# Move selected targets, in panel order: Text only first and
# default, then Whole leader, then Start point only.
MOVE_SELECTED_MODES = (
    ("Text only", "text_only"),
    ("Whole leader", "whole_leader"),
    ("Start point only", "start_point_only"),
)
COLOR = (0.05, 0.38, 0.95)
TAU = math.tau
log = logging.getLogger("ingetrazo.plugins.special_dimensions_3d")

MODE_PERIMETER = "perimeter"
MODE_ARC_LENGTH = "arc-length"
MODE_ARC_RADIUS = "arc-radius"
MODE_CIRCLE_RADIUS = "circle-radius"
MODE_CIRCLE_DIAMETER = "circle-diameter"
MODE_LINE_ANGLE = "line-angle"
MODE_ARC_ANGLE = "arc-angle"

_DEFAULT_PREFIXES = {
    MODE_PERIMETER: "Perimeter: ",
    MODE_ARC_LENGTH: "Arc length: ",
    MODE_ARC_RADIUS: "Radius: ",
    MODE_CIRCLE_RADIUS: "Radius: ",
    MODE_CIRCLE_DIAMETER: "Diameter: ",
    MODE_LINE_ANGLE: "Angle: ",
    MODE_ARC_ANGLE: "Arc angle: ",
}


def _default_dimension_prefix(mode: str) -> str:
    return _DEFAULT_PREFIXES.get(mode, "")


PATTERNS = (
    ("None", "none"), ("Rectangle", "rectangle"),
    ("Rounded rectangle", "rounded_rectangle"), ("Ellipse", "ellipse"),
    ("Open arrow", "open_arrow"), ("Closed arrow", "closed_arrow"),
    ("Open dot", "open_dot"), ("Closed dot", "closed_dot"),
    ("Bracket", "bracket"), ("Brace", "brace"),
    ("Parenthesis", "parenthesis"), ("Bar", "bar"),
)
_PATTERN_VALUES = {value for _label, value in PATTERNS}
FRAME_PATTERNS = {"rectangle", "rounded_rectangle", "ellipse"}
EMBRACE_PATTERNS = {"bracket", "brace", "parenthesis", "bar"}
JUSTIFICATIONS = (
    ("Top left (TL)", "top_left"), ("Top center (TC)", "top_center"),
    ("Top right (TR)", "top_right"), ("Middle left (ML)", "middle_left"),
    ("Middle center (MC)", "middle_center"),
    ("Middle right (MR)", "middle_right"),
    ("Bottom left (BL)", "bottom_left"),
    ("Bottom center (BC)", "bottom_center"),
    ("Bottom right (BR)", "bottom_right"), ("Justify (full)", "justify"),
)
_JUSTIFICATION_VALUES = {value for _label, value in JUSTIFICATIONS}
# Where the final (end) arrow terminates on the text box: the
# eight perimeter anchors, no middle centre. The leader
# continuation ends at the chosen anchor (on the underline
# for the bottom anchors when an underline is drawn); a
# perimeter end arrow backs off from that anchor by the end
# arrow distance. Measured end arrows (radius, arc ends,
# angle ends) stay at their measured extremity.
END_ARROW_POSITIONS = (
    ("Top left", "top_left"), ("Top center", "top_center"),
    ("Top right", "top_right"), ("Middle left", "middle_left"),
    ("Middle right", "middle_right"),
    ("Bottom left", "bottom_left"),
    ("Bottom center", "bottom_center"),
    ("Bottom right", "bottom_right"),
)
_END_ARROW_POSITION_VALUES = {
    value for _label, value in END_ARROW_POSITIONS}
EMBRACE_MODES = (("Start and end (pair)", "pair"), ("Start only", "start_only"))
LEADER_SHAPES = (
    ("Straight", "straight"), ("Sectionable lines", "sectionable_lines"),
    ("Tangential curve", "tangential_curve"),
    # The stored value stays "hidden" so groups and styles saved
    # by earlier versions keep loading; the label names what the
    # option does: no leader (communication) line at all.
    ("No leader lines (arrows only)", "hidden"),
)
_NO_LEADER_ALIASES = {"hidden", "no_leader", "no_leader_line",
                      "no_leader_lines", "none"}
PLANES = (("XY", "xy"), ("XZ", "xz"), ("YZ", "yz"))
_PLANE_VIEWS = {"xy": "top", "xz": "front", "yz": "right"}
_VIEW_PLANES = {"top": "xy", "bottom": "xy", "front": "xz", "back": "xz",
                "right": "yz", "left": "yz", "camera": "xy"}
SAFE_TEXT_FONTS = ("Segoe UI", "Arial", "Calibri", "Tahoma", "Verdana",
                   "DejaVu Sans", "Liberation Sans")
_IGNORED_FONTS = {"", "default", "system default",
                  "the system default font", "ms shell dlg", "ms shell dlg 2"}
DEFAULT_STYLE_NAME = "Default"
STYLE_FILE_FORMAT = "special_dimensions_3d_style"
# Style holds preferences only: never mode, guides, prefix, note,
# text displacement, the dragged start point or the whole-leader
# displacement, so applying one cannot erase a measurement or
# its placement.
_STYLE_KEYS = (
    "include_holes", "angle_style", "decimals", "font", "height",
    "extrusion", "offset", "plane", "view", "color_mode", "color",
    "layer", "show_lines", "show_leader_line", "show_frame",
    "show_unit", "line_width",
    "line_height", "leader_shape", "section_length", "section_gap",
    "curve_bulge", "curve_segments", "start_pattern", "end_pattern",
    "embrace_mode", "arrow_angle", "arrow_length_ratio",
    "symbol_scale", "text_margin",
    "frame_line_width", "frame_fill", "frame_fill_color",
    "frame_fill_clearance", "start_arrow_normal_plane",
    "end_arrow_normal_plane", "end_arrow_text_distance",
    "end_arrow_position",
    "underline_text_box", "text_justification", "close_tolerance",
)


def _finite(value, fallback):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return float(fallback)
    return number if math.isfinite(number) else float(fallback)


def _bounded(value, fallback, low, high):
    return min(max(_finite(value, fallback), low), high)


def _choice(value, values, fallback):
    value = str(value or "").strip().lower().replace("-", "_").replace(" ", "_")
    return value if value in values else fallback


def _clean_rgb(raw, fallback=COLOR):
    """Normalize 0..1, 0..255, #rrggbb or QColor-like RGB."""
    try:
        if raw is None:
            return tuple(fallback)
        if isinstance(raw, str):
            text = raw.strip().lstrip("#")
            if len(text) == 6 and all(c in "0123456789abcdefABCDEF" for c in text):
                return tuple(int(text[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
            raw = [float(part) for part in text.replace(";", ",").split(",")
                   if part.strip()]
        elif all(hasattr(raw, name) for name in ("redF", "greenF", "blueF")):
            raw = (raw.redF(), raw.greenF(), raw.blueF())
        values = [float(channel) for channel in list(raw)[:3]]
        if len(values) != 3 or not all(math.isfinite(v) for v in values):
            return tuple(fallback)
        if any(channel > 1.0 for channel in values):
            values = [channel / 255.0 for channel in values]
        return tuple(max(0.0, min(1.0, channel)) for channel in values)
    except Exception:
        return tuple(fallback)


def _font_candidates(requested):
    name = str(requested or "").strip().strip('"').strip("'").strip()
    candidates = []
    if name.lower() not in _IGNORED_FONTS:
        candidates.append(name)
    for safe in SAFE_TEXT_FONTS:
        if safe.lower() not in {item.lower() for item in candidates}:
            candidates.append(safe)
    return candidates


def _preferred_font(requested):
    return _font_candidates(requested)[0]


def _clean_multiline_text(text):
    lines = str(text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    lines = [line.rstrip() for line in lines]
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    return "\n".join(lines)


def _clean_plane(value, view=None):
    plane = str(value or "").strip().lower()
    return plane if plane in _PLANE_VIEWS else _VIEW_PLANES.get(
        str(view or "").strip().lower(), "xy")


def _default_options():
    return {
        "mode": MODE_PERIMETER, "prefix": _default_dimension_prefix(MODE_PERIMETER),
        "note_text": "", "guide_refs": [], "arc_uid": None,
        "circle_uid": None, "line_uids": [None, None],
        "include_holes": True, "angle_style": "decimal", "decimals": 2,
        "font": SAFE_TEXT_FONTS[0], "height": 0.10, "extrusion": 0.01,
        "offset": 0.15, "text_offset": [0.0, 0.0, 0.0],
        # Dragged start point placement (None = historical
        # origin). Per-dimension like text_offset: never in
        # Style, never reset by Update or Reset text position.
        "start_point": None,
        # Whole-leader displacement (Move selected = Whole
        # leader): text, leader line and start point shift by
        # this vector together. Per-dimension like text_offset:
        # never in Style, never reset by Update, Load selected
        # or Reset text position. Groups saved before this
        # option load as zero, drawing exactly as before.
        "leader_offset": [0.0, 0.0, 0.0],
        "plane": "xy", "view": "top", "color_mode": "custom",
        "color": list(COLOR), "layer": DEFAULT_LAYER, "show_lines": True,
        "show_leader_line": True,
        "show_frame": True, "show_unit": True, "line_width": 0.0025,
        "line_height": 0.0025, "leader_shape": "straight",
        "section_length": 0.30, "section_gap": 0.15, "curve_bulge": 0.18,
        "curve_segments": 24, "start_pattern": "closed_arrow",
        "end_pattern": "closed_arrow", "embrace_mode": "pair",
        "arrow_angle": 18.2, "arrow_length_ratio": 2.5,
        "symbol_scale": 1.0, "text_margin": 0.60,
        "frame_line_width": 0.0025, "frame_fill": False,
        "frame_fill_color": [1.0, 1.0, 1.0], "frame_fill_clearance": 0.30,
        "start_arrow_normal_plane": False, "end_arrow_normal_plane": True,
        "end_arrow_text_distance": 0.0,
        "end_arrow_position": "middle_left",
        "underline_text_box": False,
        "close_tolerance": 0.005,
        "text_justification": "middle_left",
    }


def _clean_options(raw, legacy=False):
    """Validated options; damaged/missing fields get safe defaults.

    ``legacy`` preserves the historical drawing of groups saved
    before patterns and line controls existed (no terminal
    symbols, line width derived from text height).
    """
    raw = raw if isinstance(raw, dict) else {}
    opts = _default_options()
    if legacy:
        opts["start_pattern"] = "none"
        opts["end_pattern"] = "none"
        opts["line_width"] = None
        opts["line_height"] = None
    modes = {MODE_PERIMETER, MODE_ARC_LENGTH, MODE_ARC_RADIUS,
             MODE_CIRCLE_RADIUS, MODE_CIRCLE_DIAMETER, MODE_LINE_ANGLE,
             MODE_ARC_ANGLE}
    mode = str(raw.get("mode") or opts["mode"])
    opts["mode"] = mode if mode in modes else MODE_PERIMETER
    # Prefix keeps its trailing space ("Radius: " + value);
    # only outer blank lines are trimmed.
    prefix_raw = raw.get("prefix", _default_dimension_prefix(opts["mode"]))
    prefix_lines = str(prefix_raw or "").replace(
        "\r\n", "\n").replace("\r", "\n").split("\n")
    while prefix_lines and not prefix_lines[0].strip():
        prefix_lines.pop(0)
    while len(prefix_lines) > 1 and not prefix_lines[-1].strip():
        prefix_lines.pop()
    opts["prefix"] = "\n".join(prefix_lines)
    opts["note_text"] = _clean_multiline_text(raw.get("note_text", ""))
    refs = []
    if isinstance(raw.get("guide_refs"), (list, tuple)):
        for item in raw["guide_refs"]:
            if isinstance(item, (list, tuple)) and len(item) == 2 \
                    and item[0] in {"line", "arc"} and item[1]:
                refs.append([str(item[0]), str(item[1])])
    opts["guide_refs"] = refs
    opts["arc_uid"] = str(raw["arc_uid"]) if raw.get("arc_uid") else None
    opts["circle_uid"] = str(raw["circle_uid"]) if raw.get("circle_uid") else None
    line_uids = raw.get("line_uids") if isinstance(
        raw.get("line_uids"), (list, tuple)) else []
    opts["line_uids"] = [
        str(line_uids[i]) if i < len(line_uids) and line_uids[i] else None
        for i in range(2)]
    for key in ("include_holes", "show_lines", "show_leader_line",
                "show_frame", "show_unit",
                "frame_fill", "start_arrow_normal_plane",
                "end_arrow_normal_plane", "underline_text_box"):
        if key in raw:
            opts[key] = bool(raw[key])
    opts["angle_style"] = _choice(raw.get("angle_style"),
                                  {"decimal", "dms"}, "decimal")
    opts["decimals"] = int(_bounded(raw.get("decimals", 2), 2, 0, 6))
    opts["font"] = _preferred_font(raw.get("font", SAFE_TEXT_FONTS[0]))
    opts["height"] = _bounded(raw.get("height", 0.10), 0.10, 0.001, 10.0)
    opts["extrusion"] = _bounded(raw.get("extrusion", 0.01), 0.01, 0.0, 10.0)
    opts["offset"] = _bounded(raw.get("offset", 0.15), 0.15, -10.0, 10.0)
    for key in ("text_offset", "leader_offset"):
        offset = raw.get(key)
        if isinstance(offset, (list, tuple)) and len(offset) == 3:
            opts[key] = [_bounded(v, 0.0, -1e6, 1e6) for v in offset]
    opts["start_point"] = _clean_start_point(raw.get("start_point"))
    opts["plane"] = _clean_plane(raw.get("plane"), raw.get("view"))
    view = str(raw.get("view") or "").strip().lower()
    opts["view"] = view if view in _VIEW_PLANES else _PLANE_VIEWS[opts["plane"]]
    if "plane" in raw and view != "camera":
        opts["view"] = _PLANE_VIEWS[opts["plane"]]
    opts["color_mode"] = _choice(raw.get("color_mode"),
                                 {"custom", "layer"}, "custom")
    opts["color"] = list(_clean_rgb(raw.get("color", COLOR)))
    opts["layer"] = str(raw.get("layer") or DEFAULT_LAYER)
    for key, fallback, low, high in (
            ("line_width", opts["line_width"], 0.0001, 10.0),
            ("line_height", opts["line_height"], 0.0001, 10.0),
            ("section_length", 0.30, 0.001, 100.0),
            ("section_gap", 0.15, 0.0, 100.0),
            ("curve_bulge", 0.18, -2.0, 2.0),
            ("arrow_angle", 18.2, 1.0, 90.0),
            ("arrow_length_ratio", 2.5, 0.10, 20.0),
            ("symbol_scale", 1.0, 0.01, 100.0),
            ("text_margin", 0.60, 0.0, 100.0),
            ("frame_line_width", 0.0025, 0.0001, 10.0),
            ("frame_fill_clearance", 0.30, 0.0, 100.0),
            ("end_arrow_text_distance", 0.0, 0.0, 100.0),
            ("close_tolerance", 0.005, 0.0, 100.0)):
        if key in raw and raw[key] is not None:
            opts[key] = _bounded(raw[key], fallback or 0.0025, low, high)
    opts["curve_segments"] = int(_bounded(
        raw.get("curve_segments", 24), 24, 2, 512))
    leader_shape = _choice(
        raw.get("leader_shape"),
        {value for _label, value in LEADER_SHAPES} | _NO_LEADER_ALIASES,
        "straight")
    # "No leader lines" and its aliases all mean the stored
    # "hidden" shape: no communication line, arrows only.
    opts["leader_shape"] = "hidden" if leader_shape in _NO_LEADER_ALIASES \
        else leader_shape
    if "show_leader_line" not in raw:
        # Groups/styles saved before the explicit checkbox: the
        # "No leader lines" shape already meant leader off, so
        # the checkbox loads unchecked for them.
        opts["show_leader_line"] = opts["leader_shape"] != "hidden"
    elif opts["show_leader_line"] and opts["leader_shape"] == "hidden":
        # The explicit checkbox wins over the legacy shape:
        # checking "Show leader line" on a dimension saved with
        # "No leader lines" must bring the leader back (as a
        # straight line), never leave a checked box that draws
        # nothing. Choosing "No leader lines" in the panel
        # unchecks the box, so that choice is preserved.
        opts["leader_shape"] = "straight"
    opts["start_pattern"] = _choice(raw.get("start_pattern"),
                                    _PATTERN_VALUES, opts["start_pattern"])
    opts["end_pattern"] = _choice(raw.get("end_pattern"),
                                  _PATTERN_VALUES, opts["end_pattern"])
    opts["embrace_mode"] = _choice(raw.get("embrace_mode"),
                                   {"pair", "start_only"}, "pair")
    opts["frame_fill_color"] = list(_clean_rgb(
        raw.get("frame_fill_color", (1.0, 1.0, 1.0)), (1.0, 1.0, 1.0)))
    justification = str(raw.get("text_justification") or "").strip().lower(
    ).replace("-", "_").replace(" ", "_")
    aliases = {"tl": "top_left", "tc": "top_center", "tr": "top_right",
               "ml": "middle_left", "mc": "middle_center",
               "mr": "middle_right", "bl": "bottom_left",
               "bc": "bottom_center", "br": "bottom_right",
               "full": "justify"}
    justification = aliases.get(justification, justification)
    opts["text_justification"] = justification \
        if justification in _JUSTIFICATION_VALUES else "middle_left"
    position = str(raw.get("end_arrow_position") or "").strip().lower(
    ).replace("-", "_").replace(" ", "_")
    position = {"tl": "top_left", "tc": "top_center",
                "tr": "top_right", "ml": "middle_left",
                "mr": "middle_right", "bl": "bottom_left",
                "bc": "bottom_center", "br": "bottom_right",
                }.get(position, position)
    # Groups and styles saved before this option (and any
    # middle-centre value, which is not an anchor) load as
    # middle left, the historical text-start side.
    opts["end_arrow_position"] = position \
        if position in _END_ARROW_POSITION_VALUES else "middle_left"
    return opts


def _clean_start_point(raw):
    """Dragged start point parameter, or None for the origin.

    Stored per dimension in the group options (like the text
    displacement), never in a Style. ``value`` is a fraction
    along the reference arc, circle or perimeter loop, or, for
    the angle between guides, the distance from the vertex
    along the first guide; ``loop`` picks the perimeter loop.
    Groups saved before this option have no key and load as
    None, drawing exactly as before until dragged.
    """
    if not isinstance(raw, dict) or "value" not in raw:
        return None
    try:
        value = float(raw["value"])
        loop = int(raw.get("loop", 0))
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value):
        return None
    return {"value": max(-1e6, min(1e6, value)),
            "loop": max(0, min(100000, loop))}


def _start_fraction(options, default):
    """(fraction, dragged?) for arc, circle and perimeter modes."""
    param = options.get("start_point")
    if not isinstance(param, dict):
        return default, False
    return max(0.0, min(1.0, float(param["value"]))), True


def _leader_offset(options):
    """Whole-leader displacement vector, zero when absent."""
    raw = options.get("leader_offset") if isinstance(
        options, dict) else None
    if isinstance(raw, (list, tuple)) and len(raw) == 3:
        return QVector3D(*[_bounded(v, 0.0, -1e6, 1e6) for v in raw])
    return QVector3D()


def _style_preferences(raw):
    cleaned = _clean_options(raw if isinstance(raw, dict) else {})
    return {key: copy.deepcopy(cleaned[key]) for key in _STYLE_KEYS}


def _clean_styles(raw):
    styles = {}
    if not isinstance(raw, dict):
        return styles
    for name, prefs in raw.items():
        name = str(name or "").strip()
        if name and name != DEFAULT_STYLE_NAME and isinstance(prefs, dict):
            styles[name] = _style_preferences(prefs)
    return styles


def _style_store(app):
    """Styles of this file only, via its document data."""
    try:
        data = app.document_data({}) or {}
    except Exception:
        return {}, DEFAULT_STYLE_NAME
    entry = data.get(KEY) if isinstance(data, dict) else None
    if not isinstance(entry, dict):
        return {}, DEFAULT_STYLE_NAME
    styles = _clean_styles(entry.get("styles"))
    current = str(entry.get("current_style") or DEFAULT_STYLE_NAME)
    if current != DEFAULT_STYLE_NAME and current not in styles:
        current = DEFAULT_STYLE_NAME
    return styles, current


def _write_style_store(app, styles, current):
    data = app.document_data({}) or {}
    if not isinstance(data, dict):
        raise ValueError("Special-dimension document data is invalid.")
    entry = data.get(KEY)
    if not isinstance(entry, dict):
        entry = {}
    cleaned = _clean_styles(styles)
    if current != DEFAULT_STYLE_NAME and current not in cleaned:
        current = DEFAULT_STYLE_NAME
    entry["styles"] = cleaned
    entry["current_style"] = current
    data[KEY] = entry
    app.set_document_data(data)
    return cleaned, current


def _export_style_payload(styles, current):
    return {"format": STYLE_FILE_FORMAT, "current_style": current,
            "styles": _clean_styles(styles)}


def _parse_imported_styles(data):
    if not isinstance(data, dict):
        raise ValueError("The style file does not contain a style object.")
    raw_styles = data.get("styles")
    if isinstance(raw_styles, dict) and raw_styles:
        styles = _clean_styles(raw_styles)
        if not styles:
            raise ValueError("The style file contains no usable styles.")
        current = str(data.get("current_style") or "")
        if current not in styles:
            current = sorted(styles)[0]
        return styles, current
    prefs = data.get("preferences") if isinstance(
        data.get("preferences"), dict) else data
    if any(key in prefs for key in _STYLE_KEYS):
        name = str(data.get("name") or "Imported").strip() or "Imported"
        if name == DEFAULT_STYLE_NAME:
            name = "Imported"
        return {name: _style_preferences(prefs)}, name
    raise ValueError("The style file contains no usable styles.")



def _unit(vector: QVector3D) -> QVector3D:
    length = vector.length()
    if length <= 1e-12:
        raise ValueError("A zero-length direction cannot define a dimension.")
    return vector / length


def _vector(values) -> QVector3D:
    if not isinstance(values, (tuple, list)) or len(values) != 3:
        raise ValueError("A guide contains invalid coordinates.")
    return QVector3D(float(values[0]), float(values[1]), float(values[2]))


def _point_on_arc(arc: dict, angle: float) -> QVector3D:
    center = _vector(arc["center"])
    u = _unit(_vector(arc["u"]))
    v = _unit(_vector(arc["v"]))
    return center + (u * math.cos(angle) + v * math.sin(angle)) * float(
        arc["radius"]
    )


def _arc_start_end(arc: dict) -> tuple[QVector3D, QVector3D]:
    start = float(arc["a0"])
    return (
        _point_on_arc(arc, start),
        _point_on_arc(arc, start + float(arc["sweep"])),
    )


def _arc_points(arc: dict, reverse: bool = False) -> list[QVector3D]:
    sweep = float(arc["sweep"])
    count = max(16, min(256, int(math.ceil(abs(sweep) / (math.pi / 48.0)))))
    points = [
        _point_on_arc(arc, float(arc["a0"]) + sweep * index / count)
        for index in range(count + 1)
    ]
    return list(reversed(points)) if reverse else points


def _arc_length(arc: dict) -> float:
    return abs(float(arc["sweep"])) * float(arc["radius"])


def _plane_basis(normal: QVector3D) -> tuple[QVector3D, QVector3D, QVector3D]:
    normal = _unit(normal)
    reference = QVector3D(1.0, 0.0, 0.0)
    first = reference - normal * QVector3D.dotProduct(reference, normal)
    if first.length() <= 1e-8:
        reference = QVector3D(0.0, 1.0, 0.0)
        first = reference - normal * QVector3D.dotProduct(reference, normal)
    first = _unit(first)
    second = _unit(QVector3D.crossProduct(normal, first))
    return first, second, normal


def _arc_from_center(
    name: str,
    center: QVector3D,
    normal: QVector3D,
    radius: float,
    start_degrees: float,
    end_degrees: float,
) -> dict:
    if radius <= 1e-9:
        raise ValueError("Arc radius must be greater than zero.")
    first, second, normal = _plane_basis(normal)
    sweep = math.radians(end_degrees - start_degrees)
    if abs(sweep) <= 1e-9:
        sweep = TAU
    if abs(sweep) > TAU + 1e-9:
        raise ValueError("An arc sweep cannot exceed 360 degrees.")
    return {
        "uid": str(uuid.uuid4()),
        "name": name or "Arc",
        "center": [center.x(), center.y(), center.z()],
        "normal": [normal.x(), normal.y(), normal.z()],
        "u": [first.x(), first.y(), first.z()],
        "v": [second.x(), second.y(), second.z()],
        "radius": float(radius),
        "a0": math.radians(start_degrees),
        "sweep": sweep,
    }


def _arc_from_three_points(
    name: str,
    start: QVector3D,
    through: QVector3D,
    end: QVector3D,
) -> dict:
    normal = QVector3D.crossProduct(through - start, end - start)
    first, second, normal = _plane_basis(normal)

    def project(point):
        relative = point - start
        return (
            QVector3D.dotProduct(relative, first),
            QVector3D.dotProduct(relative, second),
        )

    a = (0.0, 0.0)
    b = project(through)
    c = project(end)
    denominator = 2.0 * (
        a[0] * (b[1] - c[1])
        + b[0] * (c[1] - a[1])
        + c[0] * (a[1] - b[1])
    )
    if abs(denominator) <= 1e-12:
        raise ValueError("The three points are collinear and cannot define an arc.")
    a_squared = a[0] ** 2 + a[1] ** 2
    b_squared = b[0] ** 2 + b[1] ** 2
    c_squared = c[0] ** 2 + c[1] ** 2
    center_x = (
        a_squared * (b[1] - c[1])
        + b_squared * (c[1] - a[1])
        + c_squared * (a[1] - b[1])
    ) / denominator
    center_y = (
        a_squared * (c[0] - b[0])
        + b_squared * (a[0] - c[0])
        + c_squared * (b[0] - a[0])
    ) / denominator
    center = start + first * center_x + second * center_y
    radius = (start - center).length()

    def angle_of(point):
        relative = point - center
        return math.atan2(
            QVector3D.dotProduct(relative, second),
            QVector3D.dotProduct(relative, first),
        )

    start_angle = angle_of(start)
    through_angle = (angle_of(through) - start_angle) % TAU
    end_angle = (angle_of(end) - start_angle) % TAU
    sweep = end_angle if through_angle <= end_angle else end_angle - TAU
    if abs(sweep) <= 1e-9:
        raise ValueError("The three points do not define a usable arc.")
    return {
        "uid": str(uuid.uuid4()),
        "name": name or "Arc",
        "center": [center.x(), center.y(), center.z()],
        "normal": [normal.x(), normal.y(), normal.z()],
        "u": [first.x(), first.y(), first.z()],
        "v": [second.x(), second.y(), second.z()],
        "radius": radius,
        "a0": start_angle,
        "sweep": sweep,
    }


def _valid_vector_data(value) -> bool:
    return isinstance(value, (list, tuple)) and len(value) == 3 and all(
        math.isfinite(_finite(item, float("nan"))) for item in value)


def _clean_guide(guide, kind):
    """One usable guide or None; damaged entries never crash."""
    if not isinstance(guide, dict) or not guide.get("uid"):
        return None
    cleaned = dict(guide)
    cleaned["uid"] = str(guide["uid"])
    cleaned["name"] = str(guide.get("name") or kind.title())
    if kind == "line":
        if not (_valid_vector_data(guide.get("a"))
                and _valid_vector_data(guide.get("b"))):
            return None
        cleaned["a"] = [float(v) for v in guide["a"]]
        cleaned["b"] = [float(v) for v in guide["b"]]
        if (_vector(cleaned["b"]) - _vector(cleaned["a"])).length() <= 1e-12:
            return None
        return cleaned
    for key in ("center", "normal", "u", "v"):
        if not _valid_vector_data(guide.get(key)):
            return None
        cleaned[key] = [float(v) for v in guide[key]]
    radius = _finite(guide.get("radius"), 0.0)
    sweep = _finite(guide.get("sweep"), 0.0)
    if radius <= 1e-12 or abs(sweep) <= 1e-12 or abs(sweep) > TAU + 1e-6:
        return None
    cleaned["radius"] = radius
    cleaned["a0"] = _finite(guide.get("a0"), 0.0)
    cleaned["sweep"] = sweep
    return cleaned


def _guide_snapshot(app) -> dict:
    try:
        data = app.document_data({}) or {}
    except Exception:
        data = {}
    guides = data.get(GUIDE_DATA_KEY, {}) if isinstance(data, dict) else {}
    if not isinstance(guides, dict):
        guides = {}
    result = {"arcs": [], "lines": []}
    for kind, key in (("arc", "arcs"), ("line", "lines")):
        entries = guides.get(key, [])
        if isinstance(entries, (list, tuple)):
            for guide in entries:
                cleaned = _clean_guide(guide, kind)
                if cleaned is not None:
                    result[key].append(cleaned)
    return result


def _store_guides(app, state: dict) -> None:
    data = app.document_data({}) or {}
    if not isinstance(data, dict):
        raise ValueError("Special-dimension document data is invalid.")
    data[GUIDE_DATA_KEY] = {
        "arcs": [dict(arc) for arc in state["arcs"]],
        "lines": [dict(line) for line in state["lines"]],
    }
    app.set_document_data(data)


def _guide_endpoint_entries(state, selected=None):
    """(kind, guide, end, point) for every open guide endpoint."""
    entries = []
    for line in state["lines"]:
        if selected and ("line", line["uid"]) not in selected:
            continue
        entries.append(("line", line, "a", _vector(line["a"])))
        entries.append(("line", line, "b", _vector(line["b"])))
    for arc in state["arcs"]:
        if selected and ("arc", arc["uid"]) not in selected:
            continue
        if abs(abs(float(arc["sweep"])) - TAU) <= 1e-6:
            continue  # a full circle has no open endpoint
        start, end = _arc_start_end(arc)
        entries.append(("arc", arc, "start", start))
        entries.append(("arc", arc, "end", end))
    return entries


def _snap_guide_endpoints(state, tolerance, selected=None):
    """Regen: snap near guide endpoints together, in place.

    Endpoints closer than ``tolerance`` (but not already exact)
    form one joint.  When the joint contains an arc endpoint the
    arc is authoritative and line endpoints move exactly onto
    it; line-only joints meet at their centroid and arc-only
    joints turn each arc endpoint toward the centroid, keeping
    centre and radius.  Returns (joints, endpoints, largest gap).
    """
    tolerance = max(0.0, float(tolerance))
    entries = _guide_endpoint_entries(state, selected)
    parent = list(range(len(entries)))

    def find(index):
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    largest_gap = 0.0
    for first in range(len(entries)):
        for second in range(first + 1, len(entries)):
            if entries[first][1] is entries[second][1]:
                continue  # never collapse one guide onto itself
            gap = (entries[first][3] - entries[second][3]).length()
            if gap <= tolerance:
                largest_gap = max(largest_gap, gap)
                root_first, root_second = find(first), find(second)
                if root_first != root_second:
                    parent[root_second] = root_first
    clusters = {}
    for index in range(len(entries)):
        clusters.setdefault(find(index), []).append(index)

    joints = 0
    moved = 0
    for members in clusters.values():
        if len(members) < 2:
            continue
        points = [entries[index][3] for index in members]
        spread = max(
            (points[i] - points[j]).length()
            for i in range(len(points)) for j in range(i + 1, len(points)))
        if spread <= 1e-7:
            continue  # already closed exactly
        arcs = [index for index in members if entries[index][0] == "arc"]
        if len(arcs) == 1:
            target = entries[arcs[0]][3]
        else:
            target = sum(points, QVector3D()) / len(points)
        joints += 1
        for index in members:
            kind, guide, end, point = entries[index]
            if (point - target).length() <= 1e-12:
                continue
            if kind == "line":
                guide[end] = [target.x(), target.y(), target.z()]
                moved += 1
                continue
            # Turn the arc endpoint toward the target, keeping
            # centre, radius and the other endpoint fixed.
            center = _vector(guide["center"])
            relative = target - center
            u = _unit(_vector(guide["u"]))
            v = _unit(_vector(guide["v"]))
            if relative.length() <= 1e-12:
                continue
            angle = math.atan2(QVector3D.dotProduct(relative, v),
                               QVector3D.dotProduct(relative, u))
            current = float(guide["a0"]) + (
                0.0 if end == "start" else float(guide["sweep"]))
            delta = (angle - current + math.pi) % TAU - math.pi
            if abs(delta) <= 1e-12:
                continue
            if end == "start":
                guide["a0"] = float(guide["a0"]) + delta
                guide["sweep"] = float(guide["sweep"]) - delta
            else:
                guide["sweep"] = float(guide["sweep"]) + delta
            moved += 1
    return joints, moved, largest_gap


def _selected_mesh_transform(scene, selected, collection_name: str) \
        -> QMatrix4x4:
    candidates = []
    seen_meshes = set()
    edit_group = getattr(scene, "edit_group", None)
    for mesh in (
        getattr(scene, "loose_mesh", None),
        getattr(scene, "mesh", None),
    ):
        if mesh is getattr(edit_group, "mesh", None):
            continue
        if mesh is not None and id(mesh) not in seen_meshes:
            seen_meshes.add(id(mesh))
            if selected in getattr(mesh, collection_name, ()):
                candidates.append((QMatrix4x4(), mesh))

    def visit(group, parent_matrix):
        matrix = QMatrix4x4(parent_matrix)
        if group.xform is not None:
            matrix = matrix * group.xform
        if selected in getattr(group.mesh, collection_name, ()):
            candidates.append((matrix, group.mesh))
        for child in group.children or ():
            visit(child, matrix)

    for root in scene.groups:
        visit(root, QMatrix4x4())
    if len(candidates) != 1:
        if not candidates:
            raise ValueError("Could not locate the selected geometry in the document.")
        raise ValueError(
            "A selected edge belongs to multiple component placements. "
            "Make the component unique before converting it."
        )
    return candidates[0][0]


def _selected_edge_world_endpoints(scene, selected: Edge) \
        -> tuple[QVector3D, QVector3D]:
    matrix = _selected_mesh_transform(scene, selected, "edges")
    return matrix.map(QVector3D(selected.a)), matrix.map(QVector3D(selected.b))


def _selected_face_world_loops(scene, selected: Face) -> list[list[QVector3D]]:
    matrix = _selected_mesh_transform(scene, selected, "faces")
    loops = [selected.loop, *selected.hole_loops]
    return [
        [matrix.map(QVector3D(vertex.position)) for vertex in loop]
        for loop in loops
        if len(loop) >= 3
    ]


def _point_key(point: QVector3D) -> tuple[float, float, float]:
    return round(point.x(), 5), round(point.y(), 5), round(point.z(), 5)


def _edge_paths(
    segments: list[tuple[QVector3D, QVector3D]],
) -> list[tuple[list[QVector3D], bool]]:
    points = {}
    edges = []
    seen = set()
    for start, end in segments:
        a, b = _point_key(start), _point_key(end)
        if a == b:
            continue
        key = tuple(sorted((a, b)))
        if key in seen:
            continue
        seen.add(key)
        points.setdefault(a, QVector3D(start))
        points.setdefault(b, QVector3D(end))
        edges.append((a, b))
    adjacency = {key: [] for key in points}
    for index, (a, b) in enumerate(edges):
        adjacency[a].append(index)
        adjacency[b].append(index)

    remaining = set(range(len(edges)))
    paths = []
    while remaining:
        edge_index = min(remaining)
        a, b = edges[edge_index]
        if len(adjacency[a]) != 2:
            start = a
        elif len(adjacency[b]) != 2:
            start = b
        else:
            start = a

        chain = [start]
        current = start
        while True:
            candidates = [
                index for index in adjacency[current] if index in remaining
            ]
            if not candidates:
                break
            next_edge = candidates[0]
            remaining.remove(next_edge)
            first, second = edges[next_edge]
            current = second if first == current else first
            chain.append(current)
            if current == start or len(adjacency[current]) != 2:
                break

        closed = len(chain) > 2 and chain[-1] == chain[0]
        if closed:
            chain.pop()
        if len(chain) >= 2:
            paths.append(([points[key] for key in chain], closed))
    return paths


def _wrapped_angle_difference(angle: float) -> float:
    return (angle + math.pi) % TAU - math.pi


def _circle_run_sweep(
    circle: dict,
    points: list[QVector3D],
    run: list[int],
    closed: bool,
) -> float:
    center = _vector(circle["center"])
    u = _unit(_vector(circle["u"]))
    v = _unit(_vector(circle["v"]))
    angles = []
    for index in run:
        direction = points[index] - center
        angles.append(math.atan2(
            QVector3D.dotProduct(direction, v),
            QVector3D.dotProduct(direction, u),
        ))
    sweep = sum(
        _wrapped_angle_difference(second - first)
        for first, second in zip(angles, angles[1:])
    )
    if closed and len(run) == len(points):
        sweep += _wrapped_angle_difference(angles[0] - angles[-1])
    return sweep


def _circular_runs(
    points: list[QVector3D], closed: bool
) -> list[tuple[dict, list[int], float, float]]:
    count = len(points)
    if count < 4:
        return []
    best_by_run = {}
    stride = max(1, math.ceil(count / 512))
    if closed:
        starts = range(0, count, stride)
    else:
        starts = list(range(0, count - 3, stride))
        if starts[-1] != count - 4:
            starts.append(count - 4)
    for start in starts:
        window = (
            [points[(start + offset) % count] for offset in range(4)]
            if closed
            else points[start:start + 4]
        )
        try:
            circle = _arc_from_three_points(
                "Detected arc", window[0], window[1], window[3]
            )
        except ValueError:
            continue
        center = _vector(circle["center"])
        normal = _unit(_vector(circle["normal"]))
        radius = float(circle["radius"])
        tolerance = max(1e-5, radius * 0.005)
        inliers = []
        residuals = []
        for point in points:
            delta = point - center
            plane_error = abs(QVector3D.dotProduct(delta, normal))
            radial_error = abs(delta.length() - radius)
            residual = max(plane_error, radial_error)
            residuals.append(residual)
            inliers.append(residual <= tolerance)

        if closed:
            if all(inliers):
                runs = [list(range(count))]
            else:
                runs = []
                for index in range(count):
                    if not inliers[index] or inliers[(index - 1) % count]:
                        continue
                    run = []
                    current = index
                    while inliers[current]:
                        run.append(current)
                        current = (current + 1) % count
                    runs.append(run)
        else:
            runs = []
            index = 0
            while index < count:
                if not inliers[index]:
                    index += 1
                    continue
                run = []
                while index < count and inliers[index]:
                    run.append(index)
                    index += 1
                runs.append(run)

        for run in runs:
            is_full_loop = closed and len(run) == count
            minimum_points = 8 if is_full_loop else 5
            if len(run) < minimum_points:
                continue
            sweep = _circle_run_sweep(circle, points, run, closed)
            if abs(sweep) < math.radians(8.0):
                continue
            error = sum(residuals[index] for index in run) / len(run)
            key = tuple(run)
            current = best_by_run.get(key)
            if current is None or error < current[2]:
                best_by_run[key] = (circle, run, error, sweep)

    return sorted(
        (
            (circle, run, error, sweep)
            for circle, run, error, sweep in best_by_run.values()
        ),
        key=lambda item: (-len(item[1]), item[2]),
    )


def _guides_from_path(
    points: list[QVector3D],
    closed: bool,
    arc_number: int,
    line_number: int,
) -> tuple[list[dict], list[dict]]:
    arcs = []
    lines = []
    count = len(points)
    if count < 2:
        return arcs, lines
    arc_edges = set()
    runs = _circular_runs(points, closed)
    if runs:
        circle, run, _error, sweep = runs[0]
        start = points[run[0]]
        first_direction = start - _vector(circle["center"])
        u = _unit(_vector(circle["u"]))
        v = _unit(_vector(circle["v"]))
        a0 = math.atan2(
            QVector3D.dotProduct(first_direction, v),
            QVector3D.dotProduct(first_direction, u),
        )
        full_circle = closed and len(run) == count
        if full_circle:
            sweep = math.copysign(TAU, sweep)
        arc = {
            "uid": str(uuid.uuid4()),
            "name": f"Guide Arc {arc_number}",
            "center": list(circle["center"]),
            "normal": list(circle["normal"]),
            "u": list(circle["u"]),
            "v": list(circle["v"]),
            "radius": float(circle["radius"]),
            "a0": a0,
            "sweep": sweep,
        }
        arcs.append(arc)
        pairs = (
            zip(run, run[1:] + ([run[0]] if full_circle else []))
            if full_circle
            else zip(run, run[1:])
        )
        arc_edges.update(
            (first % count, second % count) for first, second in pairs
        )

    edge_count = count if closed else count - 1
    for index in range(edge_count):
        next_index = (index + 1) % count
        if (index, next_index) in arc_edges:
            continue
        start, end = points[index], points[next_index]
        if (end - start).length() <= 1e-9:
            continue
        lines.append({
            "uid": str(uuid.uuid4()),
            "name": f"Guide Line {line_number + len(lines)}",
            "a": [start.x(), start.y(), start.z()],
            "b": [end.x(), end.y(), end.z()],
        })
    return arcs, lines


def _format_length(value: float, decimals: int, show_unit: bool = True) -> str:
    from core import units

    settings = units.model_units()
    unit = settings["length"]
    if unit in {"ft-in", "in-frac", "ft-in-frac"}:
        text = units.format_length(value, unit, decimals, show_unit=show_unit)
    else:
        text = units.format_length(value, unit, decimals, show_unit=show_unit)
    return units.localized(text, settings)


def _format_angle(radians: float, style: str, decimals: int) -> str:
    degrees = abs(math.degrees(radians))
    if style == "decimal":
        return f"{degrees:.{decimals}f}\u00b0"
    total_seconds = round(degrees * 3600.0)
    whole_degrees, remainder = divmod(total_seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{whole_degrees}\u00b0{minutes:02d}\u2032{seconds:02d}\u2033"


def _view_basis(view_name: str, camera) -> tuple[QVector3D, QVector3D, QVector3D]:
    views = {
        "top": (QVector3D(0.0, 0.0, 1.0), QVector3D(0.0, 1.0, 0.0)),
        "front": (QVector3D(0.0, -1.0, 0.0), QVector3D(0.0, 0.0, 1.0)),
        "right": (QVector3D(1.0, 0.0, 0.0), QVector3D(0.0, 0.0, 1.0)),
        "left": (QVector3D(-1.0, 0.0, 0.0), QVector3D(0.0, 0.0, 1.0)),
        "back": (QVector3D(0.0, 1.0, 0.0), QVector3D(0.0, 0.0, 1.0)),
        "bottom": (QVector3D(0.0, 0.0, -1.0), QVector3D(0.0, -1.0, 0.0)),
    }
    if view_name == "camera":
        if camera is None:
            raise ValueError("The viewport camera is not available.")
        normal = -_unit(QVector3D(camera.forward()))
        up = QVector3D(camera.up_vector())
        up -= normal * QVector3D.dotProduct(up, normal)
        up = _unit(up)
    else:
        try:
            normal, up = views[view_name]
        except KeyError as exc:
            raise ValueError(f'Unknown dimension view "{view_name}".') from exc
    return _unit(QVector3D.crossProduct(up, normal)), up, normal


def _set_face_color(face, color) -> None:
    if color is None:
        face.attrs.pop("color", None)
    else:
        face.attrs["color"] = list(color)
    face.attrs["back"] = True


def _add_face(
    mesh: Mesh,
    points,
    color: tuple[float, float, float],
    holes=None,
) -> None:
    _set_face_color(mesh.add_face(points, hole_loops=holes or None), color)


def _add_beam(mesh, start, end, width, color, height=None,
              side_hint=None, normal_hint=None) -> None:
    """Rectangular solid beam; width in plane, height its depth."""
    axis_vector = end - start
    depth = width if height is None else height
    if axis_vector.length() <= 1e-9 or width <= 0.0 or depth <= 0.0:
        return
    axis = _unit(axis_vector)
    side = None
    if side_hint is not None:
        candidate = side_hint - axis * QVector3D.dotProduct(side_hint, axis)
        if candidate.length() > 1e-8:
            side = _unit(candidate)
    if side is None and normal_hint is not None:
        candidate = QVector3D.crossProduct(normal_hint, axis)
        if candidate.length() > 1e-8:
            side = _unit(candidate)
    if side is None:
        reference = QVector3D(0.0, 0.0, 1.0)
        candidate = reference - axis * QVector3D.dotProduct(reference, axis)
        if candidate.length() <= 1e-8:
            reference = QVector3D(0.0, 1.0, 0.0)
            candidate = reference - axis * QVector3D.dotProduct(
                reference, axis)
        side = _unit(candidate)
    normal = _unit(QVector3D.crossProduct(axis, side))
    half_side = side * (width * 0.5)
    half_depth = normal * (depth * 0.5)
    center = (start + end) * 0.5
    half_length = axis_vector * 0.5
    points = [
        center - half_length - half_side - half_depth,
        center + half_length - half_side - half_depth,
        center + half_length + half_side - half_depth,
        center - half_length + half_side - half_depth,
        center - half_length - half_side + half_depth,
        center + half_length - half_side + half_depth,
        center + half_length + half_side + half_depth,
        center - half_length + half_side + half_depth,
    ]
    for loop in ((4, 5, 6, 7), (0, 3, 2, 1), (0, 1, 5, 4),
                 (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)):
        _add_face(mesh, [points[index] for index in loop], color)


def _add_polyline(mesh, points, width, color, closed=False, height=None,
                  side_hint=None, normal_hint=None) -> None:
    pairs = list(zip(points, points[1:]))
    if closed and len(points) > 2:
        pairs.append((points[-1], points[0]))
    for start, end in pairs:
        _add_beam(mesh, start, end, width, color, height,
                  side_hint, normal_hint)


def _add_center_mark(mesh, center, right, up, size, width, color,
                     height=None, normal=None) -> None:
    _add_beam(mesh, center - right * size, center + right * size,
              width, color, height, up, normal)
    _add_beam(mesh, center - up * size, center + up * size,
              width, color, height, right, normal)


def _add_prism(mesh, points, normal, depth, color, holes=None) -> None:
    """Extrude a planar loop along normal, centred on its plane."""
    if len(points) < 3 or depth <= 0.0:
        return
    normal = _unit(normal)
    front = [point + normal * (depth * 0.5) for point in points]
    back = [point - normal * (depth * 0.5) for point in points]
    front_holes = [[point + normal * (depth * 0.5) for point in hole]
                   for hole in (holes or [])]
    back_holes = [[point - normal * (depth * 0.5) for point in hole]
                  for hole in (holes or [])]
    _add_face(mesh, front, color, front_holes or None)
    _add_face(mesh, list(reversed(back)), color,
              [list(reversed(hole)) for hole in back_holes] or None)
    loops = [points] + list(holes or [])
    for loop in loops:
        for start, end in zip(loop, loop[1:] + loop[:1]):
            if (end - start).length() <= 1e-12:
                continue
            _add_face(mesh, [
                start - normal * (depth * 0.5),
                end - normal * (depth * 0.5),
                end + normal * (depth * 0.5),
                start + normal * (depth * 0.5)], color)


def _plane_frame(axis, side_hint, normal):
    normal = _unit(normal)
    projected = axis - normal * QVector3D.dotProduct(axis, normal)
    if projected.length() <= 1e-9:
        projected = side_hint - normal * QVector3D.dotProduct(
            side_hint, normal)
    if projected.length() <= 1e-9:
        for candidate in (QVector3D(1, 0, 0), QVector3D(0, 1, 0),
                          QVector3D(0, 0, 1)):
            projected = candidate - normal * QVector3D.dotProduct(
                candidate, normal)
            if projected.length() > 1e-9:
                break
    axis = _unit(projected)
    side = side_hint - normal * QVector3D.dotProduct(side_hint, normal)
    side -= axis * QVector3D.dotProduct(side, axis)
    if side.length() <= 1e-9:
        side = QVector3D.crossProduct(normal, axis)
    return axis, _unit(side), normal


def _arrow_frame(axis, side_hint, normal, normal_to_plane):
    """Arrow flat in reference plane, or following its segment."""
    if normal_to_plane:
        return _plane_frame(axis, side_hint, normal)
    axis = _unit(axis)
    normal = _unit(normal)
    side = QVector3D.crossProduct(normal, axis)
    if side.length() <= 1e-9:
        side = side_hint - axis * QVector3D.dotProduct(side_hint, axis)
    if side.length() <= 1e-9:
        for candidate in (QVector3D(1, 0, 0), QVector3D(0, 1, 0),
                          QVector3D(0, 0, 1)):
            side = candidate - axis * QVector3D.dotProduct(candidate, axis)
            if side.length() > 1e-9:
                break
    side = _unit(side)
    return axis, side, _unit(QVector3D.crossProduct(axis, side))


def _sectionable_segments(points, section_length=0.30, section_gap=0.15):
    """Solid sections separated by gaps, measured along path."""
    section_length = max(0.001, float(section_length))
    section_gap = max(0.0, float(section_gap))
    segments = []
    remaining = section_length
    skipping = 0.0
    for start, end in zip(points, points[1:]):
        total = (end - start).length()
        if total <= 1e-12:
            continue
        direction = (end - start) / total
        position = 0.0
        while position < total - 1e-12:
            if skipping > 0.0:
                step = min(skipping, total - position)
                position += step
                skipping -= step
                if skipping <= 1e-12:
                    remaining = section_length
                continue
            step = min(remaining, total - position)
            segments.append((start + direction * position,
                             start + direction * (position + step)))
            position += step
            remaining -= step
            if remaining <= 1e-12:
                skipping = section_gap
                if skipping <= 1e-12:
                    remaining = section_length
    return segments


def _tangential_curve_points(start, end, bulge=0.18, segments=24,
                             normal=None, up=None):
    """Cubic curve tangent to chord ends, visibly bowed in plane."""
    chord = end - start
    length = chord.length()
    if length <= 1e-12:
        return [QVector3D(start), QVector3D(end)]
    axis = chord / length
    if normal is not None:
        side = QVector3D.crossProduct(_unit(normal), axis)
    else:
        side = QVector3D()
    if side.length() <= 1e-9 and up is not None:
        side = up - axis * QVector3D.dotProduct(up, axis)
    if side.length() <= 1e-9:
        side = QVector3D.crossProduct(QVector3D(0, 0, 1), axis)
    if side.length() <= 1e-9:
        side = QVector3D.crossProduct(QVector3D(0, 1, 0), axis)
    side = _unit(side)
    offset = side * (float(bulge) * length)
    control1 = start + axis * (length / 3.0) + offset
    control2 = end - axis * (length / 3.0) + offset
    count = max(2, int(segments))
    points = []
    for index in range(count + 1):
        t = index / count
        points.append(
            start * ((1 - t) ** 3) + control1 * (3 * (1 - t) ** 2 * t)
            + control2 * (3 * (1 - t) * t ** 2) + end * (t ** 3))
    return points


def _leader_draw_points(start, end, options, normal=None, up=None):
    shape = options.get("leader_shape", "straight")
    if shape == "hidden":
        return []
    if shape == "tangential_curve":
        return _tangential_curve_points(
            start, end, options.get("curve_bulge", 0.18),
            options.get("curve_segments", 24), normal, up)
    return [QVector3D(start), QVector3D(end)]


def _add_leader_line(mesh, start, end, options, color, width, depth,
                     right, up, normal):
    # Single leader call site for every mode (perimeter, arc
    # length, radius, diameter, line angle, arc sweep): the
    # "hidden" shape ("No leader lines") draws no communication
    # line and no underline continuation in any of them, while
    # text, underline, dimension geometry and terminal arrows
    # are drawn by their own code and remain.
    shape = options.get("leader_shape", "straight")
    if shape == "hidden" or not options.get("show_leader_line", True):
        # Only the communication line goes: dimension geometry
        # (angle arc included), terminal arrows, text and
        # underline are drawn elsewhere and remain.
        return []
    points = _leader_draw_points(start, end, options, normal, up)
    if shape == "sectionable_lines":
        segments = _sectionable_segments(
            points, options.get("section_length", 0.30),
            options.get("section_gap", 0.15))
        # The continuation must terminate at the leader target
        # (the underline when present), even if the section/gap
        # rhythm would otherwise leave its last gap at the end.
        total = (end - start).length()
        if total > 1e-12 and (
                not segments
                or (segments[-1][1] - end).length() > 1e-9):
            direction = (end - start) / total
            final_length = min(
                max(0.001, float(options.get("section_length", 0.30))),
                total)
            segments.append((end - direction * final_length, end))
        for seg_start, seg_end in segments:
            _add_beam(mesh, seg_start, seg_end, width, color, depth,
                      up, normal)
    else:
        _add_polyline(mesh, points, width, color, False, depth, up, normal)
    return points


def _brace_points(height, width, sign=1.0, samples=80):
    """Smooth sampled brace, tips toward text, point outward.

    The opening follows a power curve from the central point
    to each tip, so there are no polyline corners.
    """
    points = []
    for index in range(samples + 1):
        y = 0.5 - index / samples
        x = 0.02 + 0.76 * (abs(2.0 * y) ** 1.5)
        points.append((sign * x * width, y * height))
    return points


def _embrace_glyph_points(pattern, height, width, sign=1.0):
    """Opening glyph outline points (x toward text when sign=1)."""
    if pattern == "brace":
        return _brace_points(height, width, sign)
    if pattern == "parenthesis":
        return [(sign * width * (0.15 + 0.70 * math.sin(math.pi * t)),
                 height * (0.5 - t)) for t in
                (index / 40.0 for index in range(41))]
    if pattern == "bracket":
        return [(sign * width * 0.85, height * 0.5),
                (sign * width * 0.15, height * 0.5),
                (sign * width * 0.15, -height * 0.5),
                (sign * width * 0.85, -height * 0.5)]
    return [(sign * width * 0.5, height * 0.5),
            (sign * width * 0.5, -height * 0.5)]  # bar


def _symbol_layout(pattern, text_width, text_height, margin_ratio=0.60,
                   symbol_scale=1.0, fill_clearance=0.30):
    margin = max(margin_ratio, fill_clearance) * text_height
    scale = max(0.01, float(symbol_scale))
    if pattern in FRAME_PATTERNS:
        box_height = (text_height + 2 * margin) * scale
        box_width = (text_width + 2 * margin) * scale
        if pattern == "ellipse":
            # Widen so text corners stay inside the ellipse.
            ratio = min(0.95, text_height / max(box_height, 1e-9))
            chord = math.sqrt(max(0.05, 1.0 - ratio * ratio))
            box_width = max(box_width, (text_width + 2 * margin) / chord)
            box_width = max(box_width, 1.4 * text_width)
        return {"box_width": box_width, "box_height": box_height,
                "glyph_width": 0.0, "margin": margin}
    if pattern in EMBRACE_PATTERNS:
        glyph_width = (0.28 if pattern in {"bracket", "bar"} else 0.42) \
            * text_height * scale
        box_height = (text_height + 2 * margin) * scale
        return {"box_width": text_width + 2 * (glyph_width + margin * 0.5),
                "box_height": box_height, "glyph_width": glyph_width,
                "margin": margin}
    return {"box_width": text_width, "box_height": text_height,
            "glyph_width": 0.0, "margin": margin}


def _frame_loop(center, reading, side, width, height, pattern):
    if pattern == "rectangle":
        coords = [(-0.5, -0.5), (0.5, -0.5), (0.5, 0.5), (-0.5, 0.5)]
    elif pattern == "rounded_rectangle":
        radius = min(width, height) * 0.30
        coords = []
        for cx, cy, start in ((0.5, 0.5, 0), (-0.5, 0.5, 90),
                              (-0.5, -0.5, 180), (0.5, -0.5, 270)):
            center_x = cx * width - math.copysign(radius, cx)
            center_y = cy * height - math.copysign(radius, cy)
            for index in range(9):
                angle = math.radians(start + index * 90.0 / 8.0)
                coords.append(((center_x + radius * math.cos(angle)) / width,
                               (center_y + radius * math.sin(angle)) / height))
    else:  # ellipse
        coords = [(0.5 * math.cos(2 * math.pi * i / 48.0),
                   0.5 * math.sin(2 * math.pi * i / 48.0))
                  for i in range(48)]
    return [center + reading * (x * width) + side * (y * height)
            for x, y in coords]


def _add_pattern(mesh, tip, inward, side_hint, normal, pattern, text_height,
                 color, depth, options, normal_to_plane=True):
    """Terminal symbol with tip at tip, opening along inward."""
    if pattern == "none" or text_height <= 0:
        return 0.0
    scale = options.get("symbol_scale", 1.0)
    axis, side, symbol_normal = _arrow_frame(
        inward, side_hint, normal, normal_to_plane)
    if pattern in {"open_arrow", "closed_arrow"}:
        length = (max(0.10, float(options.get(
            "arrow_length_ratio", 2.5))) * text_height * scale)
        base_width = 2.0 * length * math.tan(
            math.radians(options.get("arrow_angle", 18.2) * 0.5))
        base_center = tip + axis * length
        left = base_center + side * (base_width * 0.5)
        right = base_center - side * (base_width * 0.5)
        if pattern == "closed_arrow":
            _add_prism(mesh, [tip, left, right], symbol_normal,
                       max(depth, text_height * 0.05), color)
        else:
            width = max(options.get("frame_line_width", 0.0025),
                        text_height * 0.025)
            _add_beam(mesh, tip, left, width, color, depth, side,
                      symbol_normal)
            _add_beam(mesh, tip, right, width, color, depth, side,
                      symbol_normal)
        return length
    if pattern in {"open_dot", "closed_dot"}:
        radius = 0.30 * text_height * scale
        loop = [tip + axis * (radius * math.cos(2 * math.pi * i / 32.0))
                + side * (radius * math.sin(2 * math.pi * i / 32.0))
                for i in range(32)]
        if pattern == "closed_dot":
            _add_prism(mesh, loop, symbol_normal,
                       max(depth, text_height * 0.05), color)
        else:
            _add_polyline(mesh, loop, max(
                options.get("frame_line_width", 0.0025),
                text_height * 0.025), color, True, depth, side,
                symbol_normal)
        return radius * 2.0
    # Frame/embrace as a standalone terminal symbol, centred at tip.
    layout = _symbol_layout(pattern, text_height, text_height,
                            options.get("text_margin", 0.60), scale,
                            options.get("frame_fill_clearance", 0.30))
    _add_text_symbol(mesh, tip, axis, side, symbol_normal, pattern,
                     layout, text_height, color, depth, options,
                     text_width=text_height)
    return layout["box_width"]


def _add_text_symbol(mesh, center, reading, side, normal, pattern, layout,
                     text_height, color, depth, options, text_width=0.0):
    """Frame or embrace around a text block centred at center.

    Fill is clipped by the pattern and reaches its extremes.
    """
    width = layout["box_width"]
    height = layout["box_height"]
    frame_width = max(0.0001, options.get("frame_line_width", 0.0025))
    fill_color = None
    if options.get("frame_fill"):
        fill_color = _clean_rgb(options.get("frame_fill_color",
                                            (1.0, 1.0, 1.0)),
                                (1.0, 1.0, 1.0))
    fill_depth = max(0.0005, depth * 0.6)
    if pattern in FRAME_PATTERNS:
        outer = _frame_loop(center, reading, side, width, height, pattern)
        inner_width = max(0.001, width - 2 * frame_width)
        inner_height = max(0.001, height - 2 * frame_width)
        inner = _frame_loop(center, reading, side, inner_width,
                            inner_height, pattern)
        if fill_color is not None:
            _add_prism(mesh, inner, normal, fill_depth, fill_color)
        _add_prism(mesh, outer, normal, depth, color, holes=[inner])
        return
    if pattern not in EMBRACE_PATTERNS:
        return
    glyph_width = layout["glyph_width"]
    margin = layout["margin"]
    start_only = options.get("embrace_mode") == "start_only"
    # Opening glyph left of text; closing mirrored right (pair).
    left_x = -(text_width * 0.5 + margin * 0.5 + glyph_width)
    right_x = text_width * 0.5 + margin * 0.5
    if start_only:
        # Block ends after text plus clearance.
        right_edge = text_width * 0.5 + max(
            margin * 0.5,
            options.get("frame_fill_clearance", 0.30) * text_height)
    else:
        right_edge = right_x + glyph_width
    if fill_color is not None:
        opening = _embrace_glyph_points(pattern, height, glyph_width, 1.0)
        loop = [center + reading * (left_x + x) + side * y
                for x, y in opening]
        if start_only:
            loop.append(center + reading * right_edge
                        + side * (-height * 0.5))
            loop.append(center + reading * right_edge
                        + side * (height * 0.5))
        else:
            closing = _embrace_glyph_points(
                pattern, height, glyph_width, -1.0)
            # Closing glyph from bottom to top on the right.
            loop.extend(center + reading * (right_x + glyph_width + x)
                        + side * y for x, y in reversed(closing))
        _add_prism(mesh, loop, normal, fill_depth, fill_color)
    for glyph_x, sign in ((left_x, 1.0),) if start_only else (
            (left_x, 1.0), (right_x + glyph_width, -1.0)):
        points = [center + reading * (glyph_x + x) + side * y
                  for x, y in _embrace_glyph_points(
                      pattern, height, glyph_width, sign)]
        _add_polyline(mesh, points, frame_width, color, False, depth,
                      side, normal)


def _text_box_bounds(pattern, layout, text_width, block_height, options,
                     text_height):
    """Text-box bounds relative to the text centre.

    Returns (left, right, bottom, top), including an underline
    below the box when that option is on. Frame and embrace
    patterns use their real extremes; start-only embraces end
    after the text instead of at the mirrored closing glyph.
    """
    if pattern in FRAME_PATTERNS:
        left = -layout["box_width"] * 0.5
        right = layout["box_width"] * 0.5
        bottom = -layout["box_height"] * 0.5
        top = layout["box_height"] * 0.5
    elif pattern in EMBRACE_PATTERNS:
        glyph_width = layout["glyph_width"]
        margin = layout["margin"]
        left = -(text_width * 0.5 + margin * 0.5 + glyph_width)
        if options.get("embrace_mode") == "start_only":
            right = text_width * 0.5 + max(
                margin * 0.5,
                options.get("frame_fill_clearance", 0.30) * text_height)
        else:
            right = text_width * 0.5 + margin * 0.5 + glyph_width
        bottom = -layout["box_height"] * 0.5
        top = layout["box_height"] * 0.5
    else:
        left = -text_width * 0.5
        right = text_width * 0.5
        bottom = -block_height * 0.5
        top = block_height * 0.5
    if options.get("underline_text_box"):
        _gap, thickness = _underline_metrics(options, text_height)
        bottom -= _gap + thickness
    return left, right, bottom, top


def _underline_metrics(options, text_height):
    thickness = max(0.0001, options.get("frame_line_width", 0.0025),
                    text_height * 0.025)
    gap = max(thickness, text_height * 0.08)
    return gap, thickness


def _add_text_box_underline(mesh, center, reading, side, normal, pattern,
                            layout, text_width, block_height, options,
                            text_height, color, depth):
    """Solid underline spanning the full text box, below it."""
    if not options.get("underline_text_box"):
        return None
    left, right, bottom, _top = _text_box_bounds(
        pattern, layout, text_width, block_height,
        {**options, "underline_text_box": False}, text_height)
    gap, thickness = _underline_metrics(options, text_height)
    underline_y = bottom - gap - thickness * 0.5
    start = center + reading * left + side * underline_y
    end = center + reading * right + side * underline_y
    _add_beam(mesh, start, end, thickness, color, depth, side, normal)
    return start, end


def _underline_segment(center, reading, side, pattern, layout,
                       text_width, block_height, options, text_height):
    """Underline centre-line segment, or None when it is off."""
    if not options.get("underline_text_box"):
        return None
    left, right, bottom, _top = _text_box_bounds(
        pattern, layout, text_width, block_height,
        {**options, "underline_text_box": False}, text_height)
    gap, thickness = _underline_metrics(options, text_height)
    underline_y = bottom - gap - thickness * 0.5
    return (center + reading * left + side * underline_y,
            center + reading * right + side * underline_y)


def _end_arrow_anchor_point(position, center, reading, side, bounds,
                            underline_segment=None):
    """Chosen end-arrow anchor point on the text box.

    ``bounds`` is (left, right, bottom, top) relative to the
    text centre, without the underline extension, so frame
    and embrace extremes are honoured. With an underline the
    bottom anchors sit on the underline centre line itself
    (its left end, centre or right end), never below it.
    """
    left, right, bottom, top = bounds
    vertical, horizontal = _justification_parts(
        position if position in _END_ARROW_POSITION_VALUES
        else "middle_left")
    x = (left if horizontal < 0 else
         right if horizontal > 0 else (left + right) * 0.5)
    y = top if vertical > 0 else bottom if vertical < 0 else \
        (bottom + top) * 0.5
    if underline_segment is not None and vertical < 0:
        start, end = underline_segment
        if horizontal < 0:
            return QVector3D(start)
        if horizontal > 0:
            return QVector3D(end)
        return (start + end) * 0.5
    return center + reading * x + side * y


def _segment_crossing(first_start, first_end, second_start, second_end,
                      reading, side):
    """Crossing point of two segments in the reading/side plane.

    Returns None when they do not cross (parallel included);
    touching at an endpoint of the second segment counts.
    """
    def coords(point):
        return (QVector3D.dotProduct(point, reading),
                QVector3D.dotProduct(point, side))

    ax, ay = coords(first_start)
    bx, by = coords(first_end)
    cx, cy = coords(second_start)
    dx, dy = coords(second_end)
    vx, vy = bx - ax, by - ay
    wx, wy = dx - cx, dy - cy
    determinant = vx * (-wy) - vy * (-wx)
    if abs(determinant) <= 1e-12:
        return None
    # a + t*v = c + u*w  (Cramer), t along the first segment.
    t = ((cx - ax) * (-wy) - (cy - ay) * (-wx)) / determinant
    u = (vx * (cy - ay) - vy * (cx - ax)) / determinant
    if 0.0 < t < 1.0 and 0.0 <= u <= 1.0:
        # The point on the second segment itself, so a leader
        # terminating at an underline crossing ends on the
        # underline solid, not beside it along its own line.
        return second_start + (second_end - second_start) * u
    return None


def _leader_text_target(anchor, center, reading, side, bounds,
                        underline_segment, position="middle_left"):
    """Where the leader continuation terminates at the text.

    That is the chosen end-arrow anchor on the text box
    (bottom anchors on the underline itself when one is
    drawn). A leader that would cross the underline to reach
    a top or middle anchor terminates at the crossing, so
    the continuation never runs past the underline into the
    text; approached from the other side it reaches the
    anchor itself.
    """
    target = _end_arrow_anchor_point(
        position, center, reading, side, bounds, underline_segment)
    if underline_segment is not None:
        crossing = _segment_crossing(
            anchor, target, underline_segment[0], underline_segment[1],
            reading, side)
        if crossing is not None:
            return crossing
    return target


def _perimeter_dot_center(center, reading, side, bounds, block_height,
                          text_height, options):
    """Centre of an open/closed dot end pattern at the text.

    A dot reads as the start of ordinary text, not as an
    arrowhead: the text starts just to its right (the end
    arrow distance is the exact gap from the dot edge to the
    text box), and the middle of the first line is level
    with the dot centre, so the dot strikes before half the
    first-line letter height and the top-left of the block
    never falls below the dot, however many lines follow or
    however diagonal the leader approach is. This criterion
    governs the dot in place of the end-arrow anchor, as the
    same criterion governs it against text justification.
    """
    left = bounds[0]
    radius = 0.30 * text_height * options.get("symbol_scale", 1.0)
    gap = options.get("end_arrow_text_distance", 0.0)
    first_line_center = block_height * 0.5 - text_height * 0.5
    return (center + reading * (left - radius - gap)
            + side * first_line_center)


def _build_text_mesh(text, height, extrusion, font_family):
    from core.text3d import build_text_mesh

    errors = []
    for family in _font_candidates(font_family):
        try:
            text_mesh = build_text_mesh(
                text, font_family=family, height=height,
                thickness=extrusion, bold=True)
        except Exception as exc:
            errors.append(str(exc))
            continue
        if getattr(text_mesh, "vertices", None):
            return text_mesh, family
        errors.append(family)
    raise ValueError(
        "No usable font produced 3D text geometry (tried "
        + ", ".join(_font_candidates(font_family)) + ").")


def _text_mesh_width(text_mesh):
    xs = [vertex.position.x() for vertex in text_mesh.vertices]
    return (max(xs) - min(xs), (min(xs) + max(xs)) * 0.5) if xs else (0.0, 0.0)


def _add_text_mesh(mesh, text_mesh, center, right, up, normal, color,
                   x_shift=0.0):
    width, midpoint = _text_mesh_width(text_mesh)
    depth_axis = -normal
    for face in text_mesh.faces:
        outer = [center + right * (point.x() - midpoint + x_shift)
                 + depth_axis * point.y() + up * point.z()
                 for point in face.vertices]
        holes = [[center + right * (point.x() - midpoint + x_shift)
                  + depth_axis * point.y() + up * point.z()
                  for point in hole] for hole in face.holes]
        _add_face(mesh, outer, color, holes)
    return width


def _measure_text_block(lines, height, extrusion, font_family):
    measured = []
    for line in lines:
        if line.strip():
            text_mesh, _family = _build_text_mesh(
                line, height, extrusion, font_family)
            width, _mid = _text_mesh_width(text_mesh)
        else:
            text_mesh, width = None, 0.0
        measured.append((line, text_mesh, width))
    block_width = max((width for _line, _mesh, width in measured),
                      default=0.0)
    block_height = height * 1.25 * max(1, len(lines)) - height * 0.25
    return measured, block_width, block_height


def _justification_parts(value):
    if value == "justify":
        return 0, -1
    vertical_name, horizontal_name = value.split("_", 1)
    return ({"top": 1, "middle": 0, "bottom": -1}[vertical_name],
            {"left": -1, "center": 0, "right": 1}[horizontal_name])


def _text_block_actual_center(center, right, up, block_width,
                              block_height, justification):
    vertical, horizontal = _justification_parts(justification)
    return center \
        + right * (-(horizontal + 1) * block_width * 0.5) \
        - up * (vertical * block_height * 0.5)


def _add_text_block(mesh, measured, center, right, up, normal, height,
                    extrusion, font_family, color, justification):
    """Multiline block; returns (width, block_height, actual_center)."""
    block_width = max((width for _l, _m, width in measured), default=0.0)
    line_step = height * 1.25
    block_height = line_step * max(1, len(measured)) - height * 0.25
    _vertical, horizontal = _justification_parts(justification)
    # Anchor keeps the chosen attachment point fixed; the
    # historical middle-left drawing is the unshifted centre.
    actual_center = _text_block_actual_center(
        center, right, up, block_width, block_height, justification)
    top_y = block_height * 0.5 - height * 0.5
    for index, (line, text_mesh, width) in enumerate(measured):
        if text_mesh is None:
            continue
        line_center = actual_center + up * (top_y - index * line_step)
        if justification == "justify" and index < len(measured) - 1 \
                and len(line.split()) > 1 and width < block_width:
            # Stretch by distributing extra space between words.
            words = line.split()
            word_meshes = []
            total = 0.0
            for word in words:
                word_mesh, _f = _build_text_mesh(
                    word, height, extrusion, font_family)
                word_width, _m = _text_mesh_width(word_mesh)
                word_meshes.append((word_mesh, word_width))
                total += word_width
            gap = (block_width - total) / max(1, len(words) - 1)
            cursor = -block_width * 0.5
            for word_mesh, word_width in word_meshes:
                _add_text_mesh(mesh, word_mesh, line_center, right, up,
                               normal, color,
                               x_shift=cursor + word_width * 0.5)
                cursor += word_width + gap
            continue
        if horizontal == -1 or justification == "justify":
            shift = -block_width * 0.5 + width * 0.5
        elif horizontal == 1:
            shift = block_width * 0.5 - width * 0.5
        else:
            shift = 0.0
        _add_text_mesh(mesh, text_mesh, line_center, right, up, normal,
                       color, x_shift=shift)
    return block_width, block_height, actual_center


def _add_text(mesh, text, center, right, up, normal, height, extrusion,
              font_family, color) -> float:
    lines = _clean_multiline_text(text).split("\n") or [""]
    measured, _w, _h = _measure_text_block(
        lines, height, extrusion, font_family)
    width, _bh, _center = _add_text_block(
        mesh, measured, center, right, up, normal, height, extrusion,
        font_family, color, "middle_left")
    return width



def _node_for(point: QVector3D, nodes: list[QVector3D], tolerance: float) -> int:
    for index, node in enumerate(nodes):
        if (point - node).length() <= tolerance:
            return index
    nodes.append(QVector3D(point))
    return len(nodes) - 1


def _loop_area_and_plane(points: list[QVector3D]) -> dict:
    center = sum(points, QVector3D()) / len(points)
    normal = QVector3D()
    for first, second in zip(points, points[1:] + points[:1]):
        normal.setX(normal.x() + (first.y() - second.y()) * (first.z() + second.z()))
        normal.setY(normal.y() + (first.z() - second.z()) * (first.x() + second.x()))
        normal.setZ(normal.z() + (first.x() - second.x()) * (first.y() + second.y()))
    normal = _unit(normal)
    axis = points[0] - center
    axis -= normal * QVector3D.dotProduct(axis, normal)
    if axis.length() <= 1e-8:
        axis = QVector3D.crossProduct(normal, QVector3D(0.0, 0.0, 1.0))
        if axis.length() <= 1e-8:
            axis = QVector3D.crossProduct(normal, QVector3D(0.0, 1.0, 0.0))
    axis = _unit(axis)
    second_axis = _unit(QVector3D.crossProduct(normal, axis))
    projected = [
        (
            QVector3D.dotProduct(point - center, axis),
            QVector3D.dotProduct(point - center, second_axis),
        )
        for point in points
    ]
    signed_area = sum(
        a[0] * b[1] - b[0] * a[1]
        for a, b in zip(projected, projected[1:] + projected[:1])
    ) * 0.5
    return {
        "center": center,
        "normal": normal,
        "axis": axis,
        "second_axis": second_axis,
        "projected": projected,
        "area": abs(signed_area),
    }


def _point_in_polygon(point, polygon) -> bool:
    x, y = point
    inside = False
    previous = polygon[-1]
    for current in polygon:
        x1, y1 = current
        x2, y2 = previous
        if (y1 > y) != (y2 > y):
            crossing = (x2 - x1) * (y - y1) / (y2 - y1) + x1
            if x < crossing:
                inside = not inside
        previous = current
    return inside


def _selected_perimeter_loops(
    lines: list[dict], arcs: list[dict], include_holes: bool,
    close_tolerance: float = 0.005
) -> list[dict]:
    primitives = []
    all_points = []
    for line in lines:
        start, end = _vector(line["a"]), _vector(line["b"])
        primitives.append({
            "kind": "line",
            "data": line,
            "start": start,
            "end": end,
            "length": (end - start).length(),
        })
        all_points.extend((start, end))
    for arc in arcs:
        start, end = _arc_start_end(arc)
        if abs(abs(float(arc["sweep"])) - TAU) <= 1e-6:
            points = _arc_points(arc)[:-1]
            primitives.append({
                "kind": "closed-arc",
                "data": arc,
                "points": points,
                "length": _arc_length(arc),
            })
        else:
            primitives.append({
                "kind": "arc",
                "data": arc,
                "start": start,
                "end": end,
                "length": _arc_length(arc),
            })
        all_points.extend(_arc_points(arc))
    if not primitives:
        raise ValueError("Add or convert guide lines and arcs first.")

    scale = max((point.length() for point in all_points), default=1.0)
    # Endpoints within the close tolerance are one joint, so a
    # perimeter whose guides miss each other by a hair (for
    # example an arc start 0.0013 from a line end) still closes;
    # Regen / close guides snaps the stored guides themselves.
    tolerance = max(scale * 1e-7, 1e-6, float(close_tolerance or 0.0))
    nodes: list[QVector3D] = []
    adjacency: dict[int, list[int]] = {}
    graph_edges = []
    loops = []
    for primitive in primitives:
        if primitive["kind"] == "closed-arc":
            points = primitive["points"]
            loops.append({
                "points": points,
                "length": primitive["length"],
                "uids": [primitive["data"]["uid"]],
            })
            continue
        first = _node_for(primitive["start"], nodes, tolerance)
        second = _node_for(primitive["end"], nodes, tolerance)
        edge_index = len(graph_edges)
        graph_edges.append((first, second, primitive))
        adjacency.setdefault(first, []).append(edge_index)
        adjacency.setdefault(second, []).append(edge_index)

    unseen = set(range(len(graph_edges)))
    while unseen:
        seed = next(iter(unseen))
        component = set()
        stack = [seed]
        while stack:
            edge_index = stack.pop()
            if edge_index in component:
                continue
            component.add(edge_index)
            first, second, _primitive = graph_edges[edge_index]
            for node in (first, second):
                stack.extend(adjacency[node])
        unseen -= component
        component_nodes = {
            node
            for edge_index in component
            for node in graph_edges[edge_index][:2]
        }
        open_nodes = [
            node for node in component_nodes
            if sum(edge in component for edge in adjacency[node]) != 2
        ]
        if open_nodes:
            nearest = []
            for node in open_nodes:
                gaps = [
                    (nodes[node] - nodes[other]).length()
                    for other in component_nodes if other != node
                ]
                if gaps:
                    nearest.append(min(gaps))
            detail = ""
            if nearest:
                detail = (
                    f" Nearest open gap is {min(nearest):.5f}; increase "
                    "Close tolerance or use Regen / close guides."
                )
            raise ValueError(
                "Perimeter guides must form closed loops: every endpoint must "
                "connect to exactly two selected guides." + detail
            )

        remaining = set(component)
        while remaining:
            first_edge = next(iter(remaining))
            start_node = graph_edges[first_edge][0]
            current_node = start_node
            ordered_points = []
            used = []
            while True:
                choices = [
                    edge for edge in adjacency[current_node]
                    if edge in remaining
                ]
                if not choices:
                    raise ValueError("A selected guide loop is not closed.")
                edge_index = choices[0]
                remaining.remove(edge_index)
                used.append(edge_index)
                node_a, node_b, primitive = graph_edges[edge_index]
                reverse = current_node == node_b
                if primitive["kind"] == "line":
                    segment = [primitive["end"], primitive["start"]] \
                        if reverse else [primitive["start"], primitive["end"]]
                else:
                    segment = _arc_points(primitive["data"], reverse=reverse)
                if ordered_points:
                    ordered_points.extend(segment[1:])
                else:
                    ordered_points.extend(segment)
                current_node = node_a if reverse else node_b
                if current_node == start_node:
                    break
            if len(ordered_points) > 1 and (
                ordered_points[-1] - ordered_points[0]
            ).length() <= tolerance:
                ordered_points.pop()
            loops.append({
                "points": ordered_points,
                "length": sum(graph_edges[index][2]["length"] for index in used),
                "uids": [
                    graph_edges[index][2]["data"]["uid"] for index in used
                ],
            })

    if include_holes:
        return loops
    loop_geometry = [_loop_area_and_plane(loop["points"]) for loop in loops]
    included = []
    for index, geometry in enumerate(loop_geometry):
        depth = 0
        point = geometry["projected"][0]
        for other_index, other in enumerate(loop_geometry):
            if index == other_index or other["area"] <= geometry["area"]:
                continue
            if abs(QVector3D.dotProduct(
                geometry["normal"], other["normal"]
            )) < 1.0 - 1e-5:
                continue
            plane_distance = abs(QVector3D.dotProduct(
                geometry["center"] - other["center"], other["normal"]
            ))
            if plane_distance > tolerance * 10.0:
                continue
            other_axis = other["axis"]
            other_v = other["second_axis"]
            relative = geometry["center"] - other["center"]
            sample_world = geometry["center"] \
                + geometry["axis"] * point[0] \
                + geometry["second_axis"] * point[1]
            sample_relative = sample_world - other["center"]
            projected_point = (
                QVector3D.dotProduct(sample_relative, other_axis),
                QVector3D.dotProduct(sample_relative, other_v),
            )
            if _point_in_polygon(projected_point, other["projected"]):
                depth += 1
        if depth % 2 == 0:
            included.append(loops[index])
    if not included:
        raise ValueError("No outer closed perimeter was found.")
    return included


def _line_intersection(lines: list[dict]) -> tuple[QVector3D, QVector3D, QVector3D]:
    if len(lines) != 2 or lines[0]["uid"] == lines[1]["uid"]:
        raise ValueError("Choose two different guide lines for an angle.")
    p1, p2 = _vector(lines[0]["a"]), _vector(lines[0]["b"])
    q1, q2 = _vector(lines[1]["a"]), _vector(lines[1]["b"])
    u, v = p2 - p1, q2 - q1
    a = QVector3D.dotProduct(u, u)
    b = QVector3D.dotProduct(u, v)
    c = QVector3D.dotProduct(v, v)
    w = p1 - q1
    d = QVector3D.dotProduct(u, w)
    e = QVector3D.dotProduct(v, w)
    denominator = a * c - b * b
    if a <= 1e-12 or c <= 1e-12 or denominator <= 1e-12:
        raise ValueError("The selected guide lines are parallel or degenerate.")
    s = (b * e - c * d) / denominator
    t = (a * e - b * d) / denominator
    on_first, on_second = p1 + u * s, q1 + v * t
    if (on_first - on_second).length() > max(u.length(), v.length(), 1.0) * 1e-5:
        raise ValueError("The selected guide lines do not intersect in 3D.")
    vertex = (on_first + on_second) * 0.5

    def outward_direction(start, end):
        direction = start - vertex if (start - vertex).length() >= \
            (end - vertex).length() else end - vertex
        return _unit(direction)

    return vertex, outward_direction(p1, p2), outward_direction(q1, q2)


def _angle_arc_points(
    vertex: QVector3D,
    first: QVector3D,
    second: QVector3D,
    radius: float,
) -> tuple[list[QVector3D], float]:
    angle = math.acos(max(-1.0, min(1.0, QVector3D.dotProduct(first, second))))
    if angle <= 1e-8 or abs(math.pi - angle) <= 1e-8:
        raise ValueError("The selected guides do not define a visible angle.")
    axis = _unit(QVector3D.crossProduct(first, second))
    start_axis = first
    steps = max(12, int(math.ceil(angle / (math.pi / 48.0))))
    points = []
    for index in range(steps + 1):
        current = first * math.cos(angle * index / steps) \
            + QVector3D.crossProduct(axis, start_axis) \
            * math.sin(angle * index / steps) \
            + axis * QVector3D.dotProduct(axis, start_axis) \
            * (1.0 - math.cos(angle * index / steps))
        points.append(vertex + _unit(current) * radius)
    return points, angle


def _arc_fraction_for_point(arc, world, full_circle=False):
    """Fraction along an arc nearest to a world point, or None.

    The angle is read in the arc plane basis, so a pointer off
    the plane still projects onto the arc. Partial arcs clamp
    to the nearer end instead of wrapping past it; a full
    circle wraps freely around the circumference.
    """
    relative = world - _vector(arc["center"])
    x = QVector3D.dotProduct(relative, _unit(_vector(arc["u"])))
    y = QVector3D.dotProduct(relative, _unit(_vector(arc["v"])))
    if math.hypot(x, y) <= 1e-9:
        return None
    angle = math.atan2(y, x)
    a0 = float(arc["a0"])
    if full_circle:
        return ((angle - a0) % TAU) / TAU
    sweep = float(arc["sweep"])
    if sweep >= 0:
        travelled = (angle - a0) % TAU
    else:
        travelled = (a0 - angle) % TAU
    span = abs(sweep)
    if travelled <= span:
        return travelled / span if span > 1e-12 else 0.0
    # Past an end: clamp to whichever end is angularly nearer.
    return 1.0 if travelled - span <= TAU - travelled else 0.0


def _perimeter_point_at(loops, loop_index, fraction):
    """Point and tangent at an arc-length fraction of a loop."""
    loop = loops[max(0, min(len(loops) - 1, int(loop_index)))]
    points = loop["points"]
    segments = []
    total = 0.0
    for index, start in enumerate(points):
        end = points[(index + 1) % len(points)]
        length = (end - start).length()
        segments.append((start, end, length))
        total += length
    if total <= 1e-12:
        return points[0], QVector3D(1.0, 0.0, 0.0)
    target = max(0.0, min(1.0, fraction)) * total
    travelled = 0.0
    for start, end, length in segments:
        if length <= 1e-12:
            continue
        if travelled + length >= target:
            ratio = (target - travelled) / length
            return (start + (end - start) * ratio,
                    _unit(end - start))
        travelled += length
    start, end, _length = segments[-1]
    return end, _unit(end - start) if (end - start).length() > 1e-12 \
        else QVector3D(1.0, 0.0, 0.0)


def _nearest_perimeter_start(loops, world):
    """Nearest point on any loop: (loop, fraction, point)."""
    best = None
    for loop_index, loop in enumerate(loops):
        points = loop["points"]
        lengths = []
        total = 0.0
        for index, start in enumerate(points):
            length = (points[(index + 1) % len(points)]
                      - start).length()
            lengths.append(length)
            total += length
        if total <= 1e-12:
            continue
        travelled = 0.0
        for index, start in enumerate(points):
            end = points[(index + 1) % len(points)]
            length = lengths[index]
            if length > 1e-12:
                direction = (end - start) / length
                ratio = max(0.0, min(1.0, QVector3D.dotProduct(
                    world - start, direction) / length))
                point = start + (end - start) * ratio
                distance = (world - point).length()
                if best is None or distance < best[0]:
                    fraction = (travelled + ratio * length) / total
                    best = (distance, loop_index,
                            min(1.0, fraction), point)
            travelled += length
    if best is None:
        return None
    _distance, loop_index, fraction, point = best
    return loop_index, fraction, point


def _line_angle_start_range(lines):
    """Vertex, first direction and slide range on the first guide."""
    vertex, first, second = _line_intersection(lines)
    projections = [
        QVector3D.dotProduct(_vector(lines[0][key]) - vertex, first)
        for key in ("a", "b")]
    # Never slide across the vertex onto the opposite ray,
    # which belongs to the supplementary angle.
    low = max(min(projections), 0.0)
    high = max(projections)
    return vertex, first, second, low, high


def _start_drag_geometry_on_reference(state, options):
    """Draggable start point of one dimension.

    Returns the current point on the reference object, the
    grab points (arrow tips a click may land near) and a
    projector mapping a dragged world point to the stored
    start point parameter, constrained to the reference
    geometry of the mode. Raises ValueError when the guides
    are gone, like building the dimension does.
    """
    mode = options["mode"]
    arcs_by_uid = {arc["uid"]: arc for arc in state["arcs"]}
    lines_by_uid = {line["uid"]: line for line in state["lines"]}
    if mode == MODE_PERIMETER:
        selected_lines = []
        selected_arcs = []
        for kind, uid in options["guide_refs"]:
            if kind == "line" and uid in lines_by_uid:
                selected_lines.append(lines_by_uid[uid])
            elif kind == "arc" and uid in arcs_by_uid:
                selected_arcs.append(arcs_by_uid[uid])
        loops = _selected_perimeter_loops(
            selected_lines, selected_arcs, options["include_holes"],
            options.get("close_tolerance", 0.005))
        param = options.get("start_point")
        if isinstance(param, dict):
            point, _tangent = _perimeter_point_at(
                loops, param.get("loop", 0),
                max(0.0, min(1.0, float(param["value"]))))
        else:
            points = loops[0]["points"]
            point = (points[0] + points[1]) * 0.5

        def project(world, loops=loops):
            nearest = _nearest_perimeter_start(loops, world)
            if nearest is None:
                return None
            loop_index, fraction, _point = nearest
            return {"value": fraction, "loop": loop_index}

        return {"point": point, "grab_points": [point],
                "project": project}
    if mode in {MODE_ARC_LENGTH, MODE_ARC_RADIUS, MODE_ARC_ANGLE}:
        arc = arcs_by_uid.get(options.get("arc_uid"))
        if arc is None:
            raise ValueError("Select an available continuous arc.")
        default = 0.5 if mode == MODE_ARC_RADIUS else 0.0
        fraction, _dragged = _start_fraction(options, default)
        point = _point_on_arc(
            arc, float(arc["a0"]) + float(arc["sweep"]) * fraction)
        grab = [point]
        if mode == MODE_ARC_RADIUS:
            # The start arrow itself sits at the centre; the
            # point that slides is where the radius meets the
            # arc, so either tip grabs the drag.
            grab.append(_vector(arc["center"]))

        def project(world, arc=arc):
            fraction = _arc_fraction_for_point(arc, world)
            if fraction is None:
                return None
            return {"value": fraction, "loop": 0}

        return {"point": point, "grab_points": grab,
                "project": project}
    if mode in {MODE_CIRCLE_RADIUS, MODE_CIRCLE_DIAMETER}:
        circle = arcs_by_uid.get(options.get("circle_uid"))
        if circle is None or abs(abs(float(circle["sweep"])) - TAU) > 1e-6:
            raise ValueError("Select a full-circle continuous guide.")
        fraction, _dragged = _start_fraction(options, 0.0)
        point = _point_on_arc(
            circle, float(circle["a0"]) + TAU * fraction)
        grab = [point]
        if mode == MODE_CIRCLE_RADIUS:
            grab.append(_vector(circle["center"]))

        def project(world, circle=circle):
            fraction = _arc_fraction_for_point(
                circle, world, full_circle=True)
            if fraction is None:
                return None
            return {"value": fraction, "loop": 0}

        return {"point": point, "grab_points": grab,
                "project": project}
    if mode == MODE_LINE_ANGLE:
        selected = [lines_by_uid.get(uid)
                    for uid in options["line_uids"]]
        if any(line is None for line in selected):
            raise ValueError("Choose two available guide lines.")
        vertex, first, _second, low, high = _line_angle_start_range(
            selected)
        radius = max(options["height"] * 3.0,
                     abs(options["offset"]) * 0.4)
        param = options.get("start_point")
        distance = radius
        if isinstance(param, dict):
            distance = max(low, min(high, float(param["value"])))
        point = vertex + first * distance

        def project(world, vertex=vertex, first=first,
                    low=low, high=high):
            travelled = QVector3D.dotProduct(world - vertex, first)
            return {"value": max(low, min(high, travelled)),
                    "loop": 0}

        return {"point": point, "grab_points": [point],
                "project": project}
    raise ValueError(f'Unknown special dimension "{mode}".')


def _start_drag_geometry(state, options):
    """Draggable start point as drawn, whole-leader shift included.

    The reference geometry above gives the point on the measured
    object; a whole-leader displacement moves the drawn start
    point (and its grab points) by that vector, so the click
    target follows the arrow on screen. The projector subtracts
    the displacement again, so a dragged or numerically moved
    start point is still stored as a parameter on the reference
    object itself, exactly like a plain drag.
    """
    geometry = _start_drag_geometry_on_reference(state, options)
    offset = _leader_offset(options)
    if offset.length() <= 1e-12:
        return geometry
    project_on_reference = geometry["project"]
    return {
        "point": geometry["point"] + offset,
        "grab_points": [point + offset
                        for point in geometry["grab_points"]],
        "project": lambda world: project_on_reference(world - offset),
    }


class _InsertGroupsCommand(Command):
    def __init__(
        self, scene, groups: list[Group], select_created: bool = True
    ):
        self._groups = groups
        self._selection = list(scene.selection)
        self._select_created = select_created

    def do(self, scene) -> None:
        scene.groups.extend(self._groups)
        if self._select_created:
            scene.selection.clear()
            for group in self._groups:
                scene.selection.add(group)
        scene.version = getattr(scene, "version", 0) + 1

    def undo(self, scene) -> None:
        for group in self._groups:
            if group in scene.groups:
                scene.groups.remove(group)
        scene.selection.clear()
        for item in self._selection:
            scene.selection.add(item)
        scene.version = getattr(scene, "version", 0) + 1


class _ReplaceGroupsCommand(Command):
    def __init__(self, scene, replacements: list[tuple]):
        self._replacements = replacements
        self._selection = list(scene.selection)

    @staticmethod
    def _apply(scene, replacements, new_index: int) -> None:
        containers = {}
        for parent, old, new, index in replacements:
            containers.setdefault(id(parent), (parent, [], []))
            containers[id(parent)][1].append(old)
            containers[id(parent)][2].append((index, new))
        for parent, olds, news in containers.values():
            for old in olds:
                if old in parent:
                    parent.remove(old)
            for index, new in sorted(news, key=lambda item: item[0]):
                parent.insert(min(index, len(parent)), new)
        scene.selection.clear()
        for _parent, old, new, _index in replacements:
            if not new_index:
                scene.selection.add(old)
                continue
            data = (new.ext or {}).get(KEY, {})
            options = data.get("options", {})
            if options.get("show_frame", True):
                scene.selection.add(new)
        scene.version = getattr(scene, "version", 0) + 1

    def do(self, scene) -> None:
        self._apply(scene, self._replacements, 1)

    def undo(self, scene) -> None:
        reverse = [
            (parent, new, old, index)
            for parent, old, new, index in self._replacements
        ]
        self._apply(scene, reverse, 0)
        scene.selection.clear()
        for item in self._selection:
            scene.selection.add(item)


class _GuideDialog(QDialog):
    def __init__(self, kind: str, parent=None, guide: dict | None = None):
        super().__init__(parent)
        self.kind = kind
        self.guide = guide
        self.setWindowTitle(
            f"{'Edit' if guide else 'Add'} "
            f"{'Arc' if kind == 'arc' else 'Guide Line'}"
        )
        self._fields = {}
        self._rows = {}
        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)
        self.name = QLineEdit(
            str(guide.get("name", "Arc" if kind == "arc" else "Line"))
            if guide else ("Arc" if kind == "arc" else "Line")
        )
        form.addRow("Name:", self.name)

        def vector_row(key, label, values):
            row = QWidget(self)
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            fields = []
            for value in values:
                field = QDoubleSpinBox(row)
                field.setRange(-100000.0, 100000.0)
                field.setDecimals(5)
                field.setValue(float(value))
                row_layout.addWidget(field)
                fields.append(field)
            form.addRow(label, row)
            self._fields[key] = fields
            self._rows[key] = (form.labelForField(row), row)

        if kind == "line":
            vector_row("a", "Start point X,Y,Z:",
                       guide.get("a", [0.0, 0.0, 0.0]) if guide else [0, 0, 0])
            vector_row("b", "End point X,Y,Z:",
                       guide.get("b", [1.0, 0.0, 0.0]) if guide else [1, 0, 0])
        else:
            self.arc_mode = QComboBox(self)
            self.arc_mode.addItem("Center, radius, start/end angles", "center")
            self.arc_mode.addItem("Three points (start, through, end)", "points")
            form.addRow("Construction:", self.arc_mode)
            center = guide.get("center", [0.0, 0.0, 0.0]) if guide else [0, 0, 0]
            normal = guide.get("normal", [0.0, 0.0, 1.0]) if guide else [0, 0, 1]
            vector_row("center", "Center X,Y,Z:", center)
            vector_row("normal", "Plane normal X,Y,Z:", normal)
            self.radius = QDoubleSpinBox(self)
            self.radius.setRange(0.000001, 100000.0)
            self.radius.setDecimals(5)
            self.radius.setValue(
                float(guide.get("radius", 1.0)) if guide else 1.0
            )
            form.addRow("Radius:", self.radius)
            self.start_angle = QDoubleSpinBox(self)
            self.start_angle.setRange(-360.0, 360.0)
            self.start_angle.setDecimals(4)
            self.end_angle = QDoubleSpinBox(self)
            self.end_angle.setRange(-360.0, 360.0)
            self.end_angle.setDecimals(4)
            start = math.degrees(float(guide.get("a0", 0.0))) if guide else 0.0
            sweep = math.degrees(float(guide.get("sweep", math.pi / 2))) \
                if guide else 90.0
            self.start_angle.setValue(start)
            self.end_angle.setValue(max(-360.0, min(360.0, start + sweep)))
            form.addRow("Start angle (degrees):", self.start_angle)
            form.addRow("End angle (degrees):", self.end_angle)
            self._rows["center_arc"] = (
                form.labelForField(self.radius), self.radius
            )
            self._rows["start_angle"] = (
                form.labelForField(self.start_angle), self.start_angle
            )
            self._rows["end_angle"] = (
                form.labelForField(self.end_angle), self.end_angle
            )
            for key, label in (
                ("start", "Arc start X,Y,Z:"),
                ("through", "Point on arc X,Y,Z:"),
                ("end", "Arc end X,Y,Z:"),
            ):
                defaults = guide.get(key) if guide else None
                if defaults is None and guide:
                    fraction = {
                        "start": 0.0,
                        "through": 0.5,
                        "end": 1.0,
                    }[key]
                    point = _point_on_arc(
                        guide,
                        float(guide["a0"]) + float(guide["sweep"]) * fraction,
                    )
                    defaults = [point.x(), point.y(), point.z()]
                if defaults is None:
                    defaults = {
                        "start": [1.0, 0.0, 0.0],
                        "through": [0.7071, 0.7071, 0.0],
                        "end": [0.0, 1.0, 0.0],
                    }[key]
                vector_row(key, label, defaults)
            self.arc_mode.currentIndexChanged.connect(self._update_arc_fields)
            self._update_arc_fields()

        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel, parent=self
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _update_arc_fields(self):
        center_mode = self.arc_mode.currentData() == "center"
        for key in ("center", "normal", "center_arc", "start_angle", "end_angle"):
            label, widget = self._rows[key]
            label.setVisible(center_mode)
            widget.setVisible(center_mode)
        for key in ("start", "through", "end"):
            label, widget = self._rows[key]
            label.setVisible(not center_mode)
            widget.setVisible(not center_mode)

    def _values(self, key) -> list[float]:
        return [float(field.value()) for field in self._fields[key]]

    def build(self) -> dict:
        name = self.name.text().strip()
        if self.kind == "line":
            start, end = _vector(self._values("a")), _vector(self._values("b"))
            if (end - start).length() <= 1e-9:
                raise ValueError("Guide-line endpoints must be different.")
            return {
                "uid": self.guide["uid"] if self.guide else str(uuid.uuid4()),
                "name": name or "Line",
                "a": [start.x(), start.y(), start.z()],
                "b": [end.x(), end.y(), end.z()],
            }
        if self.arc_mode.currentData() == "center":
            arc = _arc_from_center(
                name,
                _vector(self._values("center")),
                _vector(self._values("normal")),
                self.radius.value(),
                self.start_angle.value(),
                self.end_angle.value(),
            )
        else:
            arc = _arc_from_three_points(
                name,
                _vector(self._values("start")),
                _vector(self._values("through")),
                _vector(self._values("end")),
            )
        if self.guide:
            arc["uid"] = self.guide["uid"]
        return arc


class _MoveGuideDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Move Guide")
        form = QFormLayout(self)
        self.delta = []
        for label in ("X", "Y", "Z"):
            field = QDoubleSpinBox(self)
            field.setRange(-100000.0, 100000.0)
            field.setDecimals(5)
            self.delta.append(field)
            form.addRow(f"{label} offset:", field)
        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel, parent=self
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)


def _adjust_arc_with_guide_line(
    arc: dict, line: dict, operation: str
) -> tuple[dict, list[tuple[QVector3D, QVector3D]], float]:
    radius = float(arc["radius"])
    sweep = float(arc["sweep"])
    if radius <= 1e-9 or abs(sweep) <= 1e-9:
        raise ValueError("The selected guide arc is degenerate.")
    if abs(sweep) >= TAU - 1e-6:
        raise ValueError("Choose a partial guide arc, not a full circle.")

    tolerance = max(1e-5, radius * 0.005)
    angle_tolerance = max(1e-6, tolerance / radius)
    center = _vector(arc["center"])
    normal = _unit(_vector(arc["normal"]))
    u = _unit(_vector(arc["u"]))
    v = _unit(_vector(arc["v"]))

    def point_angle(point: QVector3D) -> float:
        relative = point - center
        plane_offset = QVector3D.dotProduct(relative, normal)
        if abs(plane_offset) > tolerance:
            raise ValueError(
                "The guide-line endpoint must lie in the arc's plane."
            )
        projected = relative - normal * plane_offset
        if projected.length() <= tolerance:
            raise ValueError(
                "The guide-line endpoint is too close to the arc center."
            )
        return math.atan2(
            QVector3D.dotProduct(projected, v),
            QVector3D.dotProduct(projected, u),
        )

    start_angle = float(arc["a0"])
    end_angle = start_angle + sweep
    start_point = _point_on_arc(arc, start_angle)
    end_point = _point_on_arc(arc, end_angle)
    line_points = (_vector(line["a"]), _vector(line["b"]))
    matches = [
        (side, line_point)
        for line_point in line_points
        for side, arc_point in (("start", start_point), ("end", end_point))
        if (line_point - arc_point).length() <= tolerance
    ]
    if len(matches) != 1:
        raise ValueError(
            "The guide line must meet exactly one endpoint of the selected arc."
        )

    side, attached_point = matches[0]
    target_point = (
        line_points[1]
        if (line_points[0] - attached_point).length() <= tolerance
        else line_points[0]
    )
    target_angle = point_angle(target_point)
    direction = 1.0 if sweep > 0.0 else -1.0
    extent = abs(sweep)

    def directed_delta(first: float, second: float) -> float:
        if direction > 0.0:
            return (second - first) % TAU
        return -((first - second) % TAU)

    position = abs(directed_delta(start_angle, target_angle))
    if operation == "add":
        if (
            position <= angle_tolerance
            or abs(position - extent) <= angle_tolerance
        ):
            raise ValueError("The line does not extend the selected arc.")
        if position < extent:
            raise ValueError(
                "The line endpoint is already inside the arc; use Arc - Line."
            )
        extension = (
            directed_delta(end_angle, target_angle)
            if side == "end"
            else directed_delta(target_angle, start_angle)
        )
        new_a0 = target_angle if side == "start" else start_angle
        new_sweep = sweep + extension
        if abs(new_sweep) > TAU + angle_tolerance:
            raise ValueError("Absorbing this line would exceed a full circle.")
        if abs(new_sweep) > TAU:
            new_sweep = direction * TAU
        adjusted = dict(arc, a0=new_a0, sweep=new_sweep)
        new_start = _point_on_arc(adjusted, new_a0)
        new_end = _point_on_arc(adjusted, new_a0 + new_sweep)
        snaps = [
            (attached_point, start_point if side == "start" else end_point),
            (target_point, new_start if side == "start" else new_end),
        ]
    elif operation == "subtract":
        if (
            position <= angle_tolerance
            or position >= extent - angle_tolerance
        ):
            raise ValueError(
                "The line must connect an arc endpoint to a point inside the arc."
            )
        signed_position = directed_delta(start_angle, target_angle)
        new_a0 = target_angle if side == "start" else start_angle
        new_sweep = (
            sweep - signed_position
            if side == "start"
            else signed_position
        )
        adjusted = dict(arc, a0=new_a0, sweep=new_sweep)
        new_boundary = _point_on_arc(
            adjusted, new_a0 if side == "start" else new_a0 + new_sweep
        )
        snaps = [(target_point, new_boundary)]
    else:
        raise ValueError(f'Unknown arc/line operation "{operation}".')

    return adjusted, snaps, tolerance


class _GuidePanel(QWidget):
    """Guides plus the only dimension configuration field.

    Compact three-column layout; styles belong to this file
    only and the panel reloads them when the document changes.
    """

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.setMinimumWidth(430)
        self._styles = {}
        self._current_style = DEFAULT_STYLE_NAME
        self._color = COLOR
        self._frame_fill_color = (1.0, 1.0, 1.0)
        self._prefix_mode = MODE_PERIMETER
        self._prefix_values = {}
        self._layer_chosen = False
        outer = QVBoxLayout(self)
        outer.setContentsMargins(4, 4, 4, 4)
        outer.setSpacing(4)
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        content = QWidget(scroll)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(2, 2, 2, 2)
        layout.setSpacing(4)
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)

        def group_box(title):
            box = QGroupBox(title, content)
            box.setSizePolicy(QSizePolicy.Policy.Expanding,
                              QSizePolicy.Policy.Maximum)
            inner = QVBoxLayout(box)
            inner.setContentsMargins(6, 2, 6, 4)
            inner.setSpacing(3)
            inner.setSizeConstraint(QLayout.SizeConstraint.SetMaximumSize)
            layout.addWidget(box)
            return box, inner

        def grid(inner, columns=3):
            result = QGridLayout()
            result.setContentsMargins(0, 0, 0, 0)
            result.setHorizontalSpacing(6)
            result.setVerticalSpacing(3)
            for column in range(columns):
                result.setColumnStretch(column, 1)
            inner.addLayout(result)
            return result

        def field(grid_layout, row, column, label, widget, tip=""):
            cell = QVBoxLayout()
            cell.setContentsMargins(0, 0, 0, 0)
            cell.setSpacing(1)
            caption = QLabel(label, content)
            caption.setWordWrap(True)
            if tip:
                caption.setToolTip(tip)
                widget.setToolTip(tip)
            cell.addWidget(caption)
            cell.addWidget(widget)
            grid_layout.addLayout(cell, row, column)
            return widget

        def combo(items, value=None):
            widget = QComboBox(content)
            for label, item_value in items:
                widget.addItem(label, item_value)
            if value is not None:
                index = widget.findData(value)
                if index >= 0:
                    widget.setCurrentIndex(index)
            return widget

        def spin(value, low, high, decimals=4, step=0.01):
            widget = QDoubleSpinBox(content)
            widget.setDecimals(decimals)
            widget.setRange(low, high)
            widget.setSingleStep(step)
            widget.setValue(value)
            return widget

        def check(label, checked=False, tip=""):
            widget = QCheckBox(label, content)
            widget.setChecked(checked)
            if tip:
                widget.setToolTip(tip)
            return widget

        # Guides (preserved behaviour).
        _box, inner = group_box("Continue curves and guides")
        self.show_guides = check("Show guide lines to select", True)
        self.show_guides.toggled.connect(
            lambda _visible: self.app.viewport.update())
        inner.addWidget(self.show_guides)
        self.items = QListWidget(content)
        self.items.setSelectionMode(
            QListWidget.SelectionMode.ExtendedSelection)
        self.items.setMaximumHeight(110)
        self.items.itemSelectionChanged.connect(
            lambda: self.app.viewport.update())
        inner.addWidget(self.items)
        guide_grid = grid(inner)
        for index, (text, callback) in enumerate((
                ("Convert line",
                 lambda: convert_selected_edges_to_guides(self.app, self)),
                ("Edit", self.edit_selected),
                ("Rename", self.rename_selected),
                ("Move guide", self.move_selected),
                ("Arc + Line", lambda: self.adjust_selected_arc("add")),
                ("Arc - Line", lambda: self.adjust_selected_arc("subtract")),
                ("Duplicate", self.duplicate_selected),
                ("Delete", self.delete_selected),
                ("Delete all", self.delete_all))):
            button = QPushButton(text, content)
            button.clicked.connect(callback)
            guide_grid.addWidget(button, index // 3, index % 3)
        close_grid = grid(inner)
        self.close_tolerance = spin(0.005, 0.0, 100.0, 5, 0.001)
        field(close_grid, 0, 0, "Close tolerance", self.close_tolerance,
              "Guide endpoints closer than this count as one joint, "
              "so a perimeter with a hairline gap still closes.")
        regen_button = QPushButton("Regen / close guides", content)
        regen_button.setToolTip(
            "Snap near endpoints of the selected guides together "
            "(all guides when none is selected), permanently "
            "closing hairline gaps within the close tolerance.")
        regen_button.clicked.connect(self.regen_close_guides)
        close_grid.addWidget(regen_button, 0, 1, 1, 2)

        # Style of this file.
        _box, inner = group_box("Dimension style (this file)")
        style_grid = grid(inner)
        self.style_name = QComboBox(content)
        self.style_name.setEditable(True)
        self.style_name.addItem(DEFAULT_STYLE_NAME, DEFAULT_STYLE_NAME)
        field(style_grid, 0, 0, "Style", self.style_name)
        self.plane = combo(PLANES, "xy")
        field(style_grid, 0, 1, "Style plane", self.plane)
        self.view = combo((
            ("Top", "top"), ("Front", "front"), ("Right", "right"),
            ("Left", "left"), ("Back", "back"), ("Bottom", "bottom"),
            ("Camera", "camera")), "top")
        field(style_grid, 0, 2, "View", self.view,
              "Camera keeps the current camera plane; other views "
              "follow the style plane.")
        for index, (text, callback) in enumerate((
                ("Save style", self.save_style),
                ("Apply style", self.apply_style),
                ("Delete style", self.delete_style),
                ("Export style", self.export_style),
                ("Import style", self.import_style))):
            button = QPushButton(text, content)
            button.clicked.connect(callback)
            style_grid.addWidget(button, 1 + index // 3, index % 3)
        self.plane.currentIndexChanged.connect(self._plane_changed)

        # Dimension choice and content.
        _box, inner = group_box("Special dimension")
        dim_grid = grid(inner)
        self.mode = combo((
            ("Perimeter", MODE_PERIMETER), ("Arc length", MODE_ARC_LENGTH),
            ("Arc radius", MODE_ARC_RADIUS),
            ("Circle radius", MODE_CIRCLE_RADIUS),
            ("Circle diameter", MODE_CIRCLE_DIAMETER),
            ("Angle between guide lines", MODE_LINE_ANGLE),
            ("Arc sweep angle", MODE_ARC_ANGLE)), MODE_PERIMETER)
        field(dim_grid, 0, 0, "Dimension", self.mode)
        self.arc_combo = QComboBox(content)
        field(dim_grid, 0, 1, "Arc", self.arc_combo)
        self.circle_combo = QComboBox(content)
        field(dim_grid, 0, 2, "Circle", self.circle_combo)
        self.first_line = QComboBox(content)
        field(dim_grid, 1, 0, "First guide line", self.first_line)
        self.second_line = QComboBox(content)
        field(dim_grid, 1, 1, "Second guide line", self.second_line)
        self.angle_style = combo((
            ("Decimal degrees", "decimal"),
            ("Degrees-minutes-seconds", "dms")), "decimal")
        field(dim_grid, 1, 2, "Angle format", self.angle_style)
        self.decimals = QSpinBox(content)
        self.decimals.setRange(0, 6)
        self.decimals.setValue(2)
        field(dim_grid, 2, 0, "Decimal places", self.decimals)
        self.include_holes = check("Include holes", True,
                                   "Include hole perimeters.")
        dim_grid.addWidget(self.include_holes, 2, 1)
        self.show_unit = check("Show unit", True,
                               "Show the system unit in the result.")
        dim_grid.addWidget(self.show_unit, 2, 2)
        self.prefix = QPlainTextEdit(content)
        self.prefix.setPlainText(_default_dimension_prefix(MODE_PERIMETER))
        self.prefix.setMaximumHeight(40)
        field(dim_grid, 3, 0, "Text prefix", self.prefix,
              "May contain several lines.")
        self.note_text = QPlainTextEdit(content)
        self.note_text.setMaximumHeight(40)
        field(dim_grid, 3, 1, "Note below measure", self.note_text,
              "Optional multiline note under the measurement.")
        self.font = QComboBox(content)
        self.font.setEditable(True)
        for family in SAFE_TEXT_FONTS:
            self.font.addItem(family, family)
        field(dim_grid, 3, 2, "Font", self.font,
              "Empty or system-default fonts are replaced by a "
              "safe font.")
        self.mode.currentIndexChanged.connect(self._mode_changed)

        # Patterns and leader shape.
        _box, inner = group_box("Leader line patterns")
        pat_grid = grid(inner)
        self.start_pattern = combo(PATTERNS, "closed_arrow")
        field(pat_grid, 0, 0, "Start pattern", self.start_pattern)
        self.end_pattern = combo(PATTERNS, "closed_arrow")
        field(pat_grid, 0, 1, "End pattern", self.end_pattern,
              "Frame and embrace patterns wrap the text.")
        self.embrace_mode = combo(EMBRACE_MODES, "pair")
        field(pat_grid, 0, 2, "Embrace symbols", self.embrace_mode,
              "Bracket, brace, parenthesis and bar: pair or "
              "start only.")
        self.leader_shape = combo(LEADER_SHAPES, "straight")
        field(pat_grid, 1, 0, "Leader shape", self.leader_shape,
              "Shape of the leader (communication) line from the "
              "measured object to the text. 'No leader lines "
              "(arrows only)' draws no leader line in any "
              "dimension mode, keeping the text, underline, "
              "dimension geometry and arrows.")
        self.curve_bulge = spin(0.18, -2.0, 2.0, 2, 0.01)
        field(pat_grid, 1, 1, "Curve bulge", self.curve_bulge)
        self.curve_segments = QSpinBox(content)
        self.curve_segments.setRange(2, 512)
        self.curve_segments.setValue(24)
        field(pat_grid, 1, 2, "Curve segments", self.curve_segments)
        self.section_length = spin(0.30, 0.001, 100.0)
        field(pat_grid, 2, 0, "Section length", self.section_length)
        self.section_gap = spin(0.15, 0.0, 100.0)
        field(pat_grid, 2, 1, "Section gap", self.section_gap)
        self.text_justification = combo(JUSTIFICATIONS, "middle_left")
        field(pat_grid, 2, 2, "Justification", self.text_justification,
              "CAD text justification, nine anchors plus Justify.")
        self.start_arrow_normal = check(
            "Start arrow normal to plane", False,
            "Start arrow normal to the reference plane.")
        pat_grid.addWidget(self.start_arrow_normal, 3, 0)
        self.end_arrow_normal = check(
            "End arrow normal to plane", True,
            "End arrow normal to the reference plane.")
        pat_grid.addWidget(self.end_arrow_normal, 3, 1)
        self.arrow_angle = spin(18.2, 1.0, 90.0, 1, 0.1)
        field(pat_grid, 3, 2, "Arrow opening angle", self.arrow_angle,
              "Total angle between the arrow sides. Base width = "
              "2 x arrow length x tan(angle / 2).")
        self.end_arrow_text_distance = spin(0.0, 0.0, 100.0, 4, 0.01)
        field(pat_grid, 4, 0, "End arrow distance from text",
              self.end_arrow_text_distance,
              "Perimeter end arrow: distance from the chosen "
              "End arrow position anchor to the arrow tip, "
              "along the leader approach. Zero reaches the "
              "anchor; with an underline the bottom anchors "
              "are on the underline itself. For an open or "
              "closed dot it is the exact gap from the dot "
              "edge to the text box.")
        self.underline_text_box = check(
            "Underline text box", False,
            "Draw a solid underline spanning the full text box.")
        pat_grid.addWidget(self.underline_text_box, 4, 1)
        self.arrow_length_ratio = spin(2.5, 0.10, 20.0, 2, 0.05)
        field(pat_grid, 4, 2, "Arrow length (x height)",
              self.arrow_length_ratio,
              "Arrow length = this value x Text height x Symbol "
              "scale. Base width follows Arrow opening angle.")

        # Create sits above Move, not inside it.
        self.create_button = QPushButton("Create dimension", content)
        self.create_button.clicked.connect(self.create_dimension)
        layout.addWidget(self.create_button)

        # Move: Text only on top (first and default), then
        # Whole leader and Start point only; numeric XYZ plus
        # drag below.
        _box, inner = group_box("Move")
        move_grid = grid(inner)
        self.move_mode = combo(MOVE_SELECTED_MODES, "text_only")
        field(move_grid, 0, 0, "Move selected", self.move_mode,
              "Text only moves only the text. Whole leader moves "
              "the text, the leader line and the start point "
              "together by Move X/Y/Z, keeping their relative "
              "geometry and the measured value. Start point only "
              "moves only the start point by Move X/Y/Z, "
              "projected back onto its reference object like "
              "Drag start point, so it stays on the measured "
              "object.")
        self.move_x = spin(0.0, -100000.0, 100000.0, 5, 0.01)
        field(move_grid, 0, 1, "Move X", self.move_x)
        self.move_y = spin(0.0, -100000.0, 100000.0, 5, 0.01)
        field(move_grid, 0, 2, "Move Y", self.move_y)
        self.move_z = spin(0.0, -100000.0, 100000.0, 5, 0.01)
        field(move_grid, 1, 0, "Move Z", self.move_z)
        for index, (text, callback) in enumerate((
                ("Apply move", self.apply_move),
                ("Reset text position", self.reset_text_position),
                ("Drag text", lambda: activate_dimension_text_move(app)),
                ("Drag start point",
                 lambda: activate_dimension_start_drag(app)),
                ("Load selected", self.load_selected),
                ("Update selected / all", self.update_dimensions))):
            button = QPushButton(text, content)
            button.clicked.connect(callback)
            move_grid.addWidget(button, 1 + (index + 1) // 3,
                                (index + 1) % 3)

        # General settings, three balanced columns.
        _box, inner = group_box("Settings")
        set_grid = grid(inner)
        self.height = spin(0.10, 0.001, 10.0)
        field(set_grid, 0, 0, "Text height", self.height)
        self.offset = spin(0.15, -10.0, 10.0)
        field(set_grid, 0, 1, "Offset", self.offset,
              "Positive outside the object, negative inside. "
              "Moves within the reference plane only, with no "
              "separate height out of that plane.")
        self.arrow_scale = spin(1.0, 0.01, 100.0, 2, 0.05)
        field(set_grid, 0, 2, "Symbol scale", self.arrow_scale,
              "Multiplies every terminal pattern: arrow length "
              "and base, dot diameter (0.60 x Text height at "
              "scale 1) and frame/embrace size.")
        self.extrusion = spin(0.01, 0.0, 10.0)
        field(set_grid, 1, 0, "Text extrusion", self.extrusion)
        self.text_margin = spin(0.60, 0.0, 100.0, 2, 0.05)
        field(set_grid, 1, 1, "Text margin", self.text_margin,
              "Margin as a multiple of text height.")
        self.color_mode = combo((("Custom color", "custom"),
                                 ("Layer color", "layer")), "custom")
        field(set_grid, 1, 2, "Color source", self.color_mode)
        self.line_width = spin(0.0025, 0.0001, 10.0, 5, 0.0005)
        field(set_grid, 2, 0, "Line width", self.line_width)
        self.frame_line_width = spin(0.0025, 0.0001, 10.0, 5, 0.0005)
        field(set_grid, 2, 1, "Frame line width", self.frame_line_width)
        self.color_button = QPushButton(content)
        self.color_button.clicked.connect(self._choose_color)
        field(set_grid, 2, 2, "Custom color", self.color_button)
        self.line_height = spin(0.0025, 0.0001, 10.0, 5, 0.0005)
        field(set_grid, 3, 0, "Line height", self.line_height)
        self.frame_fill = check("Fill frame background", False)
        set_grid.addWidget(self.frame_fill, 3, 1)
        self.layer = QComboBox(content)
        self.layer.addItem(DEFAULT_LAYER, DEFAULT_LAYER)
        self.layer.currentIndexChanged.connect(
            lambda _i: setattr(self, "_layer_chosen", True))
        field(set_grid, 3, 2, "Layer", self.layer)
        self.show_lines = check(
            "Show lines", True,
            "Show dimension geometry and terminal arrows. "
            "Unchecking hides both; to remove only the leader "
            "line and keep the arc and arrows, leave this "
            "checked and uncheck 'Show leader line'.")
        set_grid.addWidget(self.show_lines, 4, 0)
        self.frame_fill_button = QPushButton(content)
        self.frame_fill_button.clicked.connect(self._choose_fill_color)
        field(set_grid, 4, 1, "Frame fill color", self.frame_fill_button)
        self.show_frame = check("Show frame", True,
                                "Show orange frame for created dimension.")
        set_grid.addWidget(self.show_frame, 4, 2)
        self.show_leader_line = check(
            "Show leader line", True,
            "Show only the leader (communication) line from the "
            "measured object to the text. Unchecking removes "
            "just that line, keeping the dimension geometry "
            "(angle arc included), terminal arrows, text and "
            "underline. Works with every Leader shape; "
            "checking it after 'No leader lines' restores a "
            "straight leader. 'Show lines' off still hides "
            "the geometry, arrows and leader together.")
        set_grid.addWidget(self.show_leader_line, 5, 0)
        # Keep the two leader controls telling the same story:
        # choosing "No leader lines" unchecks the box, and
        # checking the box while that shape is chosen restores
        # the straight shape instead of drawing nothing.
        self.show_leader_line.toggled.connect(
            self._show_leader_line_toggled)
        self.leader_shape.currentIndexChanged.connect(
            self._leader_shape_changed)
        self.frame_fill_clearance = spin(0.30, 0.0, 100.0, 2, 0.05)
        field(set_grid, 5, 1, "Frame fill clearance",
              self.frame_fill_clearance,
              "Minimum clearance from text, as a multiple of "
              "text height; fill reaches pattern extremes.")
        self.end_arrow_position = combo(
            END_ARROW_POSITIONS, "middle_left")
        field(set_grid, 5, 2, "End arrow position",
              self.end_arrow_position,
              "Where the final arrow terminates on the text "
              "box: top/middle/bottom, left/center/right (no "
              "middle center). The leader continuation ends "
              "at this anchor in every mode; with an underline "
              "the bottom anchors are on the underline, and a "
              "leader crossing the underline to a top or "
              "middle anchor ends at the crossing. A perimeter "
              "end arrow backs off from the anchor by End "
              "arrow distance from text; measured end arrows "
              "(radius, arc and angle ends) stay at the "
              "measured extremity. An open or closed dot end "
              "pattern in Perimeter follows the dot criterion "
              "instead: text just right of the dot, first-line "
              "middle level with the dot centre.")
        self._update_color_buttons()

        self.status = QLabel(content)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        on_document_changed = getattr(app, "on_document_changed", None)
        if callable(on_document_changed):
            on_document_changed(self._document_changed)
        if QTimer is not None:
            self._poll_timer = QTimer(self)
            self._poll_timer.setInterval(500)
            self._poll_timer.timeout.connect(self._poll_document)
            self._poll_timer.start()
        self._document_signature = None
        self.refresh()
        self._bind_document()

    # -- unit conversion (no unit labels in controls) --
    def _unit_factor(self):
        try:
            from core import units
            return units.convert(1.0, units.model_unit(), "m")
        except Exception:
            return 1.0

    def _to_model(self, metres):
        factor = self._unit_factor()
        return metres / factor if factor else metres

    # -- document / style binding --
    def _signature(self):
        styles, current = _style_store(self.app)
        state = _guide_snapshot(self.app)
        return (current, tuple(sorted(styles)),
                tuple(g["uid"] for g in state["arcs"]),
                tuple(g["uid"] for g in state["lines"]))

    def _poll_document(self):
        try:
            signature = self._signature()
        except Exception:
            return
        if self._document_signature is None:
            self._document_signature = signature
        elif signature != self._document_signature:
            self._document_signature = signature
            self._document_changed()

    def _document_changed(self):
        self.refresh()
        self._bind_document()
        self._document_signature = self._signature()

    def _bind_document(self):
        self._styles, self._current_style = _style_store(self.app)
        self._refresh_style_combo(self._current_style)
        prefs = self._styles.get(self._current_style) \
            if self._current_style != DEFAULT_STYLE_NAME else None
        self._apply_preferences(prefs or _style_preferences({}))
        self.refresh_layers()

    def _refresh_style_combo(self, current=None):
        current = current or self._current_style
        blocked = self.style_name.blockSignals(True)
        try:
            self.style_name.clear()
            self.style_name.addItem(DEFAULT_STYLE_NAME, DEFAULT_STYLE_NAME)
            for name in sorted(self._styles):
                self.style_name.addItem(name, name)
            index = self.style_name.findData(current)
            self.style_name.setCurrentIndex(index if index >= 0 else 0)
            if index < 0:
                self.style_name.setEditText(current)
        finally:
            self.style_name.blockSignals(blocked)

    def _style_name_value(self):
        text = self.style_name.currentText().strip()
        return text or DEFAULT_STYLE_NAME

    def save_style(self):
        name = self._style_name_value()
        if name == DEFAULT_STYLE_NAME:
            self.status.setText("Default is protected; type a style name.")
            return
        styles = dict(self._styles)
        styles[name] = _style_preferences(self.options())
        try:
            self._styles, self._current_style = _write_style_store(
                self.app, styles, name)
        except Exception as exc:
            QMessageBox.warning(self, "Dimension style", str(exc))
            return
        self._refresh_style_combo(name)
        self._document_signature = self._signature()
        self.status.setText(f"Style '{name}' saved in this file.")

    def apply_style(self):
        name = self._style_name_value()
        if name == DEFAULT_STYLE_NAME:
            self._apply_preferences(_style_preferences({}))
        elif name in self._styles:
            self._apply_preferences(self._styles[name])
        else:
            self.status.setText(f"No style named '{name}' in this file.")
            return
        try:
            self._styles, self._current_style = _write_style_store(
                self.app, self._styles, name)
        except Exception as exc:
            QMessageBox.warning(self, "Dimension style", str(exc))
            return
        self._refresh_style_combo(name)
        self._document_signature = self._signature()
        self.status.setText(f"Style '{name}' applied.")

    def delete_style(self):
        name = self._style_name_value()
        if name == DEFAULT_STYLE_NAME or name not in self._styles:
            self.status.setText("Select a saved style to delete.")
            return
        styles = dict(self._styles)
        del styles[name]
        try:
            self._styles, self._current_style = _write_style_store(
                self.app, styles, DEFAULT_STYLE_NAME)
        except Exception as exc:
            QMessageBox.warning(self, "Dimension style", str(exc))
            return
        self._refresh_style_combo(DEFAULT_STYLE_NAME)
        self._document_signature = self._signature()
        self.status.setText(f"Style '{name}' deleted from this file.")

    def export_style(self):
        if QFileDialog is None:
            self.status.setText("File dialog is not available.")
            return
        path, _filter = QFileDialog.getSaveFileName(
            self, "Export dimension style", "special_dimension_style.json",
            "JSON (*.json)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(_export_style_payload(
                    self._styles, self._current_style), handle, indent=2)
            self.status.setText("Style exported.")
        except Exception as exc:
            QMessageBox.warning(self, "Export style", str(exc))

    def import_style(self):
        if QFileDialog is None:
            self.status.setText("File dialog is not available.")
            return
        path, _filter = QFileDialog.getOpenFileName(
            self, "Import dimension style", "", "JSON (*.json)")
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as handle:
                styles, current = _parse_imported_styles(json.load(handle))
            merged = dict(self._styles)
            merged.update(styles)
            self._styles, self._current_style = _write_style_store(
                self.app, merged, current)
            self._refresh_style_combo(current)
            self._apply_preferences(self._styles[current])
            self._document_signature = self._signature()
            self.status.setText(
                f"Style '{current}' imported into this file and applied.")
        except Exception as exc:
            QMessageBox.warning(self, "Import style", str(exc))

    # -- panel state --
    def _show_leader_line_toggled(self, checked):
        if checked and self.leader_shape.currentData() == "hidden":
            index = self.leader_shape.findData("straight")
            if index >= 0:
                self.leader_shape.setCurrentIndex(index)

    def _leader_shape_changed(self, _index=0):
        if self.leader_shape.currentData() == "hidden":
            self.show_leader_line.setChecked(False)

    def _plane_changed(self, _index=0):
        if self.view.currentData() != "camera":
            view = _PLANE_VIEWS[self.plane.currentData()]
            index = self.view.findData(view)
            if index >= 0:
                self.view.setCurrentIndex(index)

    def _mode_changed(self, _index=0):
        mode = self.mode.currentData()
        if mode != self._prefix_mode:
            self._prefix_values[self._prefix_mode] = \
                self.prefix.toPlainText()
            self.prefix.setPlainText(self._prefix_values.get(
                mode, _default_dimension_prefix(mode)))
            self._prefix_mode = mode
        self.include_holes.setEnabled(mode == MODE_PERIMETER)
        self.arc_combo.setEnabled(mode in {
            MODE_ARC_LENGTH, MODE_ARC_RADIUS, MODE_ARC_ANGLE})
        self.circle_combo.setEnabled(mode in {
            MODE_CIRCLE_RADIUS, MODE_CIRCLE_DIAMETER})
        for combo_widget in (self.first_line, self.second_line):
            combo_widget.setEnabled(mode == MODE_LINE_ANGLE)
        self.angle_style.setEnabled(mode in {
            MODE_LINE_ANGLE, MODE_ARC_ANGLE})

    def _update_color_buttons(self):
        for button, color in ((self.color_button, self._color),
                              (self.frame_fill_button,
                               self._frame_fill_color)):
            hex_color = QColor.fromRgbF(*color).name().upper()
            button.setText(hex_color + "...")
            button.setStyleSheet(f"background-color: {hex_color};")

    def _choose_color(self):
        color = QColorDialog.getColor(
            QColor.fromRgbF(*self._color), self, "Special dimension color")
        if color.isValid():
            self._color = (color.redF(), color.greenF(), color.blueF())
            self._update_color_buttons()

    def _choose_fill_color(self):
        color = QColorDialog.getColor(
            QColor.fromRgbF(*self._frame_fill_color), self,
            "Frame fill color")
        if color.isValid():
            self._frame_fill_color = (
                color.redF(), color.greenF(), color.blueF())
            self.frame_fill.setChecked(True)
            self._update_color_buttons()
            self.status.setText(
                "Frame fill color "
                + QColor.fromRgbF(*self._frame_fill_color).name().upper()
                + " selected and Fill frame background turned on.")

    def refresh_layers(self):
        scene = getattr(self.app.viewport, "scene", None)
        names = [DEFAULT_LAYER]
        for item in getattr(scene, "layers", ()) or ():
            name = str(getattr(item, "name", "") or "")
            if name and name not in names:
                names.append(name)
        current = self.layer.currentData()
        if not self._layer_chosen or current not in names:
            try:
                current = active_layer(scene) or DEFAULT_LAYER
            except Exception:
                current = DEFAULT_LAYER
            if current not in names:
                current = DEFAULT_LAYER
            self._layer_chosen = False
        blocked = self.layer.blockSignals(True)
        try:
            self.layer.clear()
            for name in names:
                self.layer.addItem(name, name)
            index = self.layer.findData(current)
            self.layer.setCurrentIndex(index if index >= 0 else 0)
        finally:
            self.layer.blockSignals(blocked)

    def options(self):
        factor = self._unit_factor()
        selected = self.selected_guides()
        arc_uid = self.arc_combo.currentData()
        circle_uid = self.circle_combo.currentData()
        line_uids = [self.first_line.currentData(),
                     self.second_line.currentData()]
        selected_arcs = [uid for kind, uid in selected if kind == "arc"]
        selected_lines = [uid for kind, uid in selected if kind == "line"]
        if selected_arcs and self.mode.currentData() in {
                MODE_ARC_LENGTH, MODE_ARC_RADIUS, MODE_ARC_ANGLE}:
            arc_uid = selected_arcs[0]
        if selected_arcs and self.mode.currentData() in {
                MODE_CIRCLE_RADIUS, MODE_CIRCLE_DIAMETER}:
            circle_uid = selected_arcs[0]
        if len(selected_lines) >= 2 and \
                self.mode.currentData() == MODE_LINE_ANGLE:
            line_uids = selected_lines[:2]
        return _clean_options({
            "mode": self.mode.currentData(),
            "prefix": self.prefix.toPlainText(),
            "note_text": self.note_text.toPlainText(),
            "guide_refs": [list(ref) for ref in selected],
            "arc_uid": arc_uid, "circle_uid": circle_uid,
            "line_uids": line_uids,
            "include_holes": self.include_holes.isChecked(),
            "angle_style": self.angle_style.currentData(),
            "decimals": self.decimals.value(),
            "font": self.font.currentText(),
            "height": self.height.value() * factor,
            "extrusion": self.extrusion.value() * factor,
            "offset": self.offset.value() * factor,
            "plane": self.plane.currentData(),
            "view": self.view.currentData(),
            "color_mode": self.color_mode.currentData(),
            "color": list(self._color),
            "layer": self.layer.currentData() or DEFAULT_LAYER,
            "show_lines": self.show_lines.isChecked(),
            "show_leader_line": self.show_leader_line.isChecked(),
            "show_frame": self.show_frame.isChecked(),
            "show_unit": self.show_unit.isChecked(),
            "line_width": self.line_width.value() * factor,
            "line_height": self.line_height.value() * factor,
            "leader_shape": self.leader_shape.currentData(),
            "section_length": self.section_length.value() * factor,
            "section_gap": self.section_gap.value() * factor,
            "curve_bulge": self.curve_bulge.value(),
            "curve_segments": self.curve_segments.value(),
            "start_pattern": self.start_pattern.currentData(),
            "end_pattern": self.end_pattern.currentData(),
            "embrace_mode": self.embrace_mode.currentData(),
            "arrow_angle": self.arrow_angle.value(),
            "arrow_length_ratio": self.arrow_length_ratio.value(),
            "symbol_scale": self.arrow_scale.value(),
            "text_margin": self.text_margin.value(),
            "frame_line_width": self.frame_line_width.value() * factor,
            "frame_fill": self.frame_fill.isChecked(),
            "frame_fill_color": list(self._frame_fill_color),
            "frame_fill_clearance": self.frame_fill_clearance.value(),
            "start_arrow_normal_plane":
                self.start_arrow_normal.isChecked(),
            "end_arrow_normal_plane": self.end_arrow_normal.isChecked(),
            "end_arrow_text_distance":
                self.end_arrow_text_distance.value() * factor,
            "underline_text_box": self.underline_text_box.isChecked(),
            "end_arrow_position": self.end_arrow_position.currentData(),
            "text_justification": self.text_justification.currentData(),
            "close_tolerance": self.close_tolerance.value() * factor,
        })

    def _apply_preferences(self, prefs):
        merged = {**_default_options(), **dict(prefs or {})}
        if "show_leader_line" not in (prefs or {}):
            # Do not let the default inject the checkbox value:
            # legacy preferences with the "No leader lines"
            # shape must load with the box unchecked.
            merged.pop("show_leader_line", None)
        opts = _clean_options(merged)

        def set_combo(widget, value):
            index = widget.findData(value)
            if index >= 0:
                widget.setCurrentIndex(index)

        set_combo(self.plane, opts["plane"])
        set_combo(self.view, opts["view"])
        self.include_holes.setChecked(opts["include_holes"])
        set_combo(self.angle_style, opts["angle_style"])
        self.decimals.setValue(opts["decimals"])
        self.font.setEditText(opts["font"])
        self.height.setValue(self._to_model(opts["height"]))
        self.extrusion.setValue(self._to_model(opts["extrusion"]))
        self.offset.setValue(self._to_model(opts["offset"]))
        set_combo(self.color_mode, opts["color_mode"])
        self._color = tuple(opts["color"])
        if opts["layer"] not in [self.layer.itemData(i)
                                 for i in range(self.layer.count())]:
            self.layer.addItem(opts["layer"], opts["layer"])
        set_combo(self.layer, opts["layer"])
        self._layer_chosen = True
        self.show_lines.setChecked(opts["show_lines"])
        self.show_leader_line.setChecked(opts["show_leader_line"])
        self.show_frame.setChecked(opts["show_frame"])
        self.show_unit.setChecked(opts["show_unit"])
        self.line_width.setValue(self._to_model(opts["line_width"] or 0.0025))
        self.line_height.setValue(
            self._to_model(opts["line_height"] or 0.0025))
        set_combo(self.leader_shape, opts["leader_shape"])
        self.section_length.setValue(self._to_model(opts["section_length"]))
        self.section_gap.setValue(self._to_model(opts["section_gap"]))
        self.curve_bulge.setValue(opts["curve_bulge"])
        self.curve_segments.setValue(opts["curve_segments"])
        set_combo(self.start_pattern, opts["start_pattern"])
        set_combo(self.end_pattern, opts["end_pattern"])
        set_combo(self.embrace_mode, opts["embrace_mode"])
        self.arrow_angle.setValue(opts["arrow_angle"])
        self.arrow_length_ratio.setValue(opts["arrow_length_ratio"])
        self.arrow_scale.setValue(opts["symbol_scale"])
        self.text_margin.setValue(opts["text_margin"])
        self.frame_line_width.setValue(
            self._to_model(opts["frame_line_width"]))
        self.frame_fill.setChecked(opts["frame_fill"])
        self._frame_fill_color = tuple(opts["frame_fill_color"])
        self.frame_fill_clearance.setValue(opts["frame_fill_clearance"])
        self.start_arrow_normal.setChecked(
            opts["start_arrow_normal_plane"])
        self.end_arrow_normal.setChecked(opts["end_arrow_normal_plane"])
        self.end_arrow_text_distance.setValue(
            self._to_model(opts["end_arrow_text_distance"]))
        self.underline_text_box.setChecked(opts["underline_text_box"])
        set_combo(self.end_arrow_position, opts["end_arrow_position"])
        set_combo(self.text_justification, opts["text_justification"])
        self.close_tolerance.setValue(self._to_model(opts["close_tolerance"]))
        self._update_color_buttons()

    def create_dimension(self):
        viewport = self.app.viewport
        try:
            state = _guide_snapshot(self.app)
            if not state["arcs"] and not state["lines"]:
                raise ValueError(
                    "There are no continuous guide lines or arcs to measure.")
            options = self.options()
            group = _make_group(state, options,
                                getattr(viewport, "camera", None))
            _execute(viewport, _InsertGroupsCommand(
                viewport.scene, [group], options["show_frame"]))
            self.status.setText("Special dimension created.")
        except Exception as exc:
            log.exception("Could not create special 3D dimension")
            QMessageBox.critical(self, "Special 3D Dimensions", str(exc))

    def load_selected(self):
        selected = _selected_dimension_groups(self.app.viewport.scene)
        if not selected:
            self.status.setText(
                "Select a special dimension in the viewport first.")
            return
        _group, _parent, _index, data = selected[0]
        opts = _options_from_data(data)
        index = self.mode.findData(opts["mode"])
        if index >= 0:
            self.mode.setCurrentIndex(index)
        self._prefix_mode = opts["mode"]
        self.prefix.setPlainText(opts["prefix"])
        self.note_text.setPlainText(opts["note_text"])
        self._apply_preferences(opts)
        # Restore guide choices.
        wanted = {tuple(ref) for ref in opts["guide_refs"]}
        for i in range(self.items.count()):
            item = self.items.item(i)
            item.setSelected(
                tuple(item.data(Qt.ItemDataRole.UserRole)) in wanted)
        for widget, uid in ((self.arc_combo, opts["arc_uid"]),
                            (self.circle_combo, opts["circle_uid"]),
                            (self.first_line, opts["line_uids"][0]),
                            (self.second_line, opts["line_uids"][1])):
            found = widget.findData(uid)
            if found >= 0:
                widget.setCurrentIndex(found)
        self._mode_changed()
        self.status.setText("Selected dimension loaded into the panel.")

    def update_dimensions(self):
        update_special_dimensions(self.app, self, self.options())

    def apply_move(self):
        selected = _selected_dimension_groups(self.app.viewport.scene)
        if not selected:
            self.status.setText(
                "Select a special dimension in the viewport first.")
            return
        factor = self._unit_factor()
        delta = QVector3D(self.move_x.value() * factor,
                          self.move_y.value() * factor,
                          self.move_z.value() * factor)
        mode = self.move_mode.currentData() or "text_only"
        moved_what = {"whole_leader": "whole leader",
                      "start_point_only": "start point"}.get(
                          mode, "text")
        try:
            for target in selected:
                _move_dimension(self.app, self.app.viewport,
                                target, delta, mode)
            self.status.setText(
                f"Moved {moved_what} of {len(selected)} "
                "dimension(s).")
        except Exception as exc:
            QMessageBox.warning(self, "Move selected", str(exc))

    def reset_text_position(self):
        selected = _selected_dimension_groups(self.app.viewport.scene)
        if not selected:
            self.status.setText(
                "Select a special dimension in the viewport first.")
            return
        try:
            for group, parent, index, data in selected:
                opts = _options_from_data(data)
                current = _vector(opts["text_offset"])
                _move_dimension_text(self.app, self.app.viewport,
                                     (group, parent, index, data), -current)
            self.status.setText("Text position reset.")
        except Exception as exc:
            QMessageBox.warning(self, "Move text", str(exc))

    def _selected(self):
        item = self.items.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def selected_guides(self) -> list[tuple[str, str]]:
        return [
            item.data(Qt.ItemDataRole.UserRole)
            for item in self.items.selectedItems()
        ]

    def adjust_selected_arc(self, operation: str) -> None:
        selected = self.selected_guides()
        arc_uids = [uid for kind, uid in selected if kind == "arc"]
        line_uids = [uid for kind, uid in selected if kind == "line"]
        if len(selected) != 2 or len(arc_uids) != 1 or len(line_uids) != 1:
            QMessageBox.information(
                self,
                "Adjust Guide Arc",
                "Select exactly one guide arc and one guide line.",
            )
            return

        state = _guide_snapshot(self.app)
        arc = next(
            (item for item in state["arcs"] if item["uid"] == arc_uids[0]),
            None,
        )
        line = next(
            (item for item in state["lines"] if item["uid"] == line_uids[0]),
            None,
        )
        if arc is None or line is None:
            QMessageBox.warning(
                self, "Adjust Guide Arc", "A selected guide no longer exists."
            )
            return

        try:
            adjusted, snaps, tolerance = _adjust_arc_with_guide_line(
                arc, line, operation
            )
            state["arcs"][:] = [
                adjusted if item["uid"] == arc["uid"] else item
                for item in state["arcs"]
            ]
            for guide in state["lines"]:
                if operation == "add" and guide["uid"] == line["uid"]:
                    continue
                for key in ("a", "b"):
                    point = _vector(guide[key])
                    for old_point, new_point in snaps:
                        if (point - old_point).length() <= tolerance:
                            guide[key] = [
                                new_point.x(),
                                new_point.y(),
                                new_point.z(),
                            ]
                            break
            if operation == "add":
                state["lines"][:] = [
                    item
                    for item in state["lines"]
                    if item["uid"] != line["uid"]
                ]
            _store_guides(self.app, state)
            self.refresh()
            self.status.setText(
                "Arc updated; guide line deleted."
                if operation == "add"
                else "Arc shortened; guide line kept as an edge."
            )
        except ValueError as exc:
            QMessageBox.warning(self, "Adjust Guide Arc", str(exc))

    def regen_close_guides(self):
        """Snap near guide endpoints together (selected, or all)."""
        try:
            state = _guide_snapshot(self.app)
            selected = set(self.selected_guides()) or None
            tolerance = self.close_tolerance.value() * self._unit_factor()
            joints, moved, largest = _snap_guide_endpoints(
                state, tolerance, selected)
            if not joints:
                self.status.setText(
                    "Regen: no open joint within the close tolerance "
                    f"({tolerance:.5f}). Increase Close tolerance or "
                    "check for a missing guide.")
                return
            _store_guides(self.app, state)
            self.refresh()
            self.status.setText(
                f"Regen closed {joints} joint(s), snapped {moved} "
                f"endpoint(s); largest gap was {largest:.5f}. "
                "Update the perimeter to rebuild it.")
            self.app.viewport.update()
        except Exception as exc:
            QMessageBox.warning(self, "Regen / close guides", str(exc))

    def refresh(self):
        state = _guide_snapshot(self.app)
        selected = set(self.selected_guides())
        current = self._selected()
        self.items.clear()
        for kind, entries in (("arc", state["arcs"]), ("line", state["lines"])):
            for guide in entries:
                label = guide.get("name", kind.title())
                if kind == "arc":
                    label += f"  R={float(guide['radius']):.4f}"
                else:
                    label += f"  L={(_vector(guide['b']) - _vector(guide['a'])).length():.4f}"
                item = QListWidgetItem(f"{kind.title()}: {label}")
                item.setData(Qt.ItemDataRole.UserRole, (kind, guide["uid"]))
                self.items.addItem(item)
                selection = (kind, guide["uid"])
                item.setSelected(selection in selected)
                if selection == current:
                    self.items.setCurrentItem(item)
        if self.items.currentItem() is None and selected:
            for index in range(self.items.count()):
                item = self.items.item(index)
                if item.data(Qt.ItemDataRole.UserRole) in selected:
                    self.items.setCurrentItem(item)
                    break
        # Dimension guide combos, preserving choices.
        def refill(widget, entries):
            current_data = widget.currentData()
            blocked = widget.blockSignals(True)
            try:
                widget.clear()
                for label, uid in entries:
                    widget.addItem(label, uid)
                index = widget.findData(current_data)
                widget.setCurrentIndex(index if index >= 0 else
                                       (0 if entries else -1))
            finally:
                widget.blockSignals(blocked)

        refill(self.arc_combo, [
            (arc.get("name", "Arc"), arc["uid"]) for arc in state["arcs"]])
        refill(self.circle_combo, [
            (arc.get("name", "Circle"), arc["uid"])
            for arc in state["arcs"]
            if abs(abs(float(arc["sweep"])) - TAU) <= 1e-6])
        line_entries = [(line.get("name", "Guide line"), line["uid"])
                        for line in state["lines"]]
        refill(self.first_line, line_entries)
        refill(self.second_line, line_entries)
        if self.second_line.currentIndex() == self.first_line.currentIndex() \
                and len(line_entries) > 1:
            self.second_line.setCurrentIndex(1)
        self.refresh_layers()
        self._mode_changed()
        self.status.setText(
            f"{len(state['lines'])} guide line(s), {len(state['arcs'])} arc(s)."
        )
        self.app.viewport.update()

    def _add_or_edit(self, kind, guide=None):
        dialog = _GuideDialog(kind, self, guide)
        if dialog.exec() != QDialog.Accepted:
            return
        try:
            updated = dialog.build()
            state = _guide_snapshot(self.app)
            collection = state["arcs"] if kind == "arc" else state["lines"]
            if guide:
                collection[:] = [
                    updated if item["uid"] == guide["uid"] else item
                    for item in collection
                ]
            else:
                collection.append(updated)
            _store_guides(self.app, state)
            self.refresh()
        except Exception as exc:
            QMessageBox.warning(self, "Special Dimension Guides", str(exc))

    def add_line(self):
        self._add_or_edit("line")

    def add_arc(self):
        self._add_or_edit("arc")

    def edit_selected(self):
        if len(self.selected_guides()) != 1:
            QMessageBox.information(
                self,
                "Special Dimension Guides",
                "Select exactly one guide to edit.",
            )
            return
        state = _guide_snapshot(self.app)
        try:
            kind, guide = self._get_selected_guide(state)
        except ValueError as exc:
            QMessageBox.information(self, "Special Dimension Guides", str(exc))
            return
        self._add_or_edit(kind, guide)

    def rename_selected(self) -> None:
        selected = self.selected_guides()
        if len(selected) != 1:
            QMessageBox.information(
                self,
                "Special Dimension Guides",
                "Select exactly one guide to rename.",
            )
            return

        state = _guide_snapshot(self.app)
        kind, uid = selected[0]
        collection = state["arcs"] if kind == "arc" else state["lines"]
        guide = next((item for item in collection if item["uid"] == uid), None)
        if guide is None:
            QMessageBox.warning(
                self,
                "Special Dimension Guides",
                "The selected guide no longer exists.",
            )
            return

        default_name = guide.get("name") or ("Arc" if kind == "arc" else "Line")
        name, accepted = QInputDialog.getText(
            self,
            "Rename Guide",
            "Name:",
            QLineEdit.EchoMode.Normal,
            str(default_name),
        )
        if not accepted:
            return
        name = name.strip()
        if not name:
            QMessageBox.warning(
                self,
                "Rename Guide",
                "Guide names cannot be empty.",
            )
            return

        guide["name"] = name
        try:
            _store_guides(self.app, state)
        except ValueError as exc:
            QMessageBox.warning(self, "Rename Guide", str(exc))
            return
        self.refresh()
        self.status.setText("Guide renamed.")

    def _get_selected_guide(self, state):
        selection = self._selected()
        if selection is None:
            raise ValueError("Select a guide first.")
        kind, uid = selection
        collection = state["arcs"] if kind == "arc" else state["lines"]
        guide = next((item for item in collection if item["uid"] == uid), None)
        if guide is None:
            raise ValueError("The selected guide no longer exists.")
        return kind, guide

    def move_selected(self):
        state = _guide_snapshot(self.app)
        selected = self.selected_guides()
        if not selected:
            QMessageBox.information(
                self, "Special Dimension Guides", "Select one or more guides first."
            )
            return
        dialog = _MoveGuideDialog(self)
        if dialog.exec() != QDialog.Accepted:
            return
        delta = QVector3D(*(field.value() for field in dialog.delta))
        for kind, uid in selected:
            collection = state["arcs"] if kind == "arc" else state["lines"]
            guide = next((item for item in collection if item["uid"] == uid), None)
            if guide is None:
                continue
            keys = ("center",) if kind == "arc" else ("a", "b")
            for key in keys:
                point = _vector(guide[key]) + delta
                guide[key] = [point.x(), point.y(), point.z()]
        _store_guides(self.app, state)
        self.refresh()

    def duplicate_selected(self):
        state = _guide_snapshot(self.app)
        selected = self.selected_guides()
        if not selected:
            QMessageBox.information(
                self, "Special Dimension Guides", "Select one or more guides first."
            )
            return
        for kind, uid in selected:
            collection = state["arcs"] if kind == "arc" else state["lines"]
            guide = next((item for item in collection if item["uid"] == uid), None)
            if guide is None:
                continue
            copy = dict(guide)
            copy["uid"] = str(uuid.uuid4())
            copy["name"] = f"{guide.get('name', kind.title())} copy"
            collection.append(copy)
        _store_guides(self.app, state)
        self.refresh()

    def delete_selected(self):
        state = _guide_snapshot(self.app)
        selected = set(self.selected_guides())
        if not selected:
            QMessageBox.information(
                self, "Special Dimension Guides", "Select one or more guides first."
            )
            return
        state["arcs"][:] = [
            item for item in state["arcs"]
            if ("arc", item["uid"]) not in selected
        ]
        state["lines"][:] = [
            item for item in state["lines"]
            if ("line", item["uid"]) not in selected
        ]
        _store_guides(self.app, state)
        self.refresh()

    def delete_all(self):
        state = _guide_snapshot(self.app)
        if not state["arcs"] and not state["lines"]:
            return
        answer = QMessageBox.question(
            self,
            "Special Dimension Guides",
            "Delete all guide lines and arcs?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        _store_guides(self.app, {"arcs": [], "lines": []})
        self.refresh()


def _draw_guides(app, viewport, painter, panel=None) -> None:
    if panel is not None and not panel.show_guides.isChecked():
        return
    state = _guide_snapshot(app)
    if not state["lines"] and not state["arcs"]:
        return
    selected = set(panel.selected_guides()) if panel is not None else set()
    world_to_pixel = getattr(viewport, "_world_to_pixel", None)
    if not callable(world_to_pixel):
        return
    painter.save()
    try:
        for line in state["lines"]:
            is_selected = ("line", line["uid"]) in selected
            color = QColor.fromRgbF(1.0, 0.85, 0.25) if is_selected else QColor.fromRgbF(0.35, 0.95, 0.55)
            painter.setPen(QPen(color, 2.8 if is_selected else 1.6, Qt.PenStyle.DashDotLine))
            start = world_to_pixel(_vector(line["a"]))
            end = world_to_pixel(_vector(line["b"]))
            if start is not None and end is not None:
                painter.drawLine(QPointF(*start), QPointF(*end))
        for arc in state["arcs"]:
            is_selected = ("arc", arc["uid"]) in selected
            color = QColor.fromRgbF(1.0, 0.85, 0.25) if is_selected else QColor.fromRgbF(0.20, 0.75, 0.95)
            painter.setPen(QPen(color, 2.8 if is_selected else 1.6, Qt.PenStyle.DashLine))
            path = QPainterPath()
            started = False
            for point in _arc_points(arc):
                screen = world_to_pixel(point)
                if screen is None:
                    started = False
                    continue
                if started:
                    path.lineTo(QPointF(*screen))
                else:
                    path.moveTo(QPointF(*screen))
                    started = True
            painter.drawPath(path)
            center = world_to_pixel(_vector(arc["center"]))
            if center is not None:
                cx, cy = center
                painter.drawLine(QPointF(cx - 4, cy), QPointF(cx + 4, cy))
                painter.drawLine(QPointF(cx, cy - 4), QPointF(cx, cy + 4))
    finally:
        painter.restore()


def _dimension_text_hit(scene, viewport, x: float, y: float):
    world_to_pixel = getattr(viewport, "_world_to_pixel", None)
    if not callable(world_to_pixel):
        return None

    def walk(container):
        for index, group in enumerate(list(container)):
            yield group, container, index
            yield from walk(group.children or [])

    candidates = []
    for group, parent, index in walk(scene.groups):
        data = (group.ext or {}).get(KEY)
        if not isinstance(data, dict) or "label_center" not in data:
            continue
        options = data.get("options", {})
        try:
            center = _vector(data["label_center"])
            right = _unit(_vector(data["label_right"]))
            up = _unit(_vector(data["label_up"]))
            half_width = float(data["label_width"]) * 0.5
            height = float(options["height"])
        except (KeyError, TypeError, ValueError):
            continue
        corners = (
            center - right * half_width,
            center + right * half_width,
            center - right * half_width + up * height,
            center + right * half_width + up * height,
        )
        pixels = [world_to_pixel(point) for point in corners]
        if any(point is None for point in pixels):
            continue
        left = min(float(point[0]) for point in pixels) - 6.0
        right_edge = max(float(point[0]) for point in pixels) + 6.0
        top = min(float(point[1]) for point in pixels) - 6.0
        bottom = max(float(point[1]) for point in pixels) + 6.0
        if left <= x <= right_edge and top <= y <= bottom:
            center_screen = world_to_pixel(center + up * (height * 0.5))
            distance = (
                math.hypot(x - center_screen[0], y - center_screen[1])
                if center_screen is not None
                else 0.0
            )
            candidates.append((distance, group, parent, index, data))
    if not candidates:
        return None
    _, group, parent, index, data = min(candidates, key=lambda item: item[0])
    return group, parent, index, data


class _MoveDimensionTextTool(Tool):
    name = "Move Special Dimension Text"
    shortcut = None
    description = "Drag a generated dimension label to reposition it."
    uses_snap = False

    def __init__(self, app):
        self.app = app
        self._target = None
        self._start_world = None
        self._last_world = None
        self._start_screen = None
        self._last_screen = None

    def on_activate(self, viewport) -> None:
        self._forget()

    def on_deactivate(self, viewport) -> None:
        self._forget()

    def on_click(self, ctx: ToolContext) -> None:
        self._target = _dimension_text_hit(
            ctx.viewport.scene, ctx.viewport, ctx.screen.x(), ctx.screen.y()
        )
        if self._target is None:
            self._forget()
            ctx.viewport.flash_status(
                "Click on a special-dimension text label to move it.", 3000
            )
            return
        self._start_world = QVector3D(ctx.world)
        self._last_world = QVector3D(ctx.world)
        self._start_screen = (ctx.screen.x(), ctx.screen.y())
        self._last_screen = self._start_screen
        ctx.viewport.flash_status("Drag to reposition the dimension text.", 3000)

    def on_hover(self, ctx: ToolContext) -> None:
        if self._target is None:
            return
        self._last_world = QVector3D(ctx.world)
        self._last_screen = (ctx.screen.x(), ctx.screen.y())

    def on_release(self, viewport) -> None:
        target = self._target
        start = self._start_world
        last = self._last_world
        start_screen = self._start_screen
        last_screen = self._last_screen
        self._forget()
        if (
            target is None
            or start is None
            or last is None
            or start_screen is None
            or last_screen is None
            or math.hypot(
                last_screen[0] - start_screen[0],
                last_screen[1] - start_screen[1],
            ) < 2.0
        ):
            return
        delta = last - start
        if delta.length() <= 1e-8:
            return
        try:
            _move_dimension_text(self.app, viewport, target, delta)
        except Exception as exc:
            log.exception("Could not move special-dimension text")
            QMessageBox.critical(
                None, "Move Special Dimension Text", str(exc)
            )

    def on_cancel(self, viewport) -> None:
        self._forget()
        viewport.update()

    def _forget(self) -> None:
        self._target = None
        self._start_world = None
        self._last_world = None
        self._start_screen = None
        self._last_screen = None


def _dimension_start_hit(app, scene, viewport, x: float, y: float):
    """Nearest start arrow tip within reach of the click.

    Returns (group, parent, index, data, geometry) where the
    geometry projects a dragged world point onto the reference
    object of that dimension, or None on a miss. Orphan
    dimensions whose guides are gone are skipped.
    """
    world_to_pixel = getattr(viewport, "_world_to_pixel", None)
    if not callable(world_to_pixel):
        return None
    state = _guide_snapshot(app)
    candidates = []
    for group, parent, index in _walk_dimension_groups(scene):
        data = (getattr(group, "ext", None) or {}).get(KEY)
        if not isinstance(data, dict):
            continue
        try:
            geometry = _start_drag_geometry(
                state, _options_from_data(data))
        except Exception:
            continue
        for grab in geometry["grab_points"]:
            pixel = world_to_pixel(grab)
            if pixel is None:
                continue
            distance = math.hypot(x - float(pixel[0]),
                                  y - float(pixel[1]))
            if distance <= START_DRAG_HIT_PIXELS:
                candidates.append(
                    (distance, group, parent, index, data, geometry))
    if not candidates:
        return None
    _distance, group, parent, index, data, geometry = min(
        candidates, key=lambda item: item[0])
    return group, parent, index, data, geometry


class _DragStartPointTool(Tool):
    name = "Drag Special Dimension Start Point"
    shortcut = None
    description = ("Drag the start arrow of a generated dimension "
                   "along its reference object.")
    uses_snap = False

    def __init__(self, app):
        self.app = app
        self._target = None
        self._last_world = None
        self._start_screen = None
        self._last_screen = None

    def on_activate(self, viewport) -> None:
        self._forget()

    def on_deactivate(self, viewport) -> None:
        self._forget()

    def on_click(self, ctx: ToolContext) -> None:
        self._target = _dimension_start_hit(
            self.app, ctx.viewport.scene, ctx.viewport,
            ctx.screen.x(), ctx.screen.y())
        if self._target is None:
            self._forget()
            ctx.viewport.flash_status(
                "Click near the start arrow of a special dimension "
                "to drag it along its reference object.", 3000)
            return
        self._last_world = QVector3D(ctx.world)
        self._start_screen = (ctx.screen.x(), ctx.screen.y())
        self._last_screen = self._start_screen
        ctx.viewport.flash_status(
            "Drag the start point along the reference object.", 3000)

    def on_hover(self, ctx: ToolContext) -> None:
        if self._target is None:
            return
        self._last_world = QVector3D(ctx.world)
        self._last_screen = (ctx.screen.x(), ctx.screen.y())

    def on_release(self, viewport) -> None:
        target = self._target
        last = self._last_world
        start_screen = self._start_screen
        last_screen = self._last_screen
        self._forget()
        if (
            target is None
            or last is None
            or start_screen is None
            or last_screen is None
            or math.hypot(
                last_screen[0] - start_screen[0],
                last_screen[1] - start_screen[1],
            ) < 2.0
        ):
            return
        try:
            _drag_dimension_start(self.app, viewport, target, last)
        except Exception as exc:
            log.exception("Could not drag special-dimension start point")
            QMessageBox.critical(
                None, "Drag Special Dimension Start Point", str(exc))

    def on_cancel(self, viewport) -> None:
        self._forget()
        viewport.update()

    def _forget(self) -> None:
        self._target = None
        self._last_world = None
        self._start_screen = None
        self._last_screen = None


def _options_from_data(data):
    """Rebuild options from a stored group, legacy-safe."""
    data = data if isinstance(data, dict) else {}
    raw = dict(data.get("options", {})) if isinstance(
        data.get("options"), dict) else {}
    legacy = not any(key in raw for key in (
        "start_pattern", "end_pattern", "line_width", "leader_shape"))
    raw["mode"] = data.get("mode", raw.get("mode"))
    raw["guide_refs"] = data.get("guide_refs", raw.get("guide_refs", []))
    raw["line_uids"] = data.get("line_uids", raw.get("line_uids", []))
    source_uids = list(data.get("source_uids", []))
    if raw["mode"] in {MODE_ARC_LENGTH, MODE_ARC_RADIUS, MODE_ARC_ANGLE}:
        raw["arc_uid"] = raw.get("arc_uid") or (
            source_uids[0] if source_uids else None)
    if raw["mode"] in {MODE_CIRCLE_RADIUS, MODE_CIRCLE_DIAMETER}:
        raw["circle_uid"] = raw.get("circle_uid") or (
            source_uids[0] if source_uids else None)
    raw["layer"] = data.get("layer", raw.get("layer", DEFAULT_LAYER))
    return _clean_options(raw, legacy=legacy)


def _make_group(state: dict, options: dict, camera) -> Group:
    legacy = isinstance(options, dict) and not any(
        key in options for key in ("start_pattern", "end_pattern",
                                   "line_width", "leader_shape"))
    options = _clean_options(options, legacy=legacy)
    mode = options["mode"]
    arcs_by_uid = {arc["uid"]: arc for arc in state["arcs"]}
    lines_by_uid = {line["uid"]: line for line in state["lines"]}
    right, up, normal = _view_basis(options["view"], camera)
    height = options["height"]
    extrusion = options["extrusion"]
    offset = options["offset"]
    text_offset = _vector(options["text_offset"])
    color = None if options["color_mode"] == "layer" else tuple(
        options["color"])
    line_width = options["line_width"] or max(height * 0.025, 0.0005)
    line_height = options["line_height"] or line_width
    mesh = Mesh()
    show_lines = options["show_lines"]

    def add_beam(start, end):
        if show_lines:
            _add_beam(mesh, start, end, line_width, color, line_height,
                      up, normal)

    def add_polyline(points, closed=False):
        if show_lines:
            _add_polyline(mesh, points, line_width, color, closed,
                          line_height, up, normal)

    def add_center_mark(center):
        if show_lines:
            _add_center_mark(mesh, center, right, up, height * 0.32,
                             line_width, color, line_height, normal)

    source_uids = []
    points_for_label = []
    perimeter_anchor = None
    dimension_anchor = None
    # The label keeps its historical anchor, so dragging the
    # start point never moves the text; only the leader origin
    # (and the start arrow) follows the dragged point.
    label_anchor = None
    leader_anchor = None
    object_center = None
    # Terminal symbol anchors: (tip, inward direction).
    start_terminal = None
    end_terminal = None

    if mode == MODE_PERIMETER:
        selected_lines = []
        selected_arcs = []
        for kind, uid in options["guide_refs"]:
            if kind == "line" and uid in lines_by_uid:
                selected_lines.append(lines_by_uid[uid])
            elif kind == "arc" and uid in arcs_by_uid:
                selected_arcs.append(arcs_by_uid[uid])
        loops = _selected_perimeter_loops(
            selected_lines, selected_arcs, options["include_holes"],
            options.get("close_tolerance", 0.005))
        value = sum(loop["length"] for loop in loops)
        for loop in loops:
            add_polyline(loop["points"], closed=True)
            if perimeter_anchor is None and len(loop["points"]) > 1:
                perimeter_anchor = (loop["points"][0]
                                    + loop["points"][1]) * 0.5
                tangent = loop["points"][1] - loop["points"][0]
                if tangent.length() > 1e-12:
                    # A closed perimeter has no measured end: the
                    # start symbol sits at this anchor and the end
                    # symbol is placed at the text end of the
                    # leader below, never both at the origin.
                    start_terminal = (perimeter_anchor, _unit(tangent))
            points_for_label.extend(loop["points"])
            source_uids.extend(loop["uids"])
        param = options.get("start_point")
        if isinstance(param, dict) and loops:
            # Slide along the loop segments and sampled arcs:
            # the start arrow and the leader origin move to the
            # dragged point, the measured perimeter and the
            # label anchor stay exactly as they were.
            fraction, _dragged = _start_fraction(options, 0.0)
            dragged_point, _tangent = _perimeter_point_at(
                loops, param.get("loop", 0), fraction)
            label_anchor = perimeter_anchor
            perimeter_anchor = dragged_point
            leader_anchor = dragged_point
        measurement = _format_length(value, options["decimals"],
                                     options["show_unit"])
    elif mode in {MODE_ARC_LENGTH, MODE_ARC_RADIUS, MODE_ARC_ANGLE}:
        arc = arcs_by_uid.get(options.get("arc_uid"))
        if arc is None:
            raise ValueError("Select an available continuous arc.")
        source_uids = [arc["uid"]]
        arc_points = _arc_points(arc)
        center = _vector(arc["center"])
        radius = float(arc["radius"])
        middle = _point_on_arc(arc, float(arc["a0"])
                               + float(arc["sweep"]) * 0.5)
        points_for_label = arc_points
        object_center = center
        arc_start, arc_end = _arc_start_end(arc)
        sweep_sign = 1.0 if float(arc["sweep"]) >= 0 else -1.0

        def tangent_at(angle):
            u = _unit(_vector(arc["u"]))
            v = _unit(_vector(arc["v"]))
            return _unit((-u * math.sin(angle) + v * math.cos(angle))
                         * sweep_sign)

        # Dragged start point: a fraction along the sweep,
        # clamped to its ends. Sliding it changes neither the
        # measured value nor the label anchor; the end arrow
        # stays at the measured end.
        default_fraction = 0.5 if mode == MODE_ARC_RADIUS else 0.0
        start_fraction, start_dragged = _start_fraction(
            options, default_fraction)
        start_angle = float(arc["a0"]) + float(
            arc["sweep"]) * start_fraction
        start_point = _point_on_arc(arc, start_angle)
        if mode == MODE_ARC_LENGTH:
            value = _arc_length(arc)
            add_polyline(arc_points)
            measurement = _format_length(value, options["decimals"],
                                         options["show_unit"])
            start_terminal = (start_point, tangent_at(start_angle))
            end_terminal = (arc_end, -tangent_at(
                float(arc["a0"]) + float(arc["sweep"])))
            # The communication line to the text starts on the
            # arc itself, at its midpoint -- never at the chord
            # centroid inside the arc. Once the start point is
            # dragged, the leader origin follows it along the
            # arc instead; the label stays anchored as before.
            dimension_anchor = middle
            label_anchor = middle
            if start_dragged:
                leader_anchor = start_point
            points_for_label = [middle]
        elif mode == MODE_ARC_RADIUS:
            # The centre is fixed; the radius point slides
            # along the arc and the beam, both arrows and the
            # leader origin follow it.
            add_polyline(arc_points)
            add_beam(center, start_point)
            add_center_mark(center)
            measurement = _format_length(radius, options["decimals"],
                                         options["show_unit"])
            points_for_label = [middle]
            dimension_anchor = middle
            label_anchor = middle
            leader_anchor = start_point
            start_terminal = (center, _unit(start_point - center))
            end_terminal = (start_point, _unit(center - start_point))
        else:
            value = float(arc["sweep"])
            add_polyline(arc_points)
            measurement = _format_angle(value, options["angle_style"],
                                        options["decimals"])
            start_terminal = (start_point, tangent_at(start_angle))
            end_terminal = (arc_end, -tangent_at(
                float(arc["a0"]) + float(arc["sweep"])))
            if start_dragged:
                leader_anchor = start_point
    elif mode in {MODE_CIRCLE_RADIUS, MODE_CIRCLE_DIAMETER}:
        circle = arcs_by_uid.get(options.get("circle_uid"))
        if circle is None or abs(abs(float(circle["sweep"])) - TAU) > 1e-6:
            raise ValueError("Select a full-circle continuous guide.")
        source_uids = [circle["uid"]]
        center = _vector(circle["center"])
        start = _point_on_arc(circle, float(circle["a0"]))
        # Dragged start point: a fraction of the turn around
        # the circumference, wrapping freely. The label stays
        # anchored at the historical start; a diameter's
        # opposite end follows through the centre.
        start_fraction, _start_dragged = _start_fraction(options, 0.0)
        start_angle = float(circle["a0"]) + TAU * start_fraction
        start_point = _point_on_arc(circle, start_angle)
        circle_points = _arc_points(circle)[:-1]
        add_polyline(circle_points, closed=True)
        object_center = center
        label_anchor = start
        leader_anchor = start_point
        if mode == MODE_CIRCLE_RADIUS:
            add_beam(center, start_point)
            measured_value = float(circle["radius"])
            start_terminal = (center, _unit(start_point - center))
            end_terminal = (start_point, _unit(center - start_point))
        else:
            opposite = _point_on_arc(circle, start_angle + math.pi)
            add_beam(start_point, opposite)
            measured_value = float(circle["radius"]) * 2.0
            start_terminal = (start_point, _unit(opposite - start_point))
            end_terminal = (opposite, _unit(start_point - opposite))
        add_center_mark(center)
        points_for_label = [start]
        measurement = _format_length(measured_value, options["decimals"],
                                     options["show_unit"])
    elif mode == MODE_LINE_ANGLE:
        selected = [lines_by_uid.get(uid) for uid in options["line_uids"]]
        if any(line is None for line in selected):
            raise ValueError("Choose two available guide lines.")
        vertex, first, second = _line_intersection(selected)
        radius = max(height * 3.0, abs(offset) * 0.4)
        angle_points, angle = _angle_arc_points(vertex, first, second, radius)
        add_beam(_vector(selected[0]["a"]), _vector(selected[0]["b"]))
        add_beam(_vector(selected[1]["a"]), _vector(selected[1]["b"]))
        add_polyline(angle_points)
        add_center_mark(vertex)
        points_for_label = [angle_points[len(angle_points) // 2]]
        object_center = vertex
        if len(angle_points) > 2:
            start_terminal = (angle_points[0],
                              _unit(angle_points[1] - angle_points[0]))
            end_terminal = (angle_points[-1],
                            _unit(angle_points[-2] - angle_points[-1]))
            param = options.get("start_point")
            if isinstance(param, dict):
                # Slide along the first guide, clamped to its
                # segment on the measured side of the vertex.
                # The angle arc and the end arrow stay as drawn;
                # the start arrow keeps the arc tangent and the
                # leader origin follows the dragged point.
                _vertex, _first, _second, low, high = \
                    _line_angle_start_range(selected)
                distance = max(low, min(high, float(param["value"])))
                start_point = vertex + first * distance
                axis = _unit(QVector3D.crossProduct(first, second))
                tangent = _unit(QVector3D.crossProduct(axis, first))
                start_terminal = (start_point, tangent)
                leader_anchor = start_point
        source_uids = [line["uid"] for line in selected]
        measurement = _format_angle(angle, options["angle_style"],
                                    options["decimals"])
    else:
        raise ValueError(f'Unknown special dimension "{mode}".')

    if not points_for_label:
        raise ValueError("Could not determine a label position for this dimension.")
    if object_center is None:
        object_center = sum(points_for_label, QVector3D()) / len(
            points_for_label)
    anchor = perimeter_anchor if perimeter_anchor is not None else (
        dimension_anchor if dimension_anchor is not None else sum(
            points_for_label, QVector3D()) / len(points_for_label))
    if label_anchor is None:
        label_anchor = anchor
    if leader_anchor is None:
        leader_anchor = anchor
    # Whole-leader displacement: the leader origin and the
    # start symbol shift by the stored vector, and the label
    # centre below shifts by the same vector, so text, leader
    # line and start point keep their relative geometry and
    # the measured value is unchanged. The measured outline
    # and the end symbol at the measured extremity stay put
    # (a perimeter end symbol follows the text, as before).
    # The outward offset direction is still read from the
    # undisplaced label anchor, so the shift is exact.
    leader_offset = _leader_offset(options)
    leader_anchor = leader_anchor + leader_offset
    if start_terminal is not None:
        start_terminal = (start_terminal[0] + leader_offset,
                          start_terminal[1])
    # Offset sign from the object: positive outside, negative
    # inside, measured from the object centre in the plane.
    # The offset moves within the reference plane through the
    # anchor only: no lift along the plane normal is added,
    # so the text, the leader continuation and a perimeter
    # end arrow or dot keep the anchor depth in that plane
    # instead of floating at a separate height above it. An
    # explicit text displacement (drag or Move X/Y/Z) is
    # still honoured exactly as stored.
    outward = label_anchor - object_center
    outward -= normal * QVector3D.dotProduct(outward, normal)
    outward = _unit(outward) if outward.length() > 1e-9 else up
    label_center = (label_anchor + outward * offset + text_offset
                    + leader_offset)

    prefix = options["prefix"]
    first_line = (prefix + measurement) if prefix else measurement
    lines = first_line.split("\n")
    if options["note_text"]:
        lines.extend(options["note_text"].split("\n"))
    label = "\n".join(lines)
    measured, text_width, block_height = _measure_text_block(
        lines, height, extrusion, options["font"])

    end_pattern = options["end_pattern"]
    text_pattern = end_pattern if end_pattern in (
        FRAME_PATTERNS | EMBRACE_PATTERNS) else "none"
    layout = _symbol_layout(
        text_pattern, text_width, block_height, options["text_margin"],
        options["symbol_scale"], options["frame_fill_clearance"])
    actual_center = _text_block_actual_center(
        label_center, right, up, text_width, block_height,
        options["text_justification"])
    # Anchor bounds exclude the underline extension: the
    # bottom anchors are placed on the underline itself by
    # _end_arrow_anchor_point, not below it.
    bounds = _text_box_bounds(
        text_pattern, layout, text_width, block_height,
        {**options, "underline_text_box": False}, height)
    underline_segment = _underline_segment(
        actual_center, right, up, text_pattern, layout, text_width,
        block_height, options, height)
    # Leader from the measured anchor to the text. Its
    # continuation terminates at the chosen end-arrow anchor
    # on the text box (on the underline for the bottom
    # anchors, or at the underline crossing when the leader
    # would cross it to reach a top or middle anchor) --
    # never at the text centre behind the glyphs. A
    # perimeter open/closed dot instead terminates the
    # leader at the dot centre, placed by the first-line
    # dot criterion; the measured end arrows of the other
    # modes stay at their measured extremity either way.
    perimeter_dot = (
        mode == MODE_PERIMETER
        and end_pattern in {"open_dot", "closed_dot"})
    if perimeter_dot:
        leader_target = _perimeter_dot_center(
            actual_center, right, up, bounds, block_height, height,
            options)
    else:
        leader_target = _leader_text_target(
            leader_anchor, actual_center, right, up, bounds,
            underline_segment, options["end_arrow_position"])
    leader_points = []
    if show_lines:
        leader_points = _add_leader_line(
            mesh, leader_anchor, leader_target, options, color,
            line_width, line_height, right, up, normal)

    _width, _bh, actual_center = _add_text_block(
        mesh, measured, label_center, right, up, normal, height,
        extrusion, options["font"], color, options["text_justification"])
    if text_pattern != "none":
        _add_text_symbol(mesh, actual_center, right, up, normal,
                         text_pattern, layout, height, color,
                         max(line_height, extrusion), options,
                         text_width=text_width)
    _add_text_box_underline(
        mesh, actual_center, right, up, normal, text_pattern, layout,
        text_width, block_height, options, height, color,
        max(line_height, extrusion))

    if mode == MODE_PERIMETER and perimeter_anchor is not None:
        # Start at the measured origin, end at the text: the
        # two symbols follow the leader (curve tangents when
        # tangential) instead of overlapping at the origin.
        if len(leader_points) >= 2:
            start_direction = _unit(leader_points[1] - leader_points[0])
            end_direction = _unit(leader_points[-1] - leader_points[-2])
        else:
            start_direction = _unit(leader_target - leader_anchor)
            end_direction = start_direction
        if start_direction.length() <= 1e-9:
            start_direction = right
        if end_direction.length() <= 1e-9:
            end_direction = start_direction
        start_terminal = (leader_anchor, start_direction)
        if perimeter_dot:
            # The leader target already is the dot centre,
            # left of the text at first-line height; the
            # stored tip of a dot is its centre.
            end_terminal = (leader_target, -end_direction)
        else:
            # The tip reaches the chosen anchor (the
            # underline itself for a bottom anchor, or the
            # underline crossing that terminated the leader),
            # then backs off along the approach by the chosen
            # end arrow distance.
            end_tip = leader_target - end_direction * options[
                "end_arrow_text_distance"]
            end_terminal = (end_tip, -end_direction)

    # Terminal patterns. Frame/embrace end pattern wraps text;
    # other end patterns sit at the measured end terminal, or
    # at the text end for a perimeter.
    if show_lines and start_terminal is not None:
        tip, inward = start_terminal
        _add_pattern(mesh, tip, inward, up, normal,
                     options["start_pattern"], height, color, line_height,
                     options, options["start_arrow_normal_plane"])
    if show_lines and end_terminal is not None \
            and text_pattern == "none":
        tip, inward = end_terminal
        _add_pattern(mesh, tip, inward, up, normal, end_pattern,
                     height, color, line_height, options,
                     options["end_arrow_normal_plane"])

    layer_name = options["layer"]
    group = Group(mesh, name=f"3D {lines[0]}"[:60])
    group.layer = None if layer_name == DEFAULT_LAYER else layer_name
    stored_options = {key: copy.deepcopy(value)
                      for key, value in options.items()
                      if key not in {"guide_refs", "line_uids"}}
    group.ext = {KEY: {
        "version": 1,
        "mode": mode,
        "source_uids": source_uids,
        "options": stored_options,
        "guide_refs": options["guide_refs"],
        "line_uids": options["line_uids"],
        "layer": layer_name,
        "label": label,
        "label_center": [label_center.x(), label_center.y(),
                         label_center.z()],
        "label_right": [right.x(), right.y(), right.z()],
        "label_up": [up.x(), up.y(), up.z()],
        "label_width": text_width,
    }}
    return group


def _notify(viewport) -> None:
    notify = getattr(viewport, "notify_scene_changed", None)
    if callable(notify):
        notify()
    viewport.update()


def _execute(viewport, command) -> None:
    viewport.history.execute(command)
    error = getattr(viewport.history, "last_error", None)
    if error:
        raise RuntimeError(error)
    _notify(viewport)


def _walk_dimension_groups(scene):
    def walk(container):
        for index, group in enumerate(list(container or [])):
            yield group, container, index
            yield from walk(getattr(group, "children", None) or [])
    yield from walk(getattr(scene, "groups", []) or [])


def _selected_dimension_groups(scene):
    """Selected special-dimension groups, by identity or uid."""
    selection = list(getattr(scene, "selection", []) or [])
    selected_ids = {id(item) for item in selection}
    selected_uids = {getattr(item, "uid", None) for item in selection}
    result = []
    for group, parent, index in _walk_dimension_groups(scene):
        data = (getattr(group, "ext", None) or {}).get(KEY)
        if not isinstance(data, dict):
            continue
        if id(group) in selected_ids or getattr(group, "uid", None) \
                in selected_uids:
            result.append((group, parent, index, data))
    return result


def _rebuild_dimension(app, viewport, target, options) -> None:
    group, parent, index, _data = target
    state = _guide_snapshot(app)
    updated = _make_group(state, options,
                          getattr(viewport, "camera", None))
    _execute(viewport, _ReplaceGroupsCommand(
        viewport.scene, [(parent, group, updated, index)]))


def _move_dimension_text(app, viewport, target, delta: QVector3D) -> None:
    """Text only: shift the text displacement, nothing else."""
    _group, _parent, _index, data = target
    options = _options_from_data(data)
    text_offset = _vector(options["text_offset"]) + delta
    options["text_offset"] = [text_offset.x(), text_offset.y(),
                              text_offset.z()]
    _rebuild_dimension(app, viewport, target, options)


def _move_dimension_start_point(app, viewport, target,
                                delta: QVector3D) -> None:
    """Start point only: numeric move along the reference object.

    The current start point plus the Move X/Y/Z delta is
    projected back onto the reference geometry with the same
    projector Drag start point uses, and stored as the same
    start point parameter, so the point stays on the measured
    object (clamped to an arc sweep or guide segment, nearest
    point on a perimeter loop) and the text does not move.
    """
    _group, _parent, _index, data = target
    options = _options_from_data(data)
    state = _guide_snapshot(app)
    geometry = _start_drag_geometry(state, options)
    param = geometry["project"](geometry["point"] + delta)
    if param is None:
        raise ValueError(
            "The start point could not be placed on its "
            "reference object.")
    options["start_point"] = param
    _rebuild_dimension(app, viewport, target, options)


def _move_dimension_whole_leader(app, viewport, target,
                                 delta: QVector3D) -> None:
    """Whole leader: text, leader and start point shift together.

    Only the stored whole-leader displacement grows by the
    delta; the text displacement and the start point parameter
    on the reference object are untouched, so the relative
    geometry of text, leader line and start point and the
    measured value are preserved.
    """
    _group, _parent, _index, data = target
    options = _options_from_data(data)
    leader_offset = _leader_offset(options) + delta
    options["leader_offset"] = [leader_offset.x(), leader_offset.y(),
                                leader_offset.z()]
    _rebuild_dimension(app, viewport, target, options)


def _move_dimension(app, viewport, target, delta: QVector3D,
                    mode: str) -> None:
    """Apply a numeric Move X/Y/Z to the chosen target."""
    if mode == "whole_leader":
        _move_dimension_whole_leader(app, viewport, target, delta)
    elif mode == "start_point_only":
        _move_dimension_start_point(app, viewport, target, delta)
    else:
        _move_dimension_text(app, viewport, target, delta)


def activate_dimension_text_move(app) -> None:
    viewport = app.viewport
    try:
        viewport.set_active_tool(_MoveDimensionTextTool(app))
        viewport.setFocus()
        viewport.flash_status(
            "Drag a special-dimension text label to reposition it.", 4000)
    except Exception as exc:
        log.exception("Could not activate dimension-text movement")
        QMessageBox.critical(None, "Move Special Dimension Text", str(exc))


def _drag_dimension_start(app, viewport, target, world) -> None:
    """Store the dragged start point and rebuild the dimension.

    The pointer is projected onto the reference geometry, so
    the start arrow lands exactly on the object it measures;
    a projection that does not move the point is ignored.
    """
    group, parent, index, data, geometry = target
    param = geometry["project"](world)
    if param is None:
        return
    options = _options_from_data(data)
    options["start_point"] = param
    state = _guide_snapshot(app)
    moved = _start_drag_geometry(state, options)["point"]
    if (moved - geometry["point"]).length() <= 1e-9:
        return
    updated = _make_group(state, options,
                          getattr(viewport, "camera", None))
    _execute(viewport, _ReplaceGroupsCommand(
        viewport.scene, [(parent, group, updated, index)]))


def activate_dimension_start_drag(app) -> None:
    viewport = app.viewport
    try:
        viewport.set_active_tool(_DragStartPointTool(app))
        viewport.setFocus()
        viewport.flash_status(
            "Drag the start arrow of a special dimension along "
            "its reference object.", 4000)
    except Exception as exc:
        log.exception("Could not activate start point drag")
        QMessageBox.critical(
            None, "Drag Special Dimension Start Point", str(exc))


def create_special_dimensions(app, selected_guides=(), panel=None,
                              options=None) -> None:
    """Create from the panel, the only configuration field."""
    viewport = app.viewport
    scene = viewport.scene
    try:
        if panel is not None and options is None:
            panel.create_dimension()
            return
        state = _guide_snapshot(app)
        if not state["arcs"] and not state["lines"]:
            raise ValueError(
                "There are no continuous guide lines or arcs to measure.")
        if options is None:
            raise ValueError(
                "Open the Special Dimensions panel to configure and "
                "create the dimension.")
        options = _clean_options(options)
        group = _make_group(state, options,
                            getattr(viewport, "camera", None))
        _execute(viewport, _InsertGroupsCommand(
            scene, [group], options.get("show_frame", True)))
    except Exception as exc:
        log.exception("Could not create special 3D dimension")
        QMessageBox.critical(None, "Special 3D Dimensions", str(exc))




def convert_selected_edges_to_guides(app, panel=None) -> None:
    viewport = app.viewport
    try:
        selection = list(viewport.scene.selection)
        if not selection:
            raise ValueError("Select model edges or faces in the viewport first.")

        edge_segments = []
        face_edge_counts = {}
        face_edge_segments = {}
        unsupported = []
        for item in selection:
            if isinstance(item, Edge):
                edge_segments.append(
                    _selected_edge_world_endpoints(viewport.scene, item)
                )
            elif isinstance(item, Face):
                for loop in _selected_face_world_loops(viewport.scene, item):
                    for index, start in enumerate(loop):
                        end = loop[(index + 1) % len(loop)]
                        key = tuple(sorted((_point_key(start), _point_key(end))))
                        face_edge_counts[key] = face_edge_counts.get(key, 0) + 1
                        face_edge_segments[key] = (start, end)
            else:
                unsupported.append(item)
        if unsupported:
            raise ValueError(
                "Select model edges and/or faces only. Groups and other "
                "selection types cannot be converted directly."
            )
        edge_segments.extend(
            segment
            for key, segment in face_edge_segments.items()
            if face_edge_counts[key] == 1
        )
        if not edge_segments:
            raise ValueError("The selection contains no convertible boundary edges.")

        state = _guide_snapshot(app)
        arcs = []
        lines = []
        next_arc = len(state["arcs"]) + 1
        next_line = len(state["lines"]) + 1
        for points, closed in _edge_paths(edge_segments):
            path_arcs, path_lines = _guides_from_path(
                points, closed, next_arc, next_line
            )
            arcs.extend(path_arcs)
            lines.extend(path_lines)
            next_arc += len(path_arcs)
            next_line += len(path_lines)
        if not arcs and not lines:
            raise ValueError("No guide lines or arcs could be built from the selection.")
        state["arcs"].extend(arcs)
        state["lines"].extend(lines)
        _store_guides(app, state)
        if panel is not None:
            panel.refresh()
        viewport.flash_status(
            f"Created {len(arcs)} guide arc(s) and {len(lines)} guide line(s).",
            3000,
        )
        viewport.update()
    except Exception as exc:
        log.exception("Could not convert selected edges to guide lines")
        QMessageBox.critical(None, "Special 3D Dimensions", str(exc))


def update_special_dimensions(app, panel=None, panel_options=None):
    """Update selected with panel settings, else each with its own.

    Orphan dimensions (deleted guide) are skipped and reported;
    they never block the valid ones.
    """
    viewport = app.viewport
    scene = viewport.scene
    try:
        state = _guide_snapshot(app)
        selected = _selected_dimension_groups(scene)
        targets = selected or [
            (group, parent, index, data)
            for group, parent, index in _walk_dimension_groups(scene)
            for data in [(getattr(group, "ext", None) or {}).get(KEY)]
            if isinstance(data, dict) and data.get("version") == 1]
        if not targets:
            raise ValueError("No special 3D dimension groups were found.")
        replacements = []
        orphans = []
        for group, parent, index, data in targets:
            options = _options_from_data(data)
            if selected and panel_options is not None:
                # Apply every panel preference; content (mode,
                # guides, prefix, note, text displacement,
                # start point, whole-leader displacement) stays.
                panel_clean = _clean_options(panel_options)
                for key in _STYLE_KEYS:
                    options[key] = copy.deepcopy(panel_clean[key])
                options = _clean_options(options)
            try:
                updated = _make_group(
                    state, options, getattr(viewport, "camera", None))
            except Exception as exc:
                orphans.append(f"{getattr(group, 'name', 'Dimension')}: {exc}")
                continue
            replacements.append((parent, group, updated, index))
        if replacements:
            _execute(viewport, _ReplaceGroupsCommand(scene, replacements))
        message = f"Updated {len(replacements)} special dimension(s)."
        if orphans:
            message += " Skipped orphan(s): " + "; ".join(orphans)
        if panel is not None:
            panel.status.setText(message)
        try:
            viewport.flash_status(message, 5000)
        except Exception:
            pass
        if not replacements:
            raise ValueError(message)
        return len(replacements), orphans
    except Exception as exc:
        log.exception("Could not update special 3D dimensions")
        QMessageBox.critical(None, "Update Special 3D Dimensions", str(exc))
        return 0, [str(exc)]


def setup(app) -> None:
    panel = _GuidePanel(app)
    app.add_panel("Special Dimensions", panel)
    app.add_overlay(
        lambda viewport, painter: _draw_guides(app, viewport, painter, panel))
    app.add_menu_action(
        "Convert Selected Edges/Faces to Guides",
        lambda: convert_selected_edges_to_guides(app, panel),
        tip="Convert selected model edges/faces, including segmented arcs, to guides.")
    app.add_menu_action(
        "Create Special 3D Dimension",
        lambda: create_special_dimensions(
            app, panel.selected_guides(), panel),
        tip=("Create GLB-exportable perimeter, arc length/radius, circle "
             "radius/diameter, and angle dimensions from continuous guides."))
    app.add_menu_action(
        "Move Special Dimension Text",
        lambda: activate_dimension_text_move(app),
        tip="Drag the label of a generated dimension to move it in the viewport.")
    app.add_menu_action(
        "Drag Special Dimension Start Point",
        lambda: activate_dimension_start_drag(app),
        tip=("Drag the start arrow of a generated dimension along "
             "its reference object: perimeter loop, arc, circle "
             "circumference or first guide line."))
    app.add_menu_action(
        "Update Special 3D Dimensions",
        lambda: update_special_dimensions(app, panel, panel.options()),
        tip="Refresh special dimensions from their current continuous guides.")
    log.info("Special 3D Dimensions extension loaded (key=%s)",
             getattr(app, "key", "?"))
