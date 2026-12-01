import bpy


def hex_color(h):
    """'#rrggbb' (sRGB, as in SVG/CSS) to Blender's linear RGBA, for a Principled BSDF's Base Color."""
    def lin(c):
        c /= 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    return (lin(int(h[1:3], 16)), lin(int(h[3:5], 16)), lin(int(h[5:7], 16)), 1.0)


def material(name, hexc):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = hex_color(hexc)
    return m


def build():
    """Build the object in the (empty) scene: Z up, its front facing -Y (Blender's front view), real size in metres."""
