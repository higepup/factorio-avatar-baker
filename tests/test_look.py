# SPDX-License-Identifier: GPL-3.0-or-later
"""Outfit storage and fallback (render/look.py), without Blender."""

import pytest
from factorio_avatar_baker.render import look


def test_empty_or_missing_text_is_an_empty_store():
    assert look.decode(None) == look.empty_store()
    assert look.decode("") == look.empty_store()


def test_encode_decode_round_trip():
    data = look.empty_store()
    data["tiers"]["heavy"] = {"visible": ["Body", "Jacket"], "shape_keys": {"Body": {"A": 0.5}}}
    assert look.decode(look.encode(data)) == data


def test_unknown_version_is_refused():
    with pytest.raises(ValueError):
        look.decode('{"version": 99, "tiers": {}}')


def test_unsaved_tier_falls_back_to_no_armor():
    none_look = {"visible": ["Body"], "shape_keys": {}}
    power_look = {"visible": ["Suit"], "shape_keys": {}}
    data = {"version": 1, "tiers": {"none": none_look, "power": power_look}}
    assert look.FALLBACK_TIER == "none"
    assert look.resolve(data, "power") is power_look
    assert look.resolve(data, "heavy") is none_look
    assert look.resolve(data, "mech") is none_look
    assert look.resolve(look.empty_store(), "heavy") is None


def test_unknown_tier_is_refused():
    with pytest.raises(KeyError):
        look.resolve(look.empty_store(), "modular")
