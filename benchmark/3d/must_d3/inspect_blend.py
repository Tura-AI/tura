"""Read-only inspection. Run from audit.py through Blender --disable-autoexec."""
from collections import Counter
import json
from pathlib import Path
import sys
import bpy
from mathutils import Vector


def bounds(obj):
    corners = [obj.matrix_world @ Vector(v) for v in obj.bound_box]
    return [[round(fn(c[i] for c in corners), 6) for i in range(3)] for fn in (min, max)]


def textures(obj):
    return sorted({n.image.name for slot in obj.material_slots if slot.material and slot.material.node_tree
                   for n in slot.material.node_tree.nodes if n.type == "TEX_IMAGE" and n.image})

out = Path(sys.argv[sys.argv.index("--") + 1])
scenes = []
for scene in bpy.data.scenes:
    cameras = [obj for obj in scene.objects if obj.type == "CAMERA"]
    transforms = {c.name: set() for c in cameras}
    for i in range(17):
        scene.frame_set(round(scene.frame_start + (scene.frame_end - scene.frame_start) * i / 16))
        for camera in cameras:
            transform = tuple(round(x, 5) for row in camera.matrix_world for x in row)
            transforms[camera.name].add(transform + (round(camera.data.lens, 3),))
    scenes.append(dict(
        name=scene.name, objects=len(scene.objects), types=dict(Counter(o.type for o in scene.objects)),
        collections=[x.name for x in scene.collection.children],
        meters_per_unit=scene.unit_settings.scale_length, frame_start=scene.frame_start,
        frame_end=scene.frame_end, fps=scene.render.fps / scene.render.fps_base,
        engine=scene.render.engine, camera=scene.camera.name if scene.camera else None,
        sampled_camera_poses={k: len(v) for k, v in transforms.items()},
        camera_markers=[m.name for m in scene.timeline_markers if m.camera],
        text=[o.data.body[:240] for o in scene.objects if o.type == "FONT"],
        geometry=[dict(name=o.name, dimensions=[round(x, 4) for x in o.dimensions],
                       location=[round(x, 4) for x in o.matrix_world.translation],
                       bounds=bounds(o), images=textures(o))
                  for o in scene.objects if o.type in {"MESH", "CURVE"}],
    ))
missing = []
external = []
for kind in ("images", "fonts", "libraries", "movieclips", "sounds"):
    for asset in getattr(bpy.data, kind):
        filepath = getattr(asset, "filepath", "")
        if not filepath or filepath == "<builtin>" or getattr(asset, "packed_file", None):
            continue
        p = Path(bpy.path.abspath(filepath, library=asset.library))
        external.append(asset.name)
        if not p.is_file():
            missing.append(asset.name)
info = dict(blender=bpy.app.version_string, scenes=scenes, materials=len(bpy.data.materials),
            images=[im.name for im in bpy.data.images], external=external, missing=missing,
            packed_images=sum(bool(i.packed_file) for i in bpy.data.images))
out.write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf8")
