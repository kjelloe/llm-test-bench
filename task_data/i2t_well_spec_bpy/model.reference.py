import math
import bpy


def hex_color(h):
    """'#rrggbb' (sRGB, as in SVG/CSS) to Blender's linear RGBA."""
    def lin(c):
        c /= 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    return (lin(int(h[1:3], 16)), lin(int(h[3:5], 16)), lin(int(h[5:7], 16)), 1.0)


def material(name, hexc):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = hex_color(hexc)
    return m


def add(obj, mat):
    obj.data.materials.append(mat)
    return obj


# The well from h291/well.svg: 100 px = 1 m, centred on x = 384, ground at y = 560 (z = (560 - y) / 100)
def build():
    wall, water, wood, beam, roof, metal, bucket = (material(*a) for a in (("wall", "#9b9a93"), ("water", "#2f4a5a"),
        ("post", "#7a5230"), ("beam", "#5a3b22"), ("roof", "#a84a32"), ("rope", "#4a4a4a"), ("bucket", "#6b6b6b")))
    bpy.ops.mesh.primitive_cylinder_add(vertices=48, radius=2.0, depth=1.6, location=(0, 0, 0.8)); add(bpy.context.object, wall)
    bpy.ops.mesh.primitive_cylinder_add(vertices=48, radius=1.92, depth=0.04, location=(0, 0, 1.6)); add(bpy.context.object, water)
    for x in (-1.59, 1.59):
        bpy.ops.mesh.primitive_cube_add(size=1, location=(x, 0, 2.55)); o = bpy.context.object; o.scale = (0.22, 0.22, 2.1); add(o, wood)
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, 3.55)); o = bpy.context.object; o.scale = (3.68, 0.3, 0.18); add(o, beam)
    bpy.ops.mesh.primitive_cone_add(vertices=4, radius1=4.28 / math.sqrt(2), depth=1.36, location=(0, 0, 3.64 + 0.68))
    o = bpy.context.object; o.rotation_euler[2] = math.pi / 4; add(o, roof)
    bpy.ops.mesh.primitive_cylinder_add(vertices=32, radius=0.26, depth=0.2, location=(0, 0, 2.9), rotation=(math.pi / 2, 0, 0)); add(bpy.context.object, beam)
    bpy.ops.mesh.primitive_cylinder_add(vertices=12, radius=0.04, depth=0.96, location=(0, 0, 2.16)); add(bpy.context.object, metal)
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, 1.54)); o = bpy.context.object; o.scale = (0.56, 0.5, 0.52); add(o, bucket)
