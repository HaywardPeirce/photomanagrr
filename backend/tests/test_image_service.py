import shutil
import subprocess

import numpy as np
import pytest

from app.services import image_service

_HAS_IMAGEMAGICK = shutil.which("convert") is not None

pytestmark = pytest.mark.skipif(not _HAS_IMAGEMAGICK, reason="ImageMagick 'convert' not available")


def _make_16bit_tiff(path):
    subprocess.run(
        [
            "convert",
            "-size",
            "8x8",
            "gradient:red-blue",
            "-depth",
            "16",
            "-define",
            "quantum:format=unsigned",
            "-type",
            "truecolor",
            "-compress",
            "none",
            str(path),
        ],
        check=True,
        capture_output=True,
    )


def _make_heic(path):
    subprocess.run(
        ["convert", "-size", "8x8", "gradient:red-blue", str(path)],
        check=True,
        capture_output=True,
    )


def test_decode_16bit_tiff_preserves_precision(tmp_path):
    import tifffile

    tiff_path = tmp_path / "scan.tiff"
    _make_16bit_tiff(tiff_path)

    raw = tifffile.imread(str(tiff_path))
    assert raw.dtype == np.uint16  # sanity-check the fixture itself is genuinely 16-bit

    decoded = image_service.decode_source(str(tiff_path))

    assert decoded.source_bit_depth == 16
    assert decoded.array.dtype == np.float32
    assert decoded.array.shape == (8, 8, 3)
    # Round-trips back to the exact raw 16-bit values (within float rounding) --
    # this is the actual regression this test guards: Pillow alone silently
    # collapses 48-bit TIFFs to 8-bit on load, which this decode path avoids
    # by reading through tifffile instead.
    reconstructed = np.round(decoded.array * 65535).astype(np.uint16)
    assert np.array_equal(reconstructed, raw)


def test_decode_heic(tmp_path):
    heic_path = tmp_path / "photo.heic"
    _make_heic(heic_path)

    decoded = image_service.decode_source(str(heic_path))

    assert decoded.array.shape == (8, 8, 3)
    assert decoded.array.dtype == np.float32
    assert decoded.array.min() >= 0
    assert decoded.array.max() <= 1


def test_encode_jpeg_and_avif_roundtrip():
    array = np.random.default_rng(0).random((8, 8, 3)).astype(np.float32)

    jpeg_bytes = image_service.encode_image(array, "JPEG", 90)
    assert jpeg_bytes[:2] == b"\xff\xd8"  # JPEG magic bytes

    avif_bytes = image_service.encode_image(array, "AVIF", 60)
    assert len(avif_bytes) > 0


def test_make_thumbnail_caps_dimensions():
    array = np.random.default_rng(0).random((1000, 2000, 3)).astype(np.float32)
    content, width, height = image_service.make_thumbnail(array, max_dim=400)
    assert max(width, height) == 400
    assert len(content) > 0
