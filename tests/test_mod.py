# SPDX-License-Identifier: GPL-3.0-or-later
"""The mod writer: byte-stable Lua, the Lua snapshot, locale keys, sheet names.

The snapshot in ``tests/fixtures/mod_lua/`` pins the generated Lua. It fails when anything
but the contract changes the Lua. After a deliberate contract change (which also bumps the
mod version, decision 0003), refresh it with ``FAB_UPDATE_SNAPSHOTS=1 python -m pytest
tests/test_mod.py`` and review the diff.
"""

import importlib
import json
import os
import re
from dataclasses import replace
from pathlib import Path, PurePosixPath

import pytest
from conftest import PACKAGE

anim = importlib.import_module(f"{PACKAGE}.contract.animations")
layout = importlib.import_module(f"{PACKAGE}.contract.layout")
png = importlib.import_module(f"{PACKAGE}.output.png")
sheets = importlib.import_module(f"{PACKAGE}.output.sheets")
mod = importlib.import_module(f"{PACKAGE}.output.mod")

SNAPSHOT_DIR = Path(__file__).parent / "fixtures" / "mod_lua"
SPEC = mod.ModSpec(name="nova-character", skin_id="nova", title="Nova", character_name="Nova")


def _read_tree(root: Path) -> dict[str, bytes]:
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def _lua_bytes(spec) -> dict[str, bytes]:
    return {name: text.encode("utf-8") for name, text in mod.lua_files(spec).items()}


# --- determinism -------------------------------------------------------------------------


def test_two_runs_write_identical_files(tmp_path):
    a = _read_tree_after_write(tmp_path / "a")
    b = _read_tree_after_write(tmp_path / "b")
    assert a == b
    assert {"settings.lua", "data.lua", "animations.lua", "info.json"} <= set(a)
    assert "locale/en/locale.cfg" in a
    assert all(b"\r" not in data for name, data in a.items() if not name.endswith(".png"))


def _read_tree_after_write(mod_dir):
    mod.write_mod(SPEC, mod_dir)
    return _read_tree(mod_dir)


def test_rewrite_keeps_lua_and_existing_icon(tmp_path):
    mod.write_mod(SPEC, tmp_path)
    icon = tmp_path / mod.ICON_PATH
    icon.write_bytes(png.encode_png(mod.placeholder_icon(32)))  # e.g. a rendered icon
    before = _read_tree(tmp_path)
    written = mod.write_mod(SPEC, tmp_path)
    assert icon not in written
    assert _read_tree(tmp_path) == before
    assert not list(tmp_path.rglob("*.tmp"))


# --- snapshot: only the contract changes the Lua -------------------------------------------


def test_lua_matches_snapshot():
    got = _lua_bytes(SPEC)
    if os.environ.get("FAB_UPDATE_SNAPSHOTS"):
        SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
        for old in SNAPSHOT_DIR.glob("*.lua"):
            old.unlink()
        for name, data in got.items():
            (SNAPSHOT_DIR / name).write_bytes(data)
    want = {p.name: p.read_bytes() for p in sorted(SNAPSHOT_DIR.glob("*.lua"))}
    assert got == want, (
        "generated Lua differs from tests/fixtures/mod_lua. Only a contract change may do that "
        "(and it bumps the mod version); see this file's docstring to refresh the snapshot."
    )


@pytest.mark.parametrize(
    "change",
    [
        {"title": "Something else entirely"},
        {"character_name": "Nova Prime"},
        {"version": "3.2.1"},
        {"author": "someone"},
        {"description": "A long\ndescription."},
    ],
)
def test_non_contract_inputs_do_not_change_lua(change):
    assert _lua_bytes(replace(SPEC, **change)) == _lua_bytes(SPEC)


def test_lua_ignores_what_is_on_disk(tmp_path):
    """Sheets present, missing or stand-ins: the Lua is the same (decision 0011)."""
    bare = tmp_path / "bare"
    mod.write_mod(SPEC, bare)
    full = tmp_path / "full"
    sdir = mod.sheet_dir(full)
    sheets.fill_tier(sdir, "mech", source_id=None)
    (sdir / "none").mkdir(parents=True)
    (sdir / "none" / "stray.png").write_bytes(b"x")
    mod.write_mod(SPEC, full)
    for name in mod.lua_files(SPEC):
        assert (bare / name).read_bytes() == (full / name).read_bytes()


