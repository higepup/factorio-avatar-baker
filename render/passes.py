# SPDX-License-Identifier: GPL-3.0-or-later
"""Colour and shadow passes: one (tier, animation, direction, frame) → its frame PNGs.

:func:`render_frame` poses the avatar (outfit look, prop, action, time, heading) and writes
one PNG per layer of the animation at ``contract.animations.frame_path``:

- **main** (colour): the avatar and its prop on a transparent background; the shadow
  catcher is hidden.
- **shadow**: the avatar is invisible to the camera but still casts shadows onto the
  shadow catcher. Written black, with alpha = shadow strength (``output/sheets.py`` cleans
  it when packing).

The camera stays framed on ``scene.full_box()`` and the render border is the layer's crop
box, cropped to the border, so every frame is exactly its crop-box size.

Engine-specific settings live in an :class:`Engine` (``ENGINES``): Cycles (the default) and
EEVEE. Each engine has a :class:`Preset` per quality (``FAST``, the default, and ``BEST``):
the samples of the two passes. The render resolution (``contract.camera.RESOLUTIONS``)
scales the camera framing and every crop box; nothing else changes with it. Cycles reads the
shadow from its shadow catcher's alpha; EEVEE has no shadow catcher, so its shadow pass
lights a plain white ground with the sun alone and reads alpha = 1 − the ground's linear
brightness.

Pure helpers (heading maths, sample time, shadow conversion) have no bpy; the rest imports
``bpy`` inside functions so plain pytest can import this module.
"""

import math
import os
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ..contract.animations import (
    FLIPPED_SHADOW,
    MAIN,
    SHADOW,
    animation,
    direction_angle,
    frame_path,
)
from ..contract.camera import DEFAULT_RESOLUTION, check_resolution
from ..motion.sample import animation_sample_times
from ..output.png import read_png, read_png_size, write_png
from . import scene as render_scene
from . import toon

CYCLES = "CYCLES"
EEVEE = "EEVEE"
#: Engine used when none is named, and the panel's default: Cycles (design/features/render.md,
#: decided from #32's benchmark).
DEFAULT_ENGINE = CYCLES

#: Quality presets. Fast renders at the samples the prototype found indistinguishable from
#: more (decision 0038); Best spends more samples on less noise (denoiser leftovers, the
#: grainy Cycles catcher shadow).
FAST = "FAST"
BEST = "BEST"
QUALITIES = (FAST, BEST)
#: The quality used when none is named: speed sets the default (design/features/render.md).
DEFAULT_QUALITY = FAST


@dataclass(frozen=True)
class Preset:
    """Render settings of one quality for one engine."""

    colour_samples: int
    shadow_samples: int


def check_quality(quality: str) -> str:
    if quality not in QUALITIES:
        raise KeyError(f"unknown quality {quality!r}; known: {', '.join(QUALITIES)}")
    return quality


#: Colour-management view: plain sRGB, so sprite colours are the material colours.
VIEW_TRANSFORM = "Standard"


class PassError(RuntimeError):
    """A frame can't be rendered (no armature, wrong output size, ...)."""


# --- engines -------------------------------------------------------------------------------


class Engine:
    """Engine settings for the two passes. Subclass per render engine.

    ``colour(scene, quality)`` and ``shadow(scene, quality)`` are context managers: they set
    what the pass needs at that quality (:meth:`preset`) and put the scene's own values back
    afterwards.
    """

    id = ""
    #: Name in the panel's engine dropdown, and its tooltip.
    label = ""
    description = ""
    #: Blender's ``RenderSettings.engine`` ids to try, newest first.
    blender_ids = ()
    #: Quality → :class:`Preset`.
    PRESETS = {FAST: Preset(16, 4), BEST: Preset(64, 16)}

    def preset(self, quality: str = DEFAULT_QUALITY) -> Preset:
        return self.PRESETS[check_quality(quality)]

    def setup(self, scene):
        render = scene.render
        for engine_id in self.blender_ids:
            try:
                render.engine = engine_id
                return
            except TypeError:
                continue
        raise PassError(f"render engine {self.id} is not available")

    @contextmanager
    def colour(self, scene, quality: str = DEFAULT_QUALITY):
        yield

    @contextmanager
    def shadow(self, scene, quality: str = DEFAULT_QUALITY):
        yield

    def shadow_alpha(self, rgba: np.ndarray) -> np.ndarray:
        """Shadow strength (uint8, ``(h, w)``) from the shadow pass's RGBA."""
        return rgba[:, :, 3]


