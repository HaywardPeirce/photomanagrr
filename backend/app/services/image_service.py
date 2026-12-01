import io
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pillow_heif
import rawpy
import tifffile
from PIL import Image, ImageCms, ImageOps

pillow_heif.register_heif_opener()

RAW_EXTENSIONS = {".dng", ".cr2", ".nef", ".arw"}
TIFF_EXTENSIONS = {".tif", ".tiff"}

THUMBNAIL_MAX_DIM = 400
PREVIEW_MAX_DIM = 2048


@dataclass
class DecodedImage:
    # float32, normalized 0..1, RGB, shape (H, W, 3) -- the one working
    # representation every source format converges on, regardless of its own
    # bit depth, so downstream code (encode, edit ops in a later phase) never
    # needs to special-case the source format.
    array: np.ndarray
    source_bit_depth: int


def decode_source(path: str) -> DecodedImage:
    """Decodes any supported archival/viewable format into a DecodedImage.

    - RAW (DNG/CR2/NEF/ARW): rawpy/LibRaw -- Pillow cannot decode these at all.
    - TIFF: tifffile, which (unlike Pillow) preserves true 16-bit-per-channel
      precision for multi-band TIFFs -- Pillow silently collapses 48-bit RGB
      TIFFs to 8-bit on load, which would defeat the point of keeping edits
      (invert, level correction) precise for the scanned-negative use case.
      Falls back to Pillow for any TIFF variant tifffile can't parse.
    - Everything else (JPEG/PNG/HEIC via pillow-heif): Pillow.

    The result is upright: the EXIF orientation is applied (LibRaw does it
    for RAW), so a portrait camera JPEG isn't left lying on its side. Copies
    never carry an orientation tag of their own (see metadata_service).
    """
    ext = Path(path).suffix.lower()

    if ext in RAW_EXTENSIONS:
        return _decode_raw(path)

    if ext in TIFF_EXTENSIONS:
        decoded = _decode_tiff(path)
        if decoded is not None:
            return decoded

    return _decode_with_pillow(path)


def _decode_raw(path: str) -> DecodedImage:
    with rawpy.imread(path) as raw:
        rgb16 = raw.postprocess(output_bps=16, use_camera_wb=True, no_auto_bright=True)
    return DecodedImage(array=rgb16.astype(np.float32) / 65535.0, source_bit_depth=16)


def _decode_tiff(path: str) -> DecodedImage | None:
    try:
        with tifffile.TiffFile(path) as tif:
            arr = tif.asarray()
            tag = tif.pages[0].tags.get("Orientation")
            orientation = int(tag.value) if tag is not None else 1
    except Exception:  # noqa: BLE001 - any parse failure falls through to the Pillow path below
        return None
    decoded = _normalize_array(arr)
    decoded.array = _apply_orientation(decoded.array, orientation)
    return decoded


def _apply_orientation(arr: np.ndarray, orientation: int) -> np.ndarray:
    """Turns stored pixels (H, W, C) the way an EXIF/TIFF orientation says
    to show them -- the same as Pillow's ImageOps.exif_transpose, and the
    point maps in photo_frames."""
    if orientation == 2:
        arr = arr[:, ::-1]
    elif orientation == 3:
        arr = arr[::-1, ::-1]
    elif orientation == 4:
        arr = arr[::-1, :]
    elif orientation == 5:
        arr = arr.transpose(1, 0, 2)
    elif orientation == 6:
        arr = np.rot90(arr, k=-1)
    elif orientation == 7:
        arr = arr.transpose(1, 0, 2)[::-1, ::-1]
    elif orientation == 8:
        arr = np.rot90(arr, k=1)
    return np.ascontiguousarray(arr)


