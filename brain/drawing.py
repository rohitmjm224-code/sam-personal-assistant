"""
Sam - Sketches

Spots drawing requests, makes a model-written SVG drawing safe to show,
and saves sketches to a folder on this Mac.

Nothing the model writes is shown as-is. clean_svg() reads the drawing,
keeps only a short list of harmless shapes and settings, and writes a new
SVG from scratch.
"""

import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

SVG_NS = "http://www.w3.org/2000/svg"

MAX_BYTES = 60_000
MAX_ELEMENTS = 500
MAX_DEPTH = 12
MAX_TEXT = 200

DRAWABLE = {
    "path", "circle", "ellipse", "rect", "line", "polyline", "polygon",
    "text",
}
ALLOWED_TAGS = DRAWABLE | {
    "g", "tspan", "defs", "linearGradient", "radialGradient", "stop",
}

# Attribute names that may be kept. Everything else is dropped.
NUMBER_ATTRS = {
    "cx", "cy", "r", "rx", "ry", "x", "y", "x1", "y1", "x2", "y2",
    "width", "height", "offset", "dx", "dy", "fx", "fy",
    "stroke-width", "stroke-dashoffset", "stroke-miterlimit", "opacity",
    "fill-opacity", "stroke-opacity", "stop-opacity", "font-size",
}
WORD_ATTRS = {
    "stroke-linecap", "stroke-linejoin", "stroke-dasharray", "fill-rule",
    "clip-rule", "font-family", "font-weight", "font-style", "text-anchor",
    "dominant-baseline", "gradientUnits", "spreadMethod",
}
PAINT_ATTRS = {"fill", "stroke", "stop-color"}
TRANSFORM_ATTRS = {"transform", "gradientTransform"}

PATH_VALUE = re.compile(r"[MmLlHhVvCcSsQqTtAaZz0-9\s,.\-+eE]*")
POINTS_VALUE = re.compile(r"[0-9\s,.\-+eE]*")
TRANSFORM_VALUE = re.compile(r"[A-Za-z0-9\s,.()\-+]*")
NUMBER_VALUE = re.compile(r"[\w\s.,%+\-]*")
ID_VALUE = re.compile(r"[A-Za-z0-9_-]{1,40}")
URL_VALUE = re.compile(r"url\(#[A-Za-z0-9_-]{1,40}\)")
FORBIDDEN_IN_VALUES = (
    "javascript:", "data:", "http:", "https:", "<", ">", "\\",
    "expression(", "@import",
)


class _Count:
    def __init__(self):
        self.elements = 0
        self.drawable = 0


def _local(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else None


def _clean_text(text):
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text or "")
    return " ".join(text.split())[:MAX_TEXT]


def _safe_value(name, value):
    """Return the value if it is harmless for this attribute, else None."""
    value = value.strip()
    lowered = value.lower()

    if any(bad in lowered for bad in FORBIDDEN_IN_VALUES):
        # url(#id) is the one allowed form; it is checked below.
        if "url(" not in lowered:
            return None

    if "url(" in lowered:
        if name in PAINT_ATTRS and URL_VALUE.fullmatch(value):
            return value
        return None

    if name == "d":
        ok = len(value) <= 20_000 and PATH_VALUE.fullmatch(value)
    elif name == "points":
        ok = len(value) <= 20_000 and POINTS_VALUE.fullmatch(value)
    elif name in TRANSFORM_ATTRS:
        ok = len(value) <= 300 and TRANSFORM_VALUE.fullmatch(value)
    elif name == "id":
        ok = ID_VALUE.fullmatch(value)
    elif name in NUMBER_ATTRS:
        ok = len(value) <= 40 and NUMBER_VALUE.fullmatch(value)
    elif name in PAINT_ATTRS or name in WORD_ATTRS:
        ok = len(value) <= 200 and "url(" not in lowered
    else:
        ok = False

    return value if ok else None


def _allowed_name(name):
    return (
        name == "d" or name == "points" or name == "id"
        or name in NUMBER_ATTRS or name in WORD_ATTRS
        or name in PAINT_ATTRS or name in TRANSFORM_ATTRS
    )


def _write(element, state, depth):
    """Write one allowed element (and its allowed children) as SVG text."""
    if depth > MAX_DEPTH:
        raise ValueError("The drawing is nested too deeply.")

    tag = _local(element.tag)
    state.elements += 1

    if state.elements > MAX_ELEMENTS:
        raise ValueError("The drawing has too many parts.")

    if tag in DRAWABLE:
        state.drawable += 1

    attributes = ""

    for name, value in element.attrib.items():
        if "{" in name or not _allowed_name(name):
            continue
        safe = _safe_value(name, value)
        if safe is not None:
            attributes += f" {name}={quoteattr(safe)}"

    inner = ""
    holds_text = tag in {"text", "tspan"}

    if holds_text:
        inner += escape(_clean_text(element.text))

    for child in element:
        child_tag = _local(child.tag)
        in_svg = not child.tag.startswith("{") or child.tag.startswith(
            "{" + SVG_NS + "}"
        )

        if child_tag in ALLOWED_TAGS and in_svg:
            inner += _write(child, state, depth + 1)

        if holds_text:
            inner += escape(_clean_text(child.tail))

    if not inner:
        return f"<{tag}{attributes}/>"

    return f"<{tag}{attributes}>{inner}</{tag}>"