@contextmanager
def _keep(block, **values):
    """Set attributes of ``block`` for the duration, then restore them."""
    old = {name: getattr(block, name) for name in values}
    try:
        for name, value in values.items():
            setattr(block, name, value)
        yield
    finally:
        for name, value in old.items():
            setattr(block, name, value)


class Cycles(Engine):
    """Cycles: the shadow catcher gives the shadow as alpha on a transparent film."""

    id = CYCLES
    label = "Cycles"
    description = "Path tracing; the default. Runs on the CPU, or the GPU set in Blender's " \
        "preferences"
    blender_ids = ("CYCLES",)
    PRESETS = {FAST: Preset(colour_samples=16, shadow_samples=4),
               BEST: Preset(colour_samples=64, shadow_samples=16)}
    SHADOW_BOUNCES = 0
    DENOISER = "OPENIMAGEDENOISE"

    def setup(self, scene):
        super().setup(scene)
        try:
            scene.cycles.denoiser = self.DENOISER
        except TypeError:
            pass  # a build without OIDN keeps its default denoiser

    @contextmanager
    def colour(self, scene, quality: str = DEFAULT_QUALITY):
        catcher = render_scene.own_objects(scene).get(render_scene.SHADOW_CATCHER)
        samples = self.preset(quality).colour_samples
        with _keep(scene.cycles, samples=samples, use_denoising=True):
            if catcher is None:
                yield
            else:
                with _keep(catcher, hide_render=True):
                    yield

    @contextmanager
    def shadow(self, scene, quality: str = DEFAULT_QUALITY):
        catcher = render_scene.own_objects(scene).get(render_scene.SHADOW_CATCHER)
        if catcher is None:
            raise PassError("no shadow catcher: run render.scene.build first")
        casters = [obj for obj in avatar_objects(scene) if obj.visible_camera]
        samples = self.preset(quality).shadow_samples
        with _keep(scene.cycles, samples=samples, use_denoising=False,
                   max_bounces=self.SHADOW_BOUNCES), _keep(catcher, hide_render=False):
            for obj in casters:
                obj.visible_camera = False
            try:
                yield
            finally:
                for obj in casters:
                    obj.visible_camera = True


def eevee_blender_id(version) -> str:
    """Blender's ``RenderSettings.engine`` id for EEVEE in Blender ``version`` (a tuple like
    ``bpy.app.version``): ``BLENDER_EEVEE_NEXT`` on 4.x, ``BLENDER_EEVEE`` from 5.0."""
    return "BLENDER_EEVEE" if tuple(version[:2]) >= (5, 0) else "BLENDER_EEVEE_NEXT"


def srgb_to_linear(value: np.ndarray) -> np.ndarray:
    """sRGB-encoded values (0..1) → linear (0..1): the inverse of the ``Standard`` view."""
    value = np.asarray(value, dtype=np.float64)
    return np.where(value <= 0.04045, value / 12.92, ((value + 0.055) / 1.055) ** 2.4)


def ground_sun_strength(sun_up: float) -> float:
    """Sun strength (W/m²) at which a white diffuse ground lit by the sun alone renders at
    linear 1.0: radiance = strength · sin(elevation) / π. ``sun_up`` = sin(elevation), the
    Z component of the unit vector towards the sun."""
    if sun_up <= 1e-6:
        raise PassError("the sun is at or below the horizon; the ground gets no light")
    return math.pi / sun_up


