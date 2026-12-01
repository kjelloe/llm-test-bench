"""Runs model.py's build() in an empty Blender scene and exports the result as glTF (Y up, modifiers applied).
blender -b --factory-startup --python tools/run_blender.py -- model.glb"""
import importlib.util
import sys

import bpy

out = sys.argv[sys.argv.index("--") + 1]
bpy.ops.wm.read_factory_settings(use_empty=True)
spec = importlib.util.spec_from_file_location("model", "model.py")
model = importlib.util.module_from_spec(spec)
spec.loader.exec_module(model)
model.build()
bpy.ops.export_scene.gltf(filepath=out, export_format="GLB", export_yup=True, export_apply=True)