def test_only_name_and_skin_id_reach_the_lua():
    other = replace(SPEC, name="other-character", skin_id="other")
    lua = "".join(mod.lua_files(other).values())
    assert "nova" not in lua
    assert '"other"' in lua and "__other-character__/" in lua


def test_resolution_reaches_the_lua():
    """2×: twice the pixels, half the scale, the same shift (tiles); more files where a
    layer no longer fits one 8192 px sheet."""
    one, two = mod.animations_lua(SPEC), mod.animations_lua(replace(SPEC, resolution=2))
    assert one != two
    assert "scale = 0.5," in one and "scale = 0.25," not in one
    assert "scale = 0.25," in two and "scale = 0.5," not in two
    assert re.findall(r"shift = \{[^}]*\}", one) == re.findall(r"shift = \{[^}]*\}", two)
    widths = [int(w) for w in re.findall(r"width = (\d+),", one)]
    assert [int(w) for w in re.findall(r"width = (\d+),", two)] == [2 * w for w in widths]
    assert _named_files(two) == {
        str(p) for t in anim.TIERS for a in t.animations for layer in a.layers
        for p in sheets.sheet_paths(t.id, a.name, layer, 2)}
    assert "running_with_gun-main-2.png" in "".join(_named_files(two))


# --- Lua content -------------------------------------------------------------------------


def _named_files(lua: str) -> set[str]:
    return set(re.findall(r'"__nova-character__/graphics/([^"]+\.png)"', lua))


def test_lua_names_exactly_the_sheet_files():
    lua = mod.animations_lua(SPEC)
    expected = {
        str(p)
        for t in anim.TIERS
        for a in t.animations
        for layer in a.layers
        for p in sheets.sheet_paths(t.id, a.name, layer)
    }
    assert _named_files(lua) == expected


def test_stand_in_sheets_cover_every_named_file(tmp_path):
    sdir = mod.sheet_dir(tmp_path)
    for t in anim.TIER_IDS:
        sheets.fill_tier(sdir, t, source_id=None)
    sheets.verify_sheets(sdir)
    on_disk = {p.relative_to(sdir).as_posix() for p in sdir.rglob("*.png")}
    assert on_disk == _named_files(mod.animations_lua(SPEC))


def test_data_lua_and_settings_lua():
    settings = mod.settings_lua(SPEC)
    data = mod.data_lua(SPEC)
    assert 'skins_factored.register_skin_id("nova")' in settings
    assert 'skins_factored.create_skin("nova", {' in data
    assert 'armor_animations = require("animations")' in data
    assert '"__nova-character__/graphics/icon.png"' in data
    for text in (settings, data):
        assert "skins_factored.schema_version ~= 2" in text


def test_mech_tier_only_with_space_age():
    lua = mod.animations_lua(SPEC)
    guarded = lua.split('if mods["space-age"] then', 1)[1]
    assert '"mech-armor"' in guarded and '"mech-armor"' not in lua.split("if mods[", 1)[0]
    info = json.loads(mod.info_json(SPEC))
    assert "? space-age" in info["dependencies"]


def test_split_layer_uses_filenames(monkeypatch):
    split = layout.sheet_layout(160, 192, 22, 40, max_px=4096)
    assert split.split

    def fake(tier_id, animation_name, layer, resolution=1, _real=layout.layer_layout):
        if (tier_id, animation_name) == ("mech", "running_with_gun"):
            return split
        return _real(tier_id, animation_name, layer, resolution)

    monkeypatch.setattr(mod, "layer_layout", fake)
    monkeypatch.setattr(sheets, "layer_layout", fake)
    lua = mod.animations_lua(SPEC)
    files = ",\n".join(
        f'"__nova-character__/graphics/{p}"'
        for p in sheets.sheet_paths("mech", "running_with_gun", "main")
    )
    assert "filenames = {" + files.replace(",\n", ", ") + "}" in lua
    assert f"lines_per_file = {split.lines_per_file}," in lua


