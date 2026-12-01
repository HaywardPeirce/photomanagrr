"""Where a point on the photo lands on each of its versions.

Face boxes are stored against the upright original -- the original file
turned the way its EXIF orientation says to show it -- and mapped to
whichever version is shown, so they survive rotating, cropping, restoring an
earlier version and converting again. A box (or the part of it) a crop cut
away is simply not shown on that version.

A version's frame is a list of steps from the upright original to its
pixels, applied in order, all in normalized 0..1 coordinates:
  ("orient", code)  an EXIF orientation (1-8), as if displaying stored pixels
  ("rotate", deg)   clockwise, like the rotate edit op
  ("crop", x, y, w, h)  like the crop edit op
Every step keeps boxes axis-aligned, so a box maps corner to corner.

Pure functions only (no database), so migrations can use them too."""

import json

Box = tuple[float, float, float, float]  # x, y, w, h
Step = tuple

RAW_FORMATS = {"DNG", "CR2", "NEF", "ARW"}

# Maps a point in stored pixels to where it shows once the EXIF orientation
# is applied (as Pillow's ImageOps.exif_transpose does).
_ORIENT = {
    1: lambda x, y: (x, y),
    2: lambda x, y: (1 - x, y),
    3: lambda x, y: (1 - x, 1 - y),
    4: lambda x, y: (x, 1 - y),
    5: lambda x, y: (y, x),
    6: lambda x, y: (1 - y, x),
    7: lambda x, y: (1 - y, 1 - x),
    8: lambda x, y: (y, 1 - x),
}
# 6 (90 clockwise) and 8 (90 counter-clockwise) undo each other; the rest
# undo themselves.
_ORIENT_INVERSE = {1: 1, 2: 2, 3: 3, 4: 4, 5: 5, 6: 8, 7: 7, 8: 6}

_ORIENTATION_NAMES = {
    "horizontal (normal)": 1,
    "mirror horizontal": 2,
    "rotate 180": 3,
    "mirror vertical": 4,
    "mirror horizontal and rotate 270 cw": 5,
    "rotate 90 cw": 6,
    "mirror horizontal and rotate 90 cw": 7,
    "rotate 270 cw": 8,
}


def orientation_from_exif(exif_json: str | None) -> int:
    """The EXIF orientation recorded at scan time (exiftool gives a number or
    its name), or 1 when there's none."""
    if not exif_json:
        return 1
    try:
        value = json.loads(exif_json).get("Orientation")
    except (ValueError, AttributeError):
        return 1
    if isinstance(value, int) and value in _ORIENT:
        return value
    if isinstance(value, str):
        if value.isdigit() and int(value) in _ORIENT:
            return int(value)
        return _ORIENTATION_NAMES.get(value.strip().lower(), 1)
    return 1


def root_steps(unapplied_orientation: int) -> list[Step]:
    """Steps from the upright original to a version decoded straight from
    the original file. Versions made before orientation was applied at
    decode time kept the stored (un-turned) pixels, so they need the
    orientation undone."""
    if unapplied_orientation == 1:
        return []
    return [("orient", _ORIENT_INVERSE[unapplied_orientation])]


def op_steps(ops_json: str | None) -> list[Step] | None:
    """An edit's steps (colour ops don't move anything). None if it rotates
    by an angle that isn't a quarter turn, which these maps don't cover."""
    if not ops_json:
        return []
    steps: list[Step] = []
    for op in json.loads(ops_json):
        if op.get("op") == "rotate":
            degrees = float(op.get("degrees", 0))
            if degrees % 90 != 0:
                return None
            steps.append(("rotate", int(degrees) % 360))
        elif op.get("op") == "crop":
            steps.append(
                (
                    "crop",
                    float(op.get("x", 0.0)),
                    float(op.get("y", 0.0)),
                    float(op.get("w", 1.0)),
                    float(op.get("h", 1.0)),
                )
            )
    return steps


def _rotate(degrees: int, x: float, y: float) -> tuple[float, float]:
    for _ in range(degrees // 90 % 4):
        x, y = 1 - y, x
    return x, y


def _forward(step: Step, x: float, y: float) -> tuple[float, float]:
    kind = step[0]
    if kind == "orient":
        return _ORIENT[step[1]](x, y)
    if kind == "rotate":
        return _rotate(step[1], x, y)
    _, cx, cy, cw, ch = step
    return (x - cx) / cw, (y - cy) / ch


def _backward(step: Step, x: float, y: float) -> tuple[float, float]:
    kind = step[0]
    if kind == "orient":
        return _ORIENT[_ORIENT_INVERSE[step[1]]](x, y)
    if kind == "rotate":
        return _rotate(360 - step[1], x, y)
    _, cx, cy, cw, ch = step
    return cx + x * cw, cy + y * ch


def _map(box: Box, steps: list[Step], move) -> Box:
    x, y, w, h = box
    corners = [(x, y), (x + w, y + h)]
    for step in steps:
        corners = [move(step, cx, cy) for cx, cy in corners]
    (x0, y0), (x1, y1) = corners
    # Rounded well below a pixel, so 0.1 + 0.2 - 0.1 stays 0.2.
    return (
        round(min(x0, x1), 9),
        round(min(y0, y1), 9),
        round(abs(x1 - x0), 9),
        round(abs(y1 - y0), 9),
    )


def to_version(box: Box, steps: list[Step]) -> Box | None:
    """A box on the upright original, on the version with these steps:
    clipped to the version, or None if none of it is on it."""
    x, y, w, h = _map(box, steps, _forward)
    x0, y0 = max(x, 0.0), max(y, 0.0)
    x1, y1 = min(x + w, 1.0), min(y + h, 1.0)
    if x1 - x0 <= 1e-6 or y1 - y0 <= 1e-6:
        return None
    return round(x0, 9), round(y0, 9), round(x1 - x0, 9), round(y1 - y0, 9)


def from_version(box: Box, steps: list[Step]) -> Box:
    """A box drawn on the version with these steps, on the upright original."""
    return _map(box, list(reversed(steps)), _backward)