class Eevee(Engine):
    """EEVEE (4.5 ``BLENDER_EEVEE_NEXT``, 5.x ``BLENDER_EEVEE``).

    No shadow catcher: the shadow pass shows the catcher plane with a white diffuse ground
    material, no world light, and the sun at the strength that makes unshadowed ground
    exactly white; the avatar is invisible to the camera but still casts. Shadow strength =
    1 − linear brightness, times the film alpha (pixels off the plane stay empty)."""

    id = EEVEE
    label = "EEVEE"
    description = "Real-time engine on the GPU. Colour frames come out brighter and shadows " \
        "darker than with Cycles"
    PRESETS = {FAST: Preset(colour_samples=16, shadow_samples=4),
               BEST: Preset(colour_samples=64, shadow_samples=16)}
    #: The plain white diffuse ground of the shadow pass (an own material of the scene).
    GROUND_MATERIAL = "Factorio Shadow Ground"

    @property
    def blender_ids(self):
        import bpy

        first = eevee_blender_id(bpy.app.version)
        return (first, *[i for i in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE") if i != first])

    @contextmanager
    def colour(self, scene, quality: str = DEFAULT_QUALITY):
        catcher = render_scene.own_objects(scene).get(render_scene.SHADOW_CATCHER)
        samples = self.preset(quality).colour_samples
        with _keep(scene.eevee, taa_render_samples=samples):
            if catcher is None:
                yield
            else:
                with _keep(catcher, hide_render=True):
                    yield

    def ground_material(self):
        """The white diffuse ground material, made once (no Principled specular)."""
        import bpy

        mat = bpy.data.materials.get(self.GROUND_MATERIAL)
        if mat is None:
            mat = bpy.data.materials.new(self.GROUND_MATERIAL)
            mat.use_nodes = True
            nodes = mat.node_tree.nodes
            nodes.clear()
            bsdf = nodes.new("ShaderNodeBsdfDiffuse")
            bsdf.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
            bsdf.inputs["Roughness"].default_value = 0.0
            out = nodes.new("ShaderNodeOutputMaterial")
            mat.node_tree.links.new(bsdf.outputs[0], out.inputs["Surface"])
            mat.diffuse_color = (1.0, 1.0, 1.0, 1.0)
        return mat

    @contextmanager
    def shadow(self, scene, quality: str = DEFAULT_QUALITY):
        own = render_scene.own_objects(scene)
        catcher, sun = own.get(render_scene.SHADOW_CATCHER), own.get(render_scene.SUN)
        if catcher is None or sun is None:
            raise PassError("no shadow catcher or sun: run render.scene.build first")
        sun_up = sun.matrix_world.col[2].to_3d().normalized().z  # a sun lamp shines along -Z
        mesh = catcher.data
        old_materials = list(mesh.materials)
        casters = [obj for obj in avatar_objects(scene) if obj.visible_camera]
        samples = self.preset(quality).shadow_samples
        with _keep(scene.eevee, taa_render_samples=samples, use_raytracing=False), \
                _keep(scene, world=None), _keep(catcher, hide_render=False), \
                _keep(sun.data, energy=ground_sun_strength(sun_up)):
            mesh.materials.clear()
            mesh.materials.append(self.ground_material())
            for obj in casters:
                obj.visible_camera = False
            try:
                yield
            finally:
                for obj in casters:
                    obj.visible_camera = True
                mesh.materials.clear()
                for mat in old_materials:
                    mesh.materials.append(mat)

    def shadow_alpha(self, rgba: np.ndarray) -> np.ndarray:
        """Alpha = (1 − linear ground brightness) × film alpha, as uint8."""
        grey = rgba[:, :, :3].astype(np.float64).mean(axis=2) / 255.0
        strength = (1.0 - srgb_to_linear(grey)) * (rgba[:, :, 3] / 255.0)
        return np.clip(np.rint(strength * 255.0), 0, 255).astype(np.uint8)


ENGINES = {CYCLES: Cycles(), EEVEE: Eevee()}


def engine_choices() -> list[tuple[str, str, str, int]]:
    """``(id, label, description, number)`` per engine: the panel's dropdown items. The
    number is the engine's place in :data:`ENGINES`, so a saved pick keeps its meaning."""
    return [(e, eng.label, eng.description, number)
            for number, (e, eng) in enumerate(ENGINES.items())]


def engine(engine_id: str = DEFAULT_ENGINE) -> Engine:
    try:
        return ENGINES[engine_id]
    except KeyError:
        known = ", ".join(ENGINES)
        raise KeyError(f"unknown render engine {engine_id!r}; known: {known}") from None


# --- pure helpers --------------------------------------------------------------------------


def heading_deg(forward_x: float, forward_y: float) -> float:
    """Heading of a world-space forward vector, degrees clockwise from north (+Y), 0..360."""
    if math.hypot(forward_x, forward_y) < 1e-9:
        raise PassError("the avatar faces straight up or down; can't find its heading")
    return math.degrees(math.atan2(forward_x, forward_y)) % 360.0


def turn_z(current_heading: float, direction: int, directions: int) -> float:
    """World Z rotation (radians, counter-clockwise from above) turning an avatar facing
    ``current_heading`` to face Factorio ``direction``."""
    target = direction_angle(direction, directions)
    return math.radians(-((target - current_heading) % 360.0))


def frame_time(frame_range, anim, frame: int) -> float:
    """The action time of frame ``frame`` (0-based) of contract animation ``anim``."""
    if not 0 <= frame < anim.frames:
        raise IndexError(f"frame {frame} out of range 0..{anim.frames - 1}")
    return animation_sample_times(frame_range, anim)[frame]


def shadow_frame(alpha: np.ndarray) -> np.ndarray:
    """A shadow frame for ``output/sheets.py``: black, alpha = shadow strength."""
    out = np.zeros((*alpha.shape, 4), dtype=np.uint8)
    out[:, :, 3] = alpha
    return out


# --- scene ---------------------------------------------------------------------------------


def avatar_objects(scene):
    """Objects that render as the avatar: everything rendered except the scene's own camera,
    sun and shadow catcher (props included)."""
    own = render_scene.own_objects(scene)
    skip = {own.get(role) for role in (render_scene.CAMERA, render_scene.SUN,
                                       render_scene.SHADOW_CATCHER)}
    return [obj for obj in scene.objects
            if obj not in skip and not obj.hide_render and hasattr(obj, "visible_camera")]


def setup(scene, engine_id: str = DEFAULT_ENGINE,
          resolution: int = DEFAULT_RESOLUTION) -> Engine:
    """Render settings shared by both passes: engine, material look (``render/toon.py``),
    transparent film, 8-bit RGBA PNG, plain sRGB colour, camera framed on ``full_box()`` at
    ``resolution``. Idempotent."""
    eng = engine(engine_id)
    resolution = check_resolution(resolution)
    if render_scene.CAMERA not in render_scene.own_objects(scene):
        raise PassError("no Factorio camera: run render.scene.build first")
    eng.setup(scene)
    toon.sync(scene)
    render = scene.render
    render.film_transparent = True
    render.use_file_extension = False
    render.dither_intensity = 0.0
    image = render.image_settings
    image.file_format = "PNG"
    image.color_mode = "RGBA"
    image.color_depth = "8"
    view = scene.view_settings
    view.view_transform = VIEW_TRANSFORM
    view.look = "None"
    view.exposure = 0.0
    view.gamma = 1.0
    view.use_curve_mapping = False
    render_scene.frame_camera(scene, render_scene.full_box().scaled(resolution), resolution)
    return eng


@contextmanager
def posed(scene, tier_id: str, animation_name: str, direction: int, frame: int):
    """Pose the scene's avatar for one frame; the armature's transform is put back after.

    Applies the tier's outfit look (``render/look.py``), shows the animation's prop, puts
    the armature back to the file's own pose (``motion.actions.restore_file_pose``: channels
    the action doesn't key never keep what an earlier animation left), plays its action
    (``motion.actions.action_for``) at the frame's sample time, and turns the
    armature about the anchor (world Z axis) to face ``direction``. The flipped shadow
    animation is also mirrored left-right (world X). The look, prop, action and scene frame
    stay set afterwards.
    """
    from mathutils import Matrix

    from ..motion.actions import Rig, action_for, assign_action, restore_file_pose
    from . import look

    anim = animation(tier_id, animation_name)
    if not 0 <= direction < anim.directions:
        raise IndexError(f"direction {direction} out of range 0..{anim.directions - 1}")
    armature = render_scene.armature_of(scene)
    if armature is None:
        raise PassError("no armature: set the scene's armature first")

    look.apply(scene, tier_id)
    render_scene.show_prop(scene, anim.prop)
    restore_file_pose(armature)  # before action_for: a new built-in reads the unmapped bones
    action = action_for(scene, armature, tier_id, animation_name)
    assign_action(armature, action)
    time = frame_time(tuple(action.frame_range), anim, frame)
    whole = math.floor(time)
    scene.frame_set(whole, subframe=time - whole)

    base = armature.matrix_world.copy()
    forward = base.to_3x3() @ Rig(armature).frame.col[1]
    turn = Matrix.Rotation(turn_z(heading_deg(forward.x, forward.y), direction,
                                  anim.directions), 4, "Z")
    if animation_name == FLIPPED_SHADOW:
        turn = Matrix.Diagonal((-1.0, 1.0, 1.0, 1.0)) @ turn
    armature.matrix_world = turn @ base
    try:
        yield armature
    finally:
        armature.matrix_world = base


def render_layer(scene, layer: str, box, path, engine_id: str = DEFAULT_ENGINE,
                 quality: str = DEFAULT_QUALITY, resolution: int = DEFAULT_RESOLUTION) -> Path:
    """Render the posed scene's ``layer`` (``MAIN`` or ``SHADOW``) inside crop ``box`` (the
    contract's 1× box) to ``path`` at exactly ``box.scaled(resolution)``'s size, with the
    engine's ``quality`` preset. Call :func:`setup` with the same engine and resolution
    first. Written via a ``.tmp`` file, so an interrupted render never leaves a half-written
    frame under the real name."""
    import bpy

    eng = engine(engine_id)
    check_quality(quality)
    resolution = check_resolution(resolution)
    box = box.scaled(resolution)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    render = scene.render
    render_scene.set_border(scene, box, render_scene.full_box().scaled(resolution))
    render.use_crop_to_border = True
    render.filepath = str(tmp)
    passes = {MAIN: eng.colour, SHADOW: eng.shadow}
    if layer not in passes:
        raise KeyError(f"unknown layer {layer!r}")
    try:
        with passes[layer](scene, quality):
            bpy.ops.render.render(write_still=True, scene=scene.name)
        size = read_png_size(tmp)
        if size != (box.width, box.height):
            raise PassError(f"{path.name}: rendered {size[0]}×{size[1]}, "
                            f"crop box is {box.width}×{box.height}")
        if layer == SHADOW:
            write_png(tmp, shadow_frame(eng.shadow_alpha(read_png(tmp))))
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()
    return path


def render_frame(scene, frame_dir, tier_id: str, animation_name: str, direction: int,
                 frame: int, engine_id: str = DEFAULT_ENGINE, quality: str = DEFAULT_QUALITY,
                 resolution: int = DEFAULT_RESOLUTION) -> dict:
    """Render every layer of one frame into ``frame_dir`` (at ``frame_path`` names).
    Returns ``{layer: path}``. The scene needs ``render.scene.build`` and a mapped
    armature (``Scene.factorio_avatar_baker_armature``)."""
    anim = animation(tier_id, animation_name)
    setup(scene, engine_id, resolution)
    written = {}
    with posed(scene, tier_id, animation_name, direction, frame):
        for layer in anim.layers:
            path = Path(frame_dir) / frame_path(tier_id, animation_name, direction, frame, layer)
            written[layer] = render_layer(scene, layer, anim.boxes[layer], path, engine_id,
                                          quality, resolution)
    return written
