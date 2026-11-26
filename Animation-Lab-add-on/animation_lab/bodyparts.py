"""Body parts: apply, push or preview only some parts of a Human animation (e.g. just the
legs of a walk, or just the hands).

The library clip is not changed: the parts that are switched off are left out of a copy of
the action ("Walk [Lower Body]"). On an armature's active action those bones then keep their
rest pose; in the NLA Editor they come from the strips below, which is how animations are
layered (walk on the legs, wave on the arms).

Works on the Mesh2Motion Human rig and on Mixamo armatures (Mixamo mode), whose bones are
sorted into the same parts through the Mixamo bone map.
"""

import re

import bpy

from . import mixamo

PARTS = (
    # (key, label) in the order of the BoolVectorProperty on the panel state
    ("HEAD", "Head"),
    ("SPINE", "Spine"),
    ("HIPS", "Hips"),
    ("ARM_L", "Left Arm"),
    ("ARM_R", "Right Arm"),
    ("HAND_L", "Left Hand"),
    ("HAND_R", "Right Hand"),
    ("LEG_L", "Left Leg"),
    ("LEG_R", "Right Leg"),
)
INDEX = {key: i for i, (key, _label) in enumerate(PARTS)}

PRESETS = {
    "ALL": ("Full Body", {key for key, _ in PARTS}),
    "UPPER": ("Upper Body", {"HEAD", "SPINE", "ARM_L", "ARM_R", "HAND_L", "HAND_R"}),
    "LOWER": ("Lower Body", {"HIPS", "LEG_L", "LEG_R"}),
    "HANDS": ("Hands", {"HAND_L", "HAND_R"}),
    "ARMS": ("Arms and Hands", {"ARM_L", "ARM_R", "HAND_L", "HAND_R"}),
}

MASK_PROPERTY = "animation_lab_parts"     # e.g. "ARM_L,ARM_R" on a filtered copy
SOURCE_PROPERTY = "animation_lab_part_of"  # name of the action it was filtered from

_M2M_FROM_MIXAMO = {mixamo_name: m2m for m2m, mixamo_name in mixamo.MIXAMO_FROM_M2M.items()}
_FINGER = re.compile(r"^(thumb|index|middle|ring|pinky)_")
_BONE_PATH = re.compile(r'^pose\.bones\["(.+?)"\]')


def part_of(bone_name):
    """The part a Human (or Mixamo) bone belongs to, or None for bones outside every part."""
    if bone_name == "root":
        return "HIPS"  # the Human rig's root carries root motion, like the pelvis
    name = bone_name if bone_name in mixamo.MIXAMO_FROM_M2M else _M2M_FROM_MIXAMO.get(mixamo.short_name(bone_name))
    if name is None:
        return None
    side = "_L" if name.endswith("_l") else "_R" if name.endswith("_r") else ""
    if name in ("root", "pelvis"):
        return "HIPS"
    if name.startswith("spine_"):
        return "SPINE"
    if name.startswith(("neck_", "head")):
        return "HEAD"
    if _FINGER.match(name):
        return "HAND" + side
    if name.startswith(("clavicle_", "upperarm_", "lowerarm_", "hand_")):
        return "ARM" + side
    if name.startswith(("thigh_", "calf_", "foot_", "ball_")):
        return "LEG" + side
    return None


def supported(entry, armature=None):
    """Body parts make sense for Human animations (on the Human rig or a Mixamo armature)."""
    return entry is not None and entry["skeleton"] == mixamo.SKELETON


def enabled(state):
    """The switched-on part keys from the panel state."""
    return {key for key, _ in PARTS if state.body_parts[INDEX[key]]}


def label(parts):
    for name, preset in PRESETS.values():
        if parts == preset:
            return name
    return ", ".join(text for key, text in PARTS if key in parts) or "No Parts"


def _fcurves(action):
    for layer in action.layers:
        for strip in layer.strips:
            for bag in strip.channelbags:
                yield bag, list(bag.fcurves)


def masked(action, parts):
    """The action itself when every part is on, otherwise a copy without the switched-off
    parts (reused when the same copy was made before)."""
    if parts >= set(INDEX):
        return action
    key = ",".join(k for k, _ in PARTS if k in parts)
    for existing in bpy.data.actions:
        if existing.get(SOURCE_PROPERTY) == action.name and existing.get(MASK_PROPERTY) == key:
            return existing

    copy = action.copy()
    copy.name = f"{action.name} [{label(parts)}]"
    copy.use_fake_user = False
    copy[SOURCE_PROPERTY] = action.name
    copy[MASK_PROPERTY] = key
    for bag, curves in _fcurves(copy):
        for curve in curves:
            match = _BONE_PATH.match(curve.data_path)
            if match and part_of(match.group(1)) not in (None, *parts):
                bag.fcurves.remove(curve)
    return copy


def action_for(context, entry, armature, scene_fps, match_scene_fps, mirrored, parts):
    action = mixamo.action_for(context, entry, armature, scene_fps, match_scene_fps, mirrored)
    return masked(action, parts) if supported(entry) else action
