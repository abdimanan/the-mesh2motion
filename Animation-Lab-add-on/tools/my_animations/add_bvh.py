"""Adds a motion capture BVH (Mixamo bone names, e.g. from RGB MoCap) to Animation Lab's
My Animations library, retargeted onto the Mesh2Motion Human rig.

    blender -b --factory-startup --python add_bvh.py -- --bvh motion.bvh --name "Testing Motion"
        [--library <My Animations folder>] [--bundled <installed animation_lab/library>]
        [--static <mesh2motion-app/static>] [--category "My Animations"] [--tags "mocap test"]

Retargeting is Animation Lab's Mixamo conversion run the other way: every Human bone gets
the same world rotation change as the BVH bone it maps to (both rigs stand in a T-pose
facing -Y), and the pelvis carries the movement scaled by the ratio of the hip heights.

    W_human(bone, t) = W_bvh(source, t) * O,   O = W_bvh_rest(source)^-1 * W_human_rest(bone)

The clip is saved as an action in <library>/human.blend (marked as an asset, with a
preview), a thumbnail is rendered like the bundled ones, and <library>/catalog.json gets the
entry. Adding a clip with the same name again replaces it.
"""

import argparse
import json
import os
import re
import shutil
import sys
import tempfile

import bpy
from mathutils import Matrix

HERE = os.path.dirname(os.path.abspath(__file__))
ADDON_ROOT = os.path.dirname(os.path.dirname(HERE))  # Animation-Lab-add-on
sys.path.insert(0, ADDON_ROOT)
sys.path.insert(0, os.path.join(ADDON_ROOT, "tools", "build_library"))

from animation_lab.mixamo import MIXAMO_FROM_M2M  # noqa: E402

SKELETON = "human"
RIG = "Human Rig"
PELVIS = "pelvis"


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser(description="Add a BVH to Animation Lab's My Animations")
    p.add_argument("--bvh", required=True)
    p.add_argument("--name", required=True)
    # default: the my-animations folder next to this tool, synced by the panel's Pull / Push
    p.add_argument("--library", default=os.path.join(ADDON_ROOT, "my-animations"))
    p.add_argument("--bundled", default="", help="bundled library folder (default: the installed add-on's)")
    p.add_argument("--static", default=os.path.join(os.path.dirname(ADDON_ROOT), "mesh2motion-app", "static"))
    p.add_argument("--category", default="My Animations")
    p.add_argument("--tags", default="mocap")
    p.add_argument("--no-thumbnail", action="store_true")
    return p.parse_args(argv)


def bundled_library(arg):
    candidates = [arg] if arg else []
    ext = bpy.utils.user_resource("EXTENSIONS")
    candidates += [os.path.join(ext, "user_default", "animation_lab", "library"),
                   os.path.join(ADDON_ROOT, "animation_lab", "library")]
    for c in candidates:
        if c and os.path.isfile(os.path.join(c, f"{SKELETON}.blend")):
            return c
    raise SystemExit("Animation Lab's bundled library was not found; pass --bundled")


def slug(name):
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "clip"


def rot(matrix):
    return matrix.to_3x3().normalized().to_quaternion()


def retarget(scene, source, rig, name, fps):
    names = {bone.name for bone in source.data.bones}
    target_of = {m2m: mixamo for m2m, mixamo in MIXAMO_FROM_M2M.items()
                 if mixamo in names and m2m in rig.data.bones}
    if PELVIS not in target_of:
        raise SystemExit("The BVH has no Hips bone (Mixamo names expected)")

    source_rest = {s: source.matrix_world @ source.data.bones[s].matrix_local for s in target_of.values()}
    target_rest = {b.name: rig.matrix_world @ b.matrix_local for b in rig.data.bones}
    offsets = {t: rot(source_rest[s]).inverted() @ rot(target_rest[t]) for t, s in target_of.items()}

    hips_src_rest = source_rest[target_of[PELVIS]].to_translation()
    hips_tgt_rest = target_rest[PELVIS].to_translation()
    src_h = hips_src_rest.z - source.matrix_world.to_translation().z
    tgt_h = hips_tgt_rest.z - rig.matrix_world.to_translation().z
    ratio = tgt_h / src_h if abs(src_h) > 1e-9 else 1.0

    to_rig = rig.matrix_world.inverted()
    rig_rot = rot(rig.matrix_world).inverted()
    bones = sorted(rig.data.bones, key=lambda b: len(b.parent_recursive))
    rest_rel = {b.name: (b.parent.matrix_local.inverted() @ b.matrix_local) if b.parent else b.matrix_local.copy()
                for b in bones}

    start, end = (round(v) for v in source.animation_data.action.frame_range)
    frames = list(range(start, end + 1))
    rot_keys = {t: [] for t in target_of}
    loc_keys = []
    for frame in frames:
        scene.frame_set(frame)
        src_pose = {s: source.matrix_world @ source.pose.bones[s].matrix for s in target_of.values()}
        pose = {}
        for bone in bones:
            parent = pose[bone.parent.name] if bone.parent else Matrix.Identity(4)
            rel = rest_rel[bone.name]
            if bone.name in target_of:
                rotation = rig_rot @ (rot(src_pose[target_of[bone.name]]) @ offsets[bone.name])
            else:
                rotation = (parent @ rel).to_quaternion()  # unmapped bones stay at rest
            if bone.name == PELVIS:
                travel = (src_pose[target_of[PELVIS]].to_translation() - hips_src_rest) * ratio
                wanted = Matrix.LocRotScale(to_rig @ (hips_tgt_rest + travel), rotation, None)
                basis = rel.inverted() @ parent.inverted() @ wanted
                loc_keys.append(basis.to_translation())
                basis_rot = basis.to_quaternion()
            else:
                basis_rot = rel.to_quaternion().inverted() @ parent.to_quaternion().inverted() @ rotation
                basis = basis_rot.to_matrix().to_4x4()
            if bone.name in rot_keys:
                keys = rot_keys[bone.name]
                if keys and keys[-1].dot(basis_rot) < 0:
                    basis_rot.negate()
                keys.append(basis_rot.normalized())
            pose[bone.name] = parent @ rel @ basis

    action = bpy.data.actions.new(name)
    slot = action.slots.new(id_type="OBJECT", name=rig.name)
    bag = action.layers.new("Animation Lab").strips.new(type="KEYFRAME").channelbag(slot, ensure=True)

    def curve(path, index, values):
        fc = bag.fcurves.new(path, index=index)
        fc.keyframe_points.add(len(frames))
        fc.keyframe_points.foreach_set("co", [v for f, k in zip(frames, values) for v in (f, k)])
        for point in fc.keyframe_points:
            point.interpolation = "LINEAR"
        fc.update()

    for bone_name, keys in rot_keys.items():
        for i in range(4):
            curve(f'pose.bones["{bone_name}"].rotation_quaternion', i, [k[i] for k in keys])
    for i in range(3):
        curve(f'pose.bones["{PELVIS}"].location', i, [k[i] for k in loc_keys])
    action["animation_lab_fps"] = fps
    return action, start, end, len(target_of)