def _normalize_array(arr: np.ndarray) -> DecodedImage:
    if arr.ndim == 2:
        arr = np.stack([arr] * 3, axis=-1)
    elif arr.ndim == 3 and arr.shape[-1] >= 4:
        arr = arr[..., :3]  # drop alpha/extra channels

    if arr.dtype == np.uint16:
        return DecodedImage(array=arr.astype(np.float32) / 65535.0, source_bit_depth=16)
    if arr.dtype == np.uint8:
        return DecodedImage(array=arr.astype(np.float32) / 255.0, source_bit_depth=8)
    # Rare float/HDR TIFFs -- assume already roughly normalized, clip defensively.
    return DecodedImage(array=np.clip(arr.astype(np.float32), 0, 1), source_bit_depth=32)


def _decode_with_pillow(path: str) -> DecodedImage:
    im = Image.open(path)
    icc_profile = im.info.get("icc_profile")
    im = ImageOps.exif_transpose(im)
    if icc_profile:
        im.info["icc_profile"] = icc_profile
    im = _convert_icc_to_srgb(im)
    if im.mode not in ("RGB", "L"):
        im = im.convert("RGB")
    if im.mode == "L":
        im = im.convert("RGB")
    arr = np.array(im).astype(np.float32) / 255.0
    return DecodedImage(array=arr, source_bit_depth=8)


def _convert_icc_to_srgb(im: Image.Image) -> Image.Image:
    icc_bytes = im.info.get("icc_profile")
    if not icc_bytes:
        return im
    try:
        source_profile = ImageCms.ImageCmsProfile(io.BytesIO(icc_bytes))
        srgb_profile = ImageCms.createProfile("sRGB")
        return ImageCms.profileToProfile(im, source_profile, srgb_profile, outputMode="RGB")
    except (ImageCms.PyCMSError, OSError):
        # A malformed embedded profile shouldn't block the whole conversion --
        # fall back to the untransformed pixels.
        return im


def _to_uint8_image(array: np.ndarray) -> Image.Image:
    arr8 = np.clip(array * 255.0 + 0.5, 0, 255).astype(np.uint8)
    return Image.fromarray(arr8, mode="RGB")


_EXTENSIONS = {"JPEG": "jpg", "AVIF": "avif"}


def _checked_format(image_format: str) -> str:
    # The API validates this too (schemas.convert.ConvertFormat); this guards
    # job params from anywhere else, so an unknown format fails the job
    # instead of quietly encoding AVIF under the wrong name.
    pil_format = image_format.upper()
    if pil_format not in _EXTENSIONS:
        raise ValueError(f"Unsupported output format: {image_format}")
    return pil_format


# Copies are always converted to sRGB, so they're tagged as such; without a
# profile, colour-managed viewers have to guess.
SRGB_ICC = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()


def encode_image(array: np.ndarray, image_format: str, quality: int) -> bytes:
    pil_format = _checked_format(image_format)
    im = _to_uint8_image(array)
    buffer = io.BytesIO()
    save_kwargs: dict = {"quality": quality, "icc_profile": SRGB_ICC}
    if pil_format == "JPEG":
        save_kwargs["optimize"] = True
    im.save(buffer, format=pil_format, **save_kwargs)
    return buffer.getvalue()


def extension_for_format(image_format: str) -> str:
    return _EXTENSIONS[_checked_format(image_format)]


def make_thumbnail(array: np.ndarray, max_dim: int = THUMBNAIL_MAX_DIM) -> tuple[bytes, int, int]:
    im = _to_uint8_image(array)
    im.thumbnail((max_dim, max_dim), Image.LANCZOS)
    buffer = io.BytesIO()
    im.save(buffer, format="JPEG", quality=82)
    return buffer.getvalue(), im.width, im.height


# ---------------------------------------------------------------------------
# Edit ops (Phase 7). Each op is a small JSON-serializable dict; apply_ops is
# the single canonical implementation used by the authoritative backend
# render -- the frontend's live preview approximates the same operations
# independently (canvas/CSS filters), but this function is the source of
# truth for what actually gets saved.
# ---------------------------------------------------------------------------

_CHANNEL_INDEX = {"r": 0, "g": 1, "b": 2}


def apply_ops(array: np.ndarray, ops: list[dict]) -> np.ndarray:
    result = array
    for op in ops:
        result = _apply_op(result, op)
    return result


