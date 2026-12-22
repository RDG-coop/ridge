"""Planting's Opacity (0.105.22, Fen 261222: "a universal opacity setting ... at the top of the plantings panel, there
would be a transparency or opacity from 0 to 100, and changing it to say 50% would make all the plants show 50%
transparent"): every plant drawn so, the Plantings' and the Planting Areas' (their plants are instances of the
`plant_library` objects).

Display only, nothing written to the IFC. Each material of a plant gets, once, one shared node group between its
shader and its output: a Mix Shader with a Transparent BSDF, whose factor is the group's one Value. A change is that
value, read by every plant's material at once; and each material's viewport color's alpha, and a plant's object
color's alpha (a plant drawn with no material), for Solid view. At 100 %
nothing is changed in a material that was never made see-through."""

from __future__ import annotations

import bpy

GROUP = "Ridge plant opacity"
NODE = "Ridge opacity"
KINDS = ("plant", "plant_library")


def _group():
    g = bpy.data.node_groups.get(GROUP)
    if g is not None:
        return g
    g = bpy.data.node_groups.new(GROUP, "ShaderNodeTree")
    g.interface.new_socket("Shader", in_out="INPUT", socket_type="NodeSocketShader")
    g.interface.new_socket("Shader", in_out="OUTPUT", socket_type="NodeSocketShader")
    gi, go = g.nodes.new("NodeGroupInput"), g.nodes.new("NodeGroupOutput")
    value = g.nodes.new("ShaderNodeValue")
    value.name = "Opacity"
    value.outputs[0].default_value = 1.0
    clear = g.nodes.new("ShaderNodeBsdfTransparent")
    mix = g.nodes.new("ShaderNodeMixShader")
    g.links.new(value.outputs[0], mix.inputs[0])
    g.links.new(clear.outputs[0], mix.inputs[1])
    g.links.new(gi.outputs[0], mix.inputs[2])
    g.links.new(mix.outputs[0], go.inputs[0])
    return g


def materials() -> list:
    """Every material a plant is drawn with."""
    seen, out = set(), []
    for o in bpy.data.objects:
        if o.get("ridge_kind") not in KINDS:
            continue
        for slot in o.material_slots:
            m = slot.material
            if m is not None and m.name not in seen:
                seen.add(m.name)
                out.append(m)
    return out


def _wrap(mat) -> bool:
    """Its output fed through the shared group (once). False when it has no nodes to wrap."""
    if not mat.use_nodes or mat.node_tree is None:
        return False
    nt = mat.node_tree
    if nt.nodes.get(NODE) is not None:
        return True
    out = next((n for n in nt.nodes if n.type == "OUTPUT_MATERIAL" and n.is_active_output), None)
    if out is None or not out.inputs["Surface"].links:
        return False
    src = out.inputs["Surface"].links[0].from_socket
    node = nt.nodes.new("ShaderNodeGroup")
    node.name = node.label = NODE
    node.node_tree = _group()
    node.location = (out.location.x - 200, out.location.y)
    nt.links.new(src, node.inputs[0])
    nt.links.new(node.outputs[0], out.inputs["Surface"])
    if hasattr(mat, "surface_render_method"):  # (EEVEE from Blender 4.2)
        mat.surface_render_method = "DITHERED"
    elif hasattr(mat, "blend_method"):
        mat.blend_method = "HASHED"
    return True


def apply(percent=None) -> int:
    """Every plant drawn at the scene's Opacity (or `percent`). Returns how many materials it reached."""
    sc = bpy.context.scene
    pct = float(getattr(sc, "ridge_plant_opacity", 100) if percent is None else percent)
    op = min(max(pct, 0.0), 100.0) / 100.0
    group = bpy.data.node_groups.get(GROUP)
    for o in bpy.data.objects:  # (a plant drawn with no material: its object color, which Solid view shows)
        if o.get("ridge_kind") in KINDS and abs(o.color[3] - op) > 1e-6:
            o.color = (*o.color[:3], op)
    if op >= 1.0 and group is None:
        return 0  # (never made see-through: nothing more to change)
    n = 0
    for m in materials():
        if op < 1.0 or (m.node_tree is not None and m.node_tree.nodes.get(NODE) is not None):
            _wrap(m)
        if abs(m.diffuse_color[3] - op) > 1e-6:
            m.diffuse_color = (*m.diffuse_color[:3], op)  # (Solid view)
        n += 1
    group = bpy.data.node_groups.get(GROUP)
    if group is not None:
        value = group.nodes["Opacity"].outputs[0]
        if abs(value.default_value - op) > 1e-6:
            value.default_value = op
    return n
