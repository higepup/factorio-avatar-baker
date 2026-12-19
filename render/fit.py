# SPDX-License-Identifier: GPL-3.0-or-later
"""Crop-box fit check: does the posed avatar stay inside each animation's crop boxes?

Long parts of an avatar (a tail, ears, hair) can stick out of the fixed crop boxes of
``contract.animations``; those pixels are cut off the sprite without a word. :func:`check`
poses the avatar for sample frames of every tier and animation (``render.passes.posed``:
the tier's look, prop, action and time), reads the evaluated meshes (after armature
deformation), turns them to every direction, projects them with the sprite camera
(``contract.camera.project``) and, for the shadow layer, onto the ground along the sun
(``contract.camera.shadow_point``), and reports how far they reach past each box.

It is a warning only: nothing here stops a render.

Speed: a heading is a turn of the whole armature about the anchor, so one evaluation per
(look, action, time) serves every direction (and the flipped shadow, which is its mirror
image); the turn and the projection are numpy maths on the vertex array. Large meshes are
decimated to ``MAX_POINTS`` vertices per object.

The maths (projection, turns, overflow, the report text) is plain Python and numpy, tested
without Blender; the functions that read a scene import Blender modules inside.
"""

import math
from dataclasses import dataclass

import numpy as np

from ..contract import camera as cam
from ..contract.animations import FLIPPED_SHADOW, MAIN, SHADOW, TIERS, Box
from .passes import turn_z

#: Sample frames per animation (evenly spaced, first and last included).
SAMPLE_FRAMES = 6
#: Overflow up to this many pixels is anti-aliasing noise, not a cut-off part.
TOLERANCE_PX = 0.5
#: Vertices read per object at most; larger meshes are decimated by a stride.
MAX_POINTS = 50_000

SIDES = ("left", "top", "right", "bottom")

COMPASS = ("north", "north-east", "east", "south-east", "south", "south-west", "west",
           "north-west")


# --- projection (pure) ---------------------------------------------------------------------


def _linear(fn, rows):
    """The matrix of a linear map given as a function of ``(x, y, z)``."""
    columns = [fn(*unit)[:rows] for unit in ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))]
    return np.array(columns, dtype=np.float64).T


#: ``contract.camera.project`` as a 2×3 matrix (it is linear: an orthographic camera
#: through the anchor), so whole vertex arrays project at once.
PROJECTION = _linear(cam.project, 2)
#: ``contract.camera.shadow_point`` (onto z = 0 along the sun) as a 3×3 matrix.
SHADOW_CAST = _linear(cam.shadow_point, 3)


def project_points(points) -> np.ndarray:
    """``(n, 3)`` world points → ``(n, 2)`` image pixels around the anchor (y down)."""
    return np.asarray(points, dtype=np.float64).reshape(-1, 3) @ PROJECTION.T


def shadow_pixels(points) -> np.ndarray:
    """Image pixels of the shadows ``(n, 3)`` world points cast on the ground."""
    return project_points(np.asarray(points, dtype=np.float64).reshape(-1, 3) @ SHADOW_CAST.T)


def layer_pixels(points, layer: str) -> np.ndarray:
    """Image pixels of ``points`` in a sprite layer: the points (``MAIN``) or their shadows."""
    return shadow_pixels(points) if layer == SHADOW else project_points(points)


def ground_point(u: float, v: float) -> tuple[float, float, float]:
    """A world point on the ground (z = 0) that projects to image pixel ``(u, v)``; with an
    orthographic camera any point on its view ray would do. For drawing boxes in 3D."""
    a = PROJECTION[:, :2]
    x, y = np.linalg.solve(a, np.array([u, v], dtype=np.float64))
    return float(x), float(y), 0.0