def _apply_op(array: np.ndarray, op: dict) -> np.ndarray:
    op_type = op.get("op")
    if op_type == "invert":
        return np.clip(1.0 - array, 0.0, 1.0)
    if op_type == "channel_curve":
        return _apply_channel_curve(array, op)
    if op_type == "levels":
        return _apply_levels(array, op)
    if op_type == "crop":
        return _apply_crop(array, op)
    if op_type == "rotate":
        return _apply_rotate(array, op)
    if op_type == "exposure":
        return np.clip(array * (2.0 ** float(op.get("stops", 0))), 0.0, 1.0)
    if op_type == "contrast":
        factor = 1.0 + float(op.get("amount", 0))
        return np.clip((array - 0.5) * factor + 0.5, 0.0, 1.0)
    if op_type == "brightness":
        return np.clip(array + float(op.get("amount", 0)), 0.0, 1.0)
    raise ValueError(f"Unknown edit op: {op_type!r}")


def _apply_channel_curve(array: np.ndarray, op: dict) -> np.ndarray:
    """The fading-dye/color-cast correction tool: a per-channel piecewise
    linear curve (numpy.interp) mapping input -> output levels."""
    channel = op.get("channel", "rgb")
    points = op.get("points") or [[0.0, 0.0], [1.0, 1.0]]
    xs = np.array([p[0] for p in points], dtype=np.float32)
    ys = np.array([p[1] for p in points], dtype=np.float32)
    order = np.argsort(xs)
    xs, ys = xs[order], ys[order]

    result = array.copy()
    if channel == "rgb":
        for i in range(3):
            result[..., i] = np.interp(array[..., i], xs, ys)
    else:
        idx = _CHANNEL_INDEX[channel]
        result[..., idx] = np.interp(array[..., idx], xs, ys)
    return np.clip(result, 0.0, 1.0)


def _apply_levels(array: np.ndarray, op: dict) -> np.ndarray:
    """Black/white/gamma point entry -- a specialized 2-3-point case of the
    channel_curve code path, exposed separately because it's the more
    approachable manual control for correcting a faded scan."""
    channel = op.get("channel", "rgb")
    black = float(op.get("black", 0.0))
    white = float(op.get("white", 1.0))
    gamma = float(op.get("gamma", 1.0)) or 1.0

    def _curve(x: np.ndarray) -> np.ndarray:
        span = max(white - black, 1e-6)
        normalized = np.clip((x - black) / span, 0.0, 1.0)
        return np.power(normalized, 1.0 / gamma)

    result = array.copy()
    if channel == "rgb":
        result = _curve(array)
    else:
        idx = _CHANNEL_INDEX[channel]
        result[..., idx] = _curve(array[..., idx])
    return np.clip(result, 0.0, 1.0)


def _apply_crop(array: np.ndarray, op: dict) -> np.ndarray:
    """Normalized 0..1 coords -- resolution-independent, so the same op JSON
    replays correctly whether applied to a preview or the full-res original."""
    h, w = array.shape[:2]
    x0 = max(0, round(float(op.get("x", 0.0)) * w))
    y0 = max(0, round(float(op.get("y", 0.0)) * h))
    x1 = min(w, round((float(op.get("x", 0.0)) + float(op.get("w", 1.0))) * w))
    y1 = min(h, round((float(op.get("y", 0.0)) + float(op.get("h", 1.0))) * h))
    if x1 <= x0 or y1 <= y0:
        return array
    return array[y0:y1, x0:x1, :]


def _apply_rotate(array: np.ndarray, op: dict) -> np.ndarray:
    degrees = float(op.get("degrees", 0))
    if degrees % 90 == 0:
        # Lossless for the common case (straightening isn't needed).
        k = int(degrees // 90) % 4
        return np.ascontiguousarray(np.rot90(array, k=-k))
    im = _to_uint8_image(array)
    rotated = im.rotate(-degrees, resample=Image.BICUBIC, expand=True)
    return np.array(rotated).astype(np.float32) / 255.0
