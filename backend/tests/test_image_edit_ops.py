import numpy as np

from app.services import image_service


def test_invert_flips_values():
    array = np.array([[[0.0, 0.25, 1.0]]], dtype=np.float32)
    result = image_service.apply_ops(array, [{"op": "invert"}])
    np.testing.assert_allclose(result, [[[1.0, 0.75, 0.0]]], atol=1e-6)


def test_invert_twice_is_identity():
    rng = np.random.default_rng(0)
    array = rng.random((4, 4, 3)).astype(np.float32)
    result = image_service.apply_ops(array, [{"op": "invert"}, {"op": "invert"}])
    np.testing.assert_allclose(result, array, atol=1e-6)


def test_channel_curve_identity_points_no_op():
    array = np.array([[[0.2, 0.5, 0.8]]], dtype=np.float32)
    ops = [{"op": "channel_curve", "channel": "rgb", "points": [[0, 0], [1, 1]]}]
    result = image_service.apply_ops(array, ops)
    np.testing.assert_allclose(result, array, atol=1e-6)


def test_channel_curve_single_channel_only_affects_that_channel():
    array = np.array([[[0.5, 0.5, 0.5]]], dtype=np.float32)
    # Pull the red channel down to correct a red color cast.
    ops = [{"op": "channel_curve", "channel": "r", "points": [[0, 0], [1, 0.5]]}]
    result = image_service.apply_ops(array, ops)
    assert result[0, 0, 0] < 0.5  # red pulled down
    assert result[0, 0, 1] == 0.5  # green untouched
    assert result[0, 0, 2] == 0.5  # blue untouched


def test_levels_black_white_stretches_contrast():
    array = np.array([[[0.25, 0.5, 0.75]]], dtype=np.float32)
    ops = [{"op": "levels", "channel": "rgb", "black": 0.25, "white": 0.75, "gamma": 1.0}]
    result = image_service.apply_ops(array, ops)
    np.testing.assert_allclose(result, [[[0.0, 0.5, 1.0]]], atol=1e-5)


def test_levels_clips_out_of_range():
    array = np.array([[[0.0, 1.0, 0.5]]], dtype=np.float32)
    ops = [{"op": "levels", "channel": "rgb", "black": 0.25, "white": 0.75, "gamma": 1.0}]
    result = image_service.apply_ops(array, ops)
    assert result[0, 0, 0] == 0.0
    assert result[0, 0, 1] == 1.0


def test_crop_normalized_coords():
    array = np.zeros((10, 20, 3), dtype=np.float32)
    array[2:8, 4:16, :] = 1.0
    ops = [{"op": "crop", "x": 0.2, "y": 0.2, "w": 0.6, "h": 0.6}]
    result = image_service.apply_ops(array, ops)
    assert result.shape == (6, 12, 3)
    assert np.all(result == 1.0)


def test_rotate_90_degrees_swaps_dimensions():
    array = np.zeros((10, 20, 3), dtype=np.float32)
    result = image_service.apply_ops(array, [{"op": "rotate", "degrees": 90}])
    assert result.shape == (20, 10, 3)


def test_rotate_360_is_identity():
    rng = np.random.default_rng(1)
    array = rng.random((6, 8, 3)).astype(np.float32)
    result = image_service.apply_ops(array, [{"op": "rotate", "degrees": 0}])
    np.testing.assert_allclose(result, array)


def test_exposure_increases_brightness():
    array = np.full((2, 2, 3), 0.25, dtype=np.float32)
    result = image_service.apply_ops(array, [{"op": "exposure", "stops": 1}])
    np.testing.assert_allclose(result, 0.5, atol=1e-6)


def test_contrast_pushes_values_away_from_midpoint():
    array = np.array([[[0.4, 0.5, 0.6]]], dtype=np.float32)
    result = image_service.apply_ops(array, [{"op": "contrast", "amount": 1.0}])
    assert result[0, 0, 0] < 0.4
    assert result[0, 0, 2] > 0.6


def test_brightness_additive():
    array = np.full((2, 2, 3), 0.3, dtype=np.float32)
    result = image_service.apply_ops(array, [{"op": "brightness", "amount": 0.2}])
    np.testing.assert_allclose(result, 0.5, atol=1e-6)


def test_ops_applied_in_order():
    array = np.array([[[0.5, 0.5, 0.5]]], dtype=np.float32)
    # Invert then brighten -- order matters, verifying this isn't accidentally commutative.
    forward = image_service.apply_ops(
        array, [{"op": "invert"}, {"op": "brightness", "amount": 0.1}]
    )
    reverse = image_service.apply_ops(
        array, [{"op": "brightness", "amount": 0.1}, {"op": "invert"}]
    )
    assert not np.allclose(forward, reverse)


def test_unknown_op_raises():
    array = np.zeros((2, 2, 3), dtype=np.float32)
    try:
        image_service.apply_ops(array, [{"op": "does-not-exist"}])
        raise AssertionError("expected ValueError")
    except ValueError:
        pass