def turned(points, direction: int, directions: int, mirrored: bool = False) -> np.ndarray:
    """World points of an avatar posed facing north (direction 0), turned about the anchor
    to face ``direction`` as ``render.passes.posed`` turns it. ``mirrored`` points (the
    flipped shadow) are mirrored in world X after the turn, so the input is mirrored too."""
    pts = np.array(points, dtype=np.float64).reshape(-1, 3)
    if mirrored:
        pts[:, 0] *= -1.0
    angle = turn_z(0.0, direction, directions)
    c, s = math.cos(angle), math.sin(angle)
    x, y = pts[:, 0].copy(), pts[:, 1].copy()
    pts[:, 0] = c * x - s * y
    pts[:, 1] = s * x + c * y
    if mirrored:
        pts[:, 0] *= -1.0
    return pts


# --- overflow (pure) -----------------------------------------------------------------------


@dataclass(frozen=True)
class Overflow:
    """Pixels past each edge of a crop box (0 where nothing crosses it)."""

    left: float = 0.0
    top: float = 0.0
    right: float = 0.0
    bottom: float = 0.0

    @property
    def worst(self) -> float:
        return max(self.left, self.top, self.right, self.bottom)

    @property
    def side(self) -> str:
        """The edge crossed farthest."""
        return max(SIDES, key=lambda name: getattr(self, name))


def overflow(pixels, box: Box) -> Overflow:
    """How far ``(n, 2)`` image pixels reach past ``box``."""
    px = np.asarray(pixels, dtype=np.float64).reshape(-1, 2)
    if not len(px):
        return Overflow()
    xs, ys = px[:, 0], px[:, 1]
    return Overflow(
        max(0.0, box.left - float(xs.min())),
        max(0.0, box.top - float(ys.min())),
        max(0.0, float(xs.max()) - box.right),
        max(0.0, float(ys.max()) - box.bottom),
    )


def worst_index(pixels, box: Box) -> int:
    """Index of the pixel farthest outside ``box`` (for naming the part that sticks out)."""
    px = np.asarray(pixels, dtype=np.float64).reshape(-1, 2)
    past = np.maximum.reduce([box.left - px[:, 0], px[:, 0] - box.right,
                              box.top - px[:, 1], px[:, 1] - box.bottom])
    return int(np.argmax(past))


def crossings(pixels, box: Box, tolerance: float = TOLERANCE_PX) -> dict:
    """``{side: (start, end)}``: the stretch of each crossed edge that the points cross,
    in image pixels along the edge (x for top/bottom, y for left/right), clamped to the
    edge. The overlay draws these stretches red."""
    px = np.asarray(pixels, dtype=np.float64).reshape(-1, 2)
    found = {}
    if not len(px):
        return found
    xs, ys = px[:, 0], px[:, 1]
    outside = {
        "left": (xs < box.left - tolerance, ys, box.top, box.bottom),
        "right": (xs > box.right + tolerance, ys, box.top, box.bottom),
        "top": (ys < box.top - tolerance, xs, box.left, box.right),
        "bottom": (ys > box.bottom + tolerance, xs, box.left, box.right),
    }
    for side, (mask, along, low, high) in outside.items():
        if mask.any():
            span = along[mask]
            start = min(max(float(span.min()), low), high)
            end = min(max(float(span.max()), low), high)
            found[side] = (start, end)
    return found


def edge_segments(box: Box, crossed: dict) -> list:
    """The box outline as ``((u0, v0), (u1, v1), crossed)`` image-pixel segments: each
    edge split so the stretches in ``crossed`` (from :func:`crossings`) are their own
    segments, marked True. For the overlay, which draws those red."""
    edges = {
        "top": lambda a: (a, box.top),
        "bottom": lambda a: (a, box.bottom),
        "left": lambda a: (box.left, a),
        "right": lambda a: (box.right, a),
    }
    ranges = {"top": (box.left, box.right), "bottom": (box.left, box.right),
              "left": (box.top, box.bottom), "right": (box.top, box.bottom)}
    segments = []
    for side, point in edges.items():
        low, high = ranges[side]
        span = crossed.get(side)
        if span is None:
            segments.append((point(low), point(high), False))
            continue
        start, end = span
        if end - start < 1.0:  # a single point crosses: mark a short stretch around it
            start, end = max(low, start - 2.0), min(high, end + 2.0)
        for a, b, red in ((low, start, False), (start, end, True), (end, high, False)):
            if b > a:
                segments.append((point(a), point(b), red))
    return segments


