# SPDX-License-Identifier: GPL-3.0-or-later
"""Material look setting, bands, outline size and texture choice (render/toon.py), without
Blender."""

import pytest
from factorio_avatar_baker.contract.camera import PIXELS_PER_METRE
from factorio_avatar_baker.render import toon


def test_looks_and_default():
    assert list(toon.LOOKS) == [toon.ORIGINAL, toon.CLEAN_TOON]
    assert toon.DEFAULT_LOOK == toon.ORIGINAL


def test_unknown_look_is_refused():
    with pytest.raises(toon.ToonError):
        toon.wanted("cel", False)


def test_outline_only_with_clean_toon():
    assert toon.wanted(toon.ORIGINAL, True) == {"look": "original", "outline": False}
    assert toon.wanted(toon.CLEAN_TOON, True) == {"look": "clean_toon", "outline": True}


def test_state_round_trip_and_bad_text():
    state = toon.wanted(toon.CLEAN_TOON, True)
    assert toon.decode_state(toon.encode_state(state)) == state
    for text in (None, "", "not json", '{"look": "cel", "outline": 1}', "[]"):
        assert toon.decode_state(text) == toon.wanted(toon.ORIGINAL, False)


def test_bands_are_two_or_three_and_brighten_towards_the_sun():
    assert 2 <= len(toon.BANDS) <= 3
    starts = [start for start, _ in toon.BANDS]
    values = [value for _, value in toon.BANDS]
    assert starts == sorted(starts) and starts[0] == 0.0
    assert values == sorted(values) and values[-1] == 1.0
    assert toon.band(0.0) == values[0]
    assert toon.band(1.0) == 1.0
    # A face side-on to the sun (half-Lambert 0.5) is in the middle band.
    assert toon.band(0.5) == values[1]


def test_outline_is_one_sprite_pixel():
    assert toon.outline_thickness(1.0) == pytest.approx(1 / PIXELS_PER_METRE)
    assert toon.outline_thickness(0.01) == pytest.approx(100 / PIXELS_PER_METRE)
    assert toon.outline_thickness(-2.0) == pytest.approx(0.5 / PIXELS_PER_METRE)
    assert toon.outline_thickness(0.0) == pytest.approx(1 / PIXELS_PER_METRE)


@pytest.mark.parametrize("names", [
    ("MainTex",), ("Image Texture", "", "Body_BaseColor.png"), ("_MainTex",), ("albedo",),
    ("mmd_base_tex",), ("Lit Color Texture",), ("hair_D",),
])
def test_base_texture_names(names):
    assert toon.texture_score(*names) > 0


@pytest.mark.parametrize("names", [
    ("NormalMap",), ("Image Texture", "", "body_normal.png"), ("Emission Texture",),
    ("mmd_sphere_tex",), ("mmd_toon_tex",), ("MatCap",), ("hair_N",), ("Shade Color Texture",),
])
def test_other_maps_score_below_zero(names):
    assert toon.texture_score(*names) < 0


def test_no_hint_scores_zero():
    assert toon.texture_score("Image Texture", "", "Untitled") == 0
