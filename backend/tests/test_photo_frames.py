import io

import numpy as np
import pytest
import tifffile
from PIL import Image, ImageOps

from app.services import image_service, photo_frames

W, H = 40, 20


def _marked(x: int, y: int) -> np.ndarray:
    arr = np.zeros((H, W, 3), dtype=np.float32)
    arr[y, x] = 1.0
    return arr


def _find(arr: np.ndarray) -> tuple[float, float]:
    y, x = np.argwhere(arr[..., 0] > 0.5)[0]
    h, w = arr.shape[:2]
    # Pixel centres, normalized.
    return (x + 0.5) / w, (y + 0.5) / h


def _close(a, b):
    assert a == pytest.approx(b, abs=1e-6)


@pytest.mark.parametrize("orientation", range(1, 9))
def test_orientation_point_maps_match_the_pixel_turns(orientation):
    """photo_frames' point maps, image_service's numpy turns and Pillow's
    exif_transpose all agree, for every EXIF orientation."""
    source = _marked(7, 3)
    point = _find(source)
    expected = photo_frames._ORIENT[orientation](*point)

    _close(_find(image_service._apply_orientation(source, orientation)), expected)

    im = Image.fromarray((source * 255).astype(np.uint8))
    exif = im.getexif()
    exif[274] = orientation
    buffer = io.BytesIO()
    im.save(buffer, format="PNG", exif=exif)
    turned = np.array(ImageOps.exif_transpose(Image.open(buffer))).astype(np.float32) / 255
    _close(_find(turned), expected)


def test_rotate_and_crop_steps_match_the_edit_ops():
    source = _marked(30, 4)
    ops = [{"op": "rotate", "degrees": 90}, {"op": "crop", "x": 0.5, "y": 0.5, "w": 0.5, "h": 0.5}]
    edited = image_service.apply_ops(source, ops)
    steps = photo_frames.op_steps(
        '[{"op": "rotate", "degrees": 90}, {"op": "crop", "x": 0.5, "y": 0.5, "w": 0.5, "h": 0.5}]'
    )
    x, y = _find(source)
    for step in steps:
        x, y = photo_frames._forward(step, x, y)
    _close(_find(edited), (x, y))


def test_boxes_round_trip_and_crop_away():
    steps = [("orient", 8), ("rotate", 90), ("crop", 0.1, 0.2, 0.5, 0.6)]
    box = (0.2, 0.3, 0.2, 0.25)
    on_version = photo_frames.to_version(box, steps)
    assert on_version is not None
    for got, want in zip(photo_frames.from_version(on_version, steps), box, strict=True):
        _close(got, want)
    # Entirely outside the crop: not on this version.
    assert photo_frames.to_version((0.9, 0.9, 0.05, 0.05), [("crop", 0, 0, 0.5, 0.5)]) is None
    # Partly outside: clipped to it.
    clipped = photo_frames.to_version((0.4, 0.4, 0.2, 0.2), [("crop", 0, 0, 0.5, 0.5)])
    for got, want in zip(clipped, (0.8, 0.8, 0.2, 0.2), strict=True):
        _close(got, want)


def test_orientation_from_exif_reads_numbers_and_names():
    assert photo_frames.orientation_from_exif('{"Orientation": 6}') == 6
    assert photo_frames.orientation_from_exif('{"Orientation": "Rotate 270 CW"}') == 8
    assert photo_frames.orientation_from_exif('{"Make": "Canon"}') == 1
    assert photo_frames.orientation_from_exif(None) == 1


def test_decoding_applies_exif_orientation(tmp_path):
    """A portrait camera JPEG (stored landscape, orientation 6) decodes
    upright, and so does a TIFF with the same tag."""
    im = Image.new("RGB", (W, H), "black")
    exif = im.getexif()
    exif[274] = 6
    jpeg = tmp_path / "portrait.jpg"
    im.save(jpeg, format="JPEG", exif=exif)
    assert image_service.decode_source(str(jpeg)).array.shape[:2] == (W, H)

    tiff = tmp_path / "portrait.tif"
    tifffile.imwrite(
        tiff,
        np.zeros((H, W, 3), dtype=np.uint16),
        photometric="rgb",
        extratags=[(274, "H", 1, 6, False)],
    )
    assert image_service.decode_source(str(tiff)).array.shape[:2] == (W, H)