# A stand-in for vanilla's data.raw.character.character.animations: smoke only on mech, a
# decoy smoke field on another tier, and non-smoke fields that must not be copied.
_VANILLA_DATA_RAW = """
data = {raw = {character = {character = {animations = {
  {idle = "vanilla-none"},
  {armors = {"power-armor", "power-armor-mk2"}, smoke_cycles_per_tick = 99},
  {
    armors = {"mech-armor"},
    idle_with_gun = "vanilla-mech",
    smoke_in_air = {{name = "smoke", frequency = 2, position = {0, 0.5}}},
    smoke_cycles_per_tick = 0.25,
    extra_smoke_cycles_per_tile = 1.5,
  },
}}}}}
"""


def _run_mod_lua(lupa, files, *, space_age: bool, data_raw: str | None = _VANILLA_DATA_RAW):
    lua = lupa.LuaRuntime(unpack_returned_tuples=True)
    lua.execute(
        "skins_factored = {schema_version = 2, ids = {}, skins = {}}\n"
        "function skins_factored.register_skin_id(id)\n"
        "  table.insert(skins_factored.ids, id)\n"
        "end\n"
        "function skins_factored.create_skin(id, o) skins_factored.skins[id] = o end\n"
        # Factorio's lualib provides table.deepcopy at data stage.
        "function table.deepcopy(o)\n"
        "  if type(o) ~= 'table' then return o end\n"
        "  local c = {}\n"
        "  for k, v in pairs(o) do c[k] = table.deepcopy(v) end\n"
        "  return c\n"
        "end\n"
    )
    if data_raw is not None:
        lua.execute(data_raw)
    lua.globals().mods = lua.table_from({"space-age": "2.0.0"} if space_age else {})
    lua.globals()._animations_src = files["animations.lua"]
    lua.execute("package.preload.animations = function() return load(_animations_src)() end")
    lua.execute(files["settings.lua"])
    lua.execute(files["data.lua"])
    return lua


def test_lua_loads_with_stub_skins_factored():
    """The Lua runs and builds the tables skins-factored gets (needs the optional ``lupa``)."""
    lupa = pytest.importorskip("lupa")
    files = mod.lua_files(SPEC)
    for with_space_age in (False, True):
        lua = _run_mod_lua(lupa, files, space_age=with_space_age)
        sf = lua.globals().skins_factored
        assert list(sf.ids.values()) == ["nova"]
        skin = sf.skins["nova"]
        tiers = list(skin.armor_animations.values())
        assert len(tiers) == (4 if with_space_age else 3)
        none = tiers[0]
        assert none.armors is None
        for name in anim.REQUIRED_ANIMATIONS:
            assert none[name] is not None
        main = none.idle.layers[1]
        assert (main.frame_count, main.direction_count, main.scale) == (22, 8, 0.5)
        assert none.idle.layers[2].draw_as_shadow is True
        assert list(none.mining_with_tool_particles_animation_positions.values()) == [19]
        for tier in tiers[:3]:
            assert tier.smoke_cycles_per_tick is None


def test_mech_tier_copies_vanilla_smoke():
    lupa = pytest.importorskip("lupa")
    lua = _run_mod_lua(lupa, mod.lua_files(SPEC), space_age=True)
    mech = list(lua.globals().skins_factored.skins["nova"].armor_animations.values())[3]
    assert list(mech.armors.values()) == ["mech-armor"]
    assert mech.smoke_cycles_per_tick == 0.25
    assert mech.extra_smoke_cycles_per_tile == 1.5
    smoke = mech.smoke_in_air[1]
    assert (smoke.name, smoke.frequency, tuple(smoke.position.values())) == ("smoke", 2, (0, 0.5))
    # Only *smoke* fields: our own sheets stay, vanilla's other fields don't come along.
    assert mech.idle_with_gun.layers is not None
    # A copy, not vanilla's table.
    vanilla = lua.eval("data.raw.character.character.animations[3]")
    assert lua.eval("rawequal")(mech.smoke_in_air, vanilla.smoke_in_air) is False