# --- report (pure) -------------------------------------------------------------------------


def direction_label(direction: int, directions: int) -> str:
    """``north``, ``south-west``, ... for multiples of 45°, else the heading in degrees."""
    angle = 360.0 * direction / directions
    eighth = angle / 45.0
    if abs(eighth - round(eighth)) < 1e-9:
        return COMPASS[round(eighth) % 8]
    return f"{angle:g}°"


def animation_label(name: str) -> str:
    return name.replace("_", " ")


@dataclass(frozen=True)
class FitIssue:
    """The worst overflow of one tier, animation, layer and direction over its samples."""

    tier: str
    animation: str
    layer: str
    direction: int
    directions: int
    frame: int  # 0-based sprite frame of the worst sample
    pixels: float  # how far past the box
    side: str  # left, top, right or bottom
    part: str  # bone or object that sticks out farthest


def summary(issues) -> list[str]:
    """One line per animation and layer: its worst overflow, part and direction.

    ``Tail sticks out of idle by up to 11 px (north)``. More directions affected:
    ``(north and 2 more)``; only some tiers that have the animation: their labels after
    a ``·``. Worst first.
    """
    groups = {}
    for issue in issues:
        groups.setdefault((issue.animation, issue.layer), []).append(issue)
    lines = []
    for (name, layer), group in groups.items():
        worst = max(group, key=lambda i: i.pixels)
        directions = {i.direction for i in group}
        where = direction_label(worst.direction, worst.directions)
        if len(directions) > 1:
            where += f" and {len(directions) - 1} more"
        target = animation_label(name) + (" shadow" if layer == SHADOW else "")
        text = (f"{worst.part} sticks out of {target} by up to {math.ceil(worst.pixels)} px "
                f"({where})")
        tiers = {i.tier for i in group}
        having = [t for t in TIERS if name in t.animation_names]
        if len(tiers) < len(having):
            text += " · " + ", ".join(t.label for t in having if t.id in tiers)
        lines.append((worst.pixels, text))
    return [text for _px, text in sorted(lines, key=lambda item: -item[0])]


def sample_frames(frames: int, count: int = SAMPLE_FRAMES) -> list[int]:
    """``count`` sprite frames (0-based) evenly spread over ``frames``, first and last
    included; every frame when there are no more than ``count``."""
    if frames <= count:
        return list(range(frames))
    return sorted({round(i * (frames - 1) / (count - 1)) for i in range(count)})


def worst_per_direction(points, anim, layer: str, mirrored: bool = False):
    """``{direction: (Overflow, worst point index)}`` of direction-0 ``points`` turned to
    each of ``anim``'s directions, for the directions that cross ``anim.boxes[layer]``."""
    box = anim.boxes[layer]
    found = {}
    for direction in range(anim.directions):
        px = layer_pixels(turned(points, direction, anim.directions, mirrored), layer)
        over = overflow(px, box)
        if over.worst > TOLERANCE_PX:
            found[direction] = (over, worst_index(px, box))
    return found


# --- scene (needs Blender) -----------------------------------------------------------------


@dataclass
class Points:
    """World points of the evaluated meshes and which object and vertex each came from."""

    xyz: np.ndarray  # (n, 3)
    objects: list  # [(object, first point, count, vertex stride)]

    def part(self, index: int) -> str:
        """The bone (strongest vertex group) or object a point belongs to."""
        for obj, first, count, stride in self.objects:
            if first <= index < first + count:
                return part_name(obj, (index - first) * stride)
        return "?"