def render_thumbnail(scene, rig, action, static_dir, path):
    from render_thumbnails import (borrow_model, camera_rotation, frame_camera, render_to,  # noqa: E402
                                   setup_render, telling_frame)
    from skeletons import SKELETONS  # noqa: E402
    skeleton = next(s for s in SKELETONS if s.key == SKELETON)
    work = tempfile.mkdtemp(prefix="animation-lab-my-")
    try:
        meshes = borrow_model(skeleton, static_dir, rig, work)
        camera = setup_render(scene)
        rotation = camera_rotation()
        ad = rig.animation_data_create()
        ad.action = action
        ad.action_slot = action.slots[0]
        scene.frame_set(telling_frame(scene, rig, action))
        frame_camera(camera, meshes, rotation)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        render_to(scene, path)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main():
    args = parse_args()
    library_dir = os.path.abspath(args.library)
    os.makedirs(library_dir, exist_ok=True)
    blend_path = os.path.join(library_dir, f"{SKELETON}.blend")
    catalog_path = os.path.join(library_dir, "catalog.json")
    clip = slug(args.name)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene

    # clips already in My Animations (kept, except one of the same name)
    kept = []
    if os.path.isfile(blend_path):
        with bpy.data.libraries.load(blend_path) as (src, dst):
            dst.actions = [a for a in src.actions if a != args.name]
        kept = [a for a in dst.actions if a is not None]

    with bpy.data.libraries.load(os.path.join(bundled_library(args.bundled), f"{SKELETON}.blend")) as (src, dst):
        dst.objects = [RIG]
    rig = dst.objects[0]
    scene.collection.objects.link(rig)
    if rig.animation_data:
        rig.animation_data.action = None

    bpy.ops.import_anim.bvh(filepath=os.path.abspath(args.bvh), rotate_mode="NATIVE",
                            update_scene_fps=True, update_scene_duration=True)
    source = bpy.context.active_object
    fps = round(scene.render.fps / scene.render.fps_base)

    action, start, end, mapped = retarget(scene, source, rig, args.name, fps)
    bpy.data.objects.remove(source, do_unlink=True)
    print(f"add_bvh: {args.name}: frames {start}-{end} at {fps} fps, {mapped} bones mapped")

    thumbnail = f"thumbnails/{SKELETON}/{clip}.png"
    if not args.no_thumbnail:
        scene.render.fps = fps
        render_thumbnail(scene, rig, action, args.static, os.path.join(library_dir, thumbnail))

    action.asset_mark()
    action.asset_data.description = f"Motion capture: {args.name}"
    if not args.no_thumbnail:
        from render_thumbnails import set_preview  # noqa: E402
        set_preview(action, os.path.join(library_dir, thumbnail))
    for a in kept + [action]:
        a.use_fake_user = True
    bpy.data.libraries.write(blend_path, set(kept + [action]), fake_user=True, compress=True)

    catalog = {"format_version": 1, "animations": []}
    if os.path.isfile(catalog_path):
        with open(catalog_path, encoding="utf-8") as f:
            catalog = json.load(f)
    entry_id = f"my/{SKELETON}/{clip}"
    tags = sorted({w for w in re.split(r"[\s,]+", f"{args.name} {args.tags} {SKELETON} my".lower()) if w})
    entry = {
        "id": entry_id, "name": args.name, "action": action.name, "skeleton": SKELETON, "pack": "my",
        "category": args.category, "tags": tags, "frame_start": start, "frame_end": end, "fps": fps,
        "duration": round((end - start) / fps, 3), "root_motion": False,
        "blend_file": f"{SKELETON}.blend", "thumbnail": None if args.no_thumbnail else thumbnail,
        "source": os.path.basename(args.bvh),
    }
    catalog["animations"] = [e for e in catalog["animations"] if e["id"] != entry_id] + [entry]
    with open(catalog_path, "w", encoding="utf-8") as f:
        json.dump(catalog, f, indent=2, ensure_ascii=False)
        f.write("\n")
    print(f"add_bvh: saved {entry_id} -> {library_dir}")


if __name__ == "__main__":
    main()