def test_mech_tier_without_vanilla_smoke_still_loads():
    """No vanilla mech entry (or no data.raw.character): the tier just has no smoke."""
    lupa = pytest.importorskip("lupa")
    files = mod.lua_files(SPEC)
    for data_raw in ("data = {raw = {}}", "data = {raw = {character = {character = {}}}}"):
        lua = _run_mod_lua(lupa, files, space_age=True, data_raw=data_raw)
        mech = list(lua.globals().skins_factored.skins["nova"].armor_animations.values())[3]
        assert mech.smoke_in_air is None and mech.idle_with_gun is not None


def test_schema_mismatch_errors():
    lupa = pytest.importorskip("lupa")
    lua = lupa.LuaRuntime()
    lua.execute("skins_factored = {schema_version = 3}")
    with pytest.raises(lupa.LuaError, match="schema_version 2"):
        lua.execute(mod.settings_lua(SPEC))


# --- info.json and locale ----------------------------------------------------------------


def test_info_json():
    spec = replace(SPEC, title="Nova — character", version="1.2.3", author="me")
    info = json.loads(mod.info_json(spec))
    assert info["name"] == "nova-character"
    assert info["version"] == "1.2.3"
    assert info["title"] == "Nova — character"
    assert info["factorio_version"] == mod.FACTORIO_VERSION
    assert f"skins-factored >= {mod.SKINS_FACTORED_VERSION}" in info["dependencies"]
    assert mod.mod_folder_name(spec) == "nova-character_1.2.3"


def _parse_cfg(text: str) -> dict[str, dict[str, str]]:
    out, section = {}, None
    for line in text.splitlines():
        if not line:
            continue
        if line.startswith("["):
            section = out.setdefault(line.strip("[]"), {})
        else:
            key, value = line.split("=", 1)
            section[key] = value
    return out


def test_all_required_locale_keys_present(tmp_path):
    mod.write_mod(SPEC, tmp_path)
    cfg = _parse_cfg((tmp_path / mod.LOCALE_PATH).read_text("utf-8"))
    required = {
        "entity-name": {"character-nova", "character-nova-corpse"},
        "entity-description": {"character-nova", "character-nova-corpse"},
        "string-mod-setting": {"skins-factored-selected-skin-nova"},
        "string-mod-setting-description": {"skins-factored-selected-skin-nova"},
    }
    for section, keys in required.items():
        assert keys <= set(cfg[section]), section
        assert all(cfg[section][k] for k in keys)
    assert cfg["entity-name"]["character-nova"] == "Nova"
    assert cfg["entity-name"]["character-nova-corpse"] == "Nova's remains"
    assert cfg["entity-description"]["character-nova-corpse"] == "Nova's remains"


def test_locale_values_are_one_line():
    spec = replace(SPEC, character_name="  Nova ", description="Line one\nLine two\n")
    cfg = _parse_cfg(mod.locale_cfg(spec))
    assert cfg["entity-description"]["character-nova"] == "Line one\\nLine two"
    assert cfg["entity-name"]["character-nova"] == "Nova"


# --- validation --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "change",
    [
        {"name": "abc"},
        {"name": "x" * 50},
        {"name": "has space"},
        {"skin_id": "Nova"},
        {"skin_id": "-nova"},
        {"skin_id": "engineer"},
        {"skin_id": ""},
        {"version": "1.0"},
        {"title": " "},
        {"character_name": ""},
        {"resolution": 3},
        {"resolution": 0},
        {"resolution": True},
    ],
)
def test_rejects_bad_specs(change):
    with pytest.raises(mod.ModError):
        replace(SPEC, **change)


def test_sheet_dir_is_graphics(tmp_path):
    assert mod.sheet_dir(tmp_path) == tmp_path / "graphics"
    assert PurePosixPath(mod.GRAPHICS_DIR) == mod.ICON_PATH.parent