def part_name(obj, vertex_index: int) -> str:
    """The vertex group with the largest weight on a vertex (named after the bone that moves
    it), else the object's name."""
    data = getattr(obj, "data", None)
    vertices = getattr(data, "vertices", None)
    if vertices is None or vertex_index >= len(vertices):
        return obj.name
    groups = vertices[vertex_index].groups
    best = max(groups, key=lambda g: g.weight, default=None)
    if best is None or best.weight <= 0.0 or best.group >= len(obj.vertex_groups):
        return obj.name
    return obj.vertex_groups[best.group].name


def scene_points(scene, depsgraph=None, objects=None) -> Points:
    """World positions of the evaluated vertices of the objects that render as the avatar
    (``render.passes.avatar_objects``: visible outfit, props; not camera, sun or catcher),
    as they are now."""
    import bpy

    from .look import OUTFIT_TYPES
    from .passes import avatar_objects

    if depsgraph is None:
        depsgraph = bpy.context.evaluated_depsgraph_get()
    if objects is None:
        objects = [obj for obj in avatar_objects(scene) if obj.type in OUTFIT_TYPES]
    chunks, owners, first = [], [], 0
    for obj in objects:
        evaluated = obj.evaluated_get(depsgraph)
        try:
            mesh = evaluated.to_mesh()
        except RuntimeError:
            continue
        if mesh is None:
            continue
        try:
            count = len(mesh.vertices)
            if not count:
                continue
            co = np.empty(count * 3, dtype=np.float32)
            mesh.vertices.foreach_get("co", co)
        finally:
            evaluated.to_mesh_clear()
        stride = max(1, math.ceil(count / MAX_POINTS))
        local = co.reshape(-1, 3)[::stride].astype(np.float64)
        matrix = np.array(evaluated.matrix_world, dtype=np.float64)
        world = local @ matrix[:3, :3].T + matrix[:3, 3]
        chunks.append(world)
        owners.append((obj, first, len(world), stride))
        first += len(world)
    xyz = np.concatenate(chunks) if chunks else np.zeros((0, 3))
    return Points(xyz, owners)


#: Pose-bone transform channels the check's posing overwrites (and puts back).
_POSE_CHANNELS = ("location", "rotation_quaternion", "rotation_euler", "rotation_axis_angle",
                  "scale")


class _KeptState:
    """Puts back what :func:`check` changes: visibility and shape keys of outfit objects and
    props, the armature's action, slot and pose-bone transforms, the current frame, and
    removes the built-in actions posing made."""

    def __init__(self, scene, armature):
        import bpy

        from . import look
        from . import scene as render_scene

        self.scene, self.armature = scene, armature
        own = render_scene.own_objects(scene)
        objects = list(look.outfit_objects(scene).values())
        objects += [own[role] for role in ("gun", "pickaxe") if role in own]
        self.objects = []
        for obj in objects:
            keys = getattr(obj.data, "shape_keys", None)
            blocks = [(b, b.value) for b in keys.key_blocks] if keys is not None else []
            self.objects.append((obj, obj.hide_viewport, obj.hide_render, obj.hide_get(), blocks))
        data = armature.animation_data
        self.action = data.action if data is not None else None
        self.slot = data.action_slot if data is not None else None
        self.frame = (scene.frame_current, scene.frame_subframe)
        self.actions = {action.name_full for action in bpy.data.actions}
        self.pose = [(bone, [tuple(getattr(bone, name)) for name in _POSE_CHANNELS])
                     for bone in armature.pose.bones]

    def restore(self):
        for bone, values in self.pose:
            for name, value in zip(_POSE_CHANNELS, values, strict=True):
                setattr(bone, name, value)
        for obj, hide_viewport, hide_render, hidden, blocks in self.objects:
            obj.hide_viewport = hide_viewport
            obj.hide_render = hide_render
            try:
                obj.hide_set(hidden)
            except RuntimeError:
                pass  # not in the view layer
            for block, value in blocks:
                block.value = value
        data = self.armature.animation_data
        if data is not None:
            data.action = self.action
            if self.action is not None and self.slot is not None:
                try:
                    data.action_slot = self.slot
                except (TypeError, RuntimeError):
                    pass
        frame, subframe = self.frame
        self.scene.frame_set(frame, subframe=subframe)
        # Built-in actions posing had to make: remove them again. Made after Render took
        # the source token, they would change it and re-render those animations next time
        # (docs/fingerprint.md); the workers make their own.
        import bpy

        from ..motion.actions import BUILTIN_KEY

        for action in list(bpy.data.actions):
            if action.name_full not in self.actions and action.get(BUILTIN_KEY) is not None:
                bpy.data.actions.remove(action)