def _view_box(value):
    numbers = re.findall(r"-?\d+(?:\.\d+)?", value or "")

    if len(numbers) == 4:
        x, y, width, height = (float(n) for n in numbers)

        if 0 < width <= 10_000 and 0 < height <= 10_000:
            return x, y, width, height

    return 0.0, 0.0, 400.0, 400.0


def clean_svg(raw):
    """
    Turn model output into a safe SVG string, or raise ValueError.

    Scripts, images, links, styles, event handlers and anything outside a
    short allow-list of shapes are removed. A paper-coloured background is
    added so the drawing is readable in light and dark mode.
    """
    if not isinstance(raw, str):
        raise ValueError("No drawing was returned.")

    start, end = raw.find("<svg"), raw.rfind("</svg>")

    if start < 0 or end < start:
        raise ValueError("No SVG drawing was found.")

    text = raw[start:end + len("</svg>")]

    if len(text.encode("utf-8")) > MAX_BYTES:
        raise ValueError("The drawing is too large.")

    lowered = text.lower()

    if any(marker in lowered for marker in ("<!doctype", "<!entity", "<![cdata[")):
        raise ValueError("The drawing uses features that are not allowed.")

    try:
        root = ET.fromstring(text)
    except ET.ParseError as error:
        raise ValueError(f"The drawing is not valid SVG: {error}") from error

    if _local(root.tag) != "svg":
        raise ValueError("The drawing does not start with an svg element.")

    if root.tag.startswith("{") and not root.tag.startswith("{" + SVG_NS + "}"):
        raise ValueError("The drawing is not in the SVG namespace.")

    state = _Count()
    body = ""

    for child in root:
        child_tag = _local(child.tag)
        in_svg = not child.tag.startswith("{") or child.tag.startswith(
            "{" + SVG_NS + "}"
        )

        if child_tag in ALLOWED_TAGS and in_svg:
            body += _write(child, state, 1)

    if state.drawable == 0:
        raise ValueError("The drawing is empty.")

    x, y, width, height = _view_box(root.get("viewBox"))
    box = " ".join(f"{number:g}" for number in (x, y, width, height))
    paper = (
        f'<rect x="{x:g}" y="{y:g}" width="{width:g}" '
        f'height="{height:g}" fill="#fafafa"/>'
    )

    return (
        f'<svg xmlns="{SVG_NS}" viewBox="{box}" '
        f'preserveAspectRatio="xMidYMid meet">{paper}{body}</svg>'
    )


# ----------------------------------------------------------------------
# Spotting drawing requests
# ----------------------------------------------------------------------

_LEAD = (
    r"^\s*(?:(?:hey\s+)?sam\b[\s,.:!-]*)?"
    r"(?:(?:please|kindly)\s+)?"
    r"(?:(?:can|could|would|will)\s+you\s+(?:please\s+)?)?"
)
_SLASH = re.compile(r"^\s*/draw\b\s*(.*)$", re.IGNORECASE | re.DOTALL)
_DRAW = re.compile(
    _LEAD + r"(?:draw|sketch|doodle)\b[\s,:-]*(?:for\s+me\s+|me\s+)?(.*)$",
    re.IGNORECASE | re.DOTALL,
)
_MAKE = re.compile(
    _LEAD + r"(?:make|create|generate|give|show)\s+(?:me\s+)?(?:an?\s+)?"
    r"(?:sketch|drawing|diagram|doodle|illustration)\s*"
    r"(?:of|showing|for)?\s*(.*)$",
    re.IGNORECASE | re.DOTALL,
)
# "draw conclusions", "draw attention", "draw a card" and similar.
_NOT_DRAWING = re.compile(
    r"^(?:a\s+|an\s+|the\s+|some\s+)?(?:conclusions?|attention|blood|breath|"
    r"inspiration|lots|straws?|cards?|parallels?|comparisons?|distinctions?|"
    r"curtains?|comedy|line\s+between|lines?\s+between)\b",
    re.IGNORECASE,
)


def drawing_subject(message):
    """
    Return what to draw, "" if the user asked to draw without saying what,
    or None if the message is not a drawing request.
    """
    text = message or ""

    for pattern in (_SLASH, _DRAW, _MAKE):
        match = pattern.match(text)

        if match:
            subject = match.group(1).strip(" \t\n.?!,:;")
            subject = re.sub(r"\s+for me$", "", subject, flags=re.IGNORECASE)

            if _NOT_DRAWING.match(subject):
                return None

            return subject

    return None


# ----------------------------------------------------------------------
# Saving sketches
# ----------------------------------------------------------------------

def sketch_folder():
    configured = os.getenv("SAM_SKETCH_DIR")

    if configured:
        return Path(configured).expanduser()

    return Path.home() / "Pictures" / "Sam sketches"


def save_sketch(svg, title, open_file=True):
    """Save a cleaned sketch, open it on a Mac, and return its path."""
    folder = sketch_folder()
    folder.mkdir(parents=True, exist_ok=True)

    slug = re.sub(r"[^a-z0-9]+", "-", (title or "").lower()).strip("-")[:40]
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = folder / f"{stamp}-{slug or 'sketch'}.svg"
    path.write_text(svg, encoding="utf-8")

    if open_file and sys.platform == "darwin":
        subprocess.run(["open", str(path)], check=False)

    return path