def check(scene, tier_ids=None) -> list[FitIssue]:
    """Fit issues of every tier (or ``tier_ids``), animation, layer and direction, over
    ``sample_frames`` of each animation. Empty when everything fits. The scene's look,
    action and frame are put back afterwards. Needs a mapped armature (``PassError`` from
    ``render.passes.posed`` otherwise). Runs :func:`steps` to the end."""
    run = steps(scene, tier_ids)
    while True:
        try:
            next(run)
        except StopIteration as done:
            return done.value


def steps(scene, tier_ids=None):
    """:func:`check` in slices, for a modal operator: a generator that yields
    ``(done, total)`` after each depsgraph evaluation (the slow part) and returns the
    ``FitIssue`` list (``StopIteration.value``). The scene is in a posed state between two
    steps; it is put back when the generator ends, fails or is closed (``close()`` cancels).
    The plan (tiers, animations, actions, sample times) is made at the first ``next``."""
    import bpy

    from ..motion.actions import action_for
    from . import look
    from . import scene as render_scene
    from .passes import PassError, frame_time, posed

    armature = render_scene.armature_of(scene)
    if armature is None:
        raise PassError("no armature: set the scene's armature first")
    tiers = [t for t in TIERS if tier_ids is None or t.id in tier_ids]
    try:
        stored = look.load(scene)
    except ValueError:
        stored = look.empty_store()
    kept = _KeptState(scene, armature)
    cache = {}
    issues = []
    try:
        plan = []  # (tier, animation, [(frame, key)])
        for t in tiers:
            look_key = repr(look.resolve(stored, t.id))
            for anim in t.animations:
                action = action_for(scene, armature, t.id, anim.name)
                frame_range = tuple(action.frame_range)
                samples = [(frame, (look_key, action.name, anim.prop,
                                    round(frame_time(frame_range, anim, frame), 6)))
                           for frame in sample_frames(anim.frames)]
                plan.append((t, anim, samples))
        total = len({key for _t, _a, samples in plan for _f, key in samples})
        for t, anim, samples in plan:
            mirrored = anim.name == FLIPPED_SHADOW
            worst = {}  # (layer, direction) -> FitIssue
            for frame, key in samples:
                if key not in cache:
                    with posed(scene, t.id, anim.name, 0, frame):
                        points = scene_points(scene, bpy.context.evaluated_depsgraph_get())
                    if mirrored:  # cache the unmirrored pose; turned() mirrors again
                        points.xyz[:, 0] *= -1.0
                    cache[key] = points
                    yield len(cache), total
                points = cache[key]
                for layer in anim.layers:
                    found = worst_per_direction(points.xyz, anim, layer, mirrored)
                    for direction, (over, index) in found.items():
                        old = worst.get((layer, direction))
                        if old is None or over.worst > old.pixels:
                            worst[(layer, direction)] = FitIssue(
                                t.id, anim.name, layer, direction, anim.directions, frame,
                                over.worst, over.side, points.part(index))
            issues.extend(worst[k] for k in sorted(worst))
    finally:
        kept.restore()
    return issues


def current_overflow(scene, box: Box, layer: str = MAIN, depsgraph=None):
    """``(Overflow, crossings)`` of the avatar as it is now (current pose and heading)
    against ``box``: what the viewport overlay draws."""
    points = scene_points(scene, depsgraph)
    px = layer_pixels(points.xyz, layer)
    return overflow(px, box), crossings(px, box)

