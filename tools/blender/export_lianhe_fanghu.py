"""
将 Heavenward.blend 中的「春秋·莲鹤方壶」（05 双龙承莲 + 06 引吭立鹤）
拆解、保护材质边界减面（~68k 三角面）、法线平滑保护、零黑斑自烘焙 1024px PBR 贴图，
导出为轻量化 GLB 与高清馆藏预览图。
"""
import bpy
import bmesh
import sys
import os
import math
import numpy as np
from mathutils import Vector, Matrix

argv = sys.argv
args = argv[argv.index("--") + 1:] if "--" in argv else []
out_glb = args[0] if len(args) > 0 else "SpringAutumn_LianheFanghu_Master.glb"
out_preview = args[1] if len(args) > 1 else "SpringAutumn_LianheFanghu_Preview.png"
out_verify = args[2] if len(args) > 2 else "SpringAutumn_LianheFanghu_Verify.png"

os.makedirs(os.path.dirname(os.path.abspath(out_glb)), exist_ok=True)
os.makedirs(os.path.dirname(os.path.abspath(out_preview)), exist_ok=True)

scene = bpy.context.scene
scene.frame_set(210)
depsgraph = bpy.context.evaluated_depsgraph_get()

TARGET_COLS = [
    "05  /  双龙承莲 · The bronze hu",
    "06  /  引吭 · Wing rig",
]

source_objs = []
for cname in TARGET_COLS:
    col = bpy.data.collections.get(cname)
    if not col:
        raise RuntimeError(f"Collection not found: {cname}")
    for o in col.all_objects:
        if o.type == "MESH" and not o.hide_render:
            source_objs.append(o)

work_col = bpy.data.collections.new("Lianhe_Work")
scene.collection.children.link(work_col)

for col in bpy.data.collections:
    if col != work_col:
        col.hide_render = True
        col.hide_viewport = True

high_parts = []
low_parts = []

for o in source_objs:
    ev = o.evaluated_get(depsgraph)
    mesh_hi = bpy.data.meshes.new_from_object(ev, preserve_all_data_layers=True, depsgraph=depsgraph)
    mesh_hi.transform(o.matrix_world)
    mesh_hi.validate(clean_customdata=False)

    hi_obj = bpy.data.objects.new(f"HI_{o.name}", mesh_hi)
    work_col.objects.link(hi_obj)
    high_parts.append(hi_obj)

    mesh_lo = mesh_hi.copy()
    mesh_lo.calc_loop_triangles()
    tris = len(mesh_lo.loop_triangles)

    lo_obj = bpy.data.objects.new(f"LO_{o.name}", mesh_lo)
    work_col.objects.link(lo_obj)

    # 目标总三角面 ~65,000 ~ 72,000，充分保留蟠螭浮雕、双龙耳、莲瓣与立鹤细节
    if tris > 40000:
        ratio = 0.062
    elif tris > 12000:
        ratio = 0.082
    elif tris > 4000:
        ratio = 0.095
    else:
        ratio = 0.18

    if "丹顶" in o.name or "点睛" in o.name or "引颈" in o.name:
        ratio = max(ratio, 0.20)

    mod = lo_obj.modifiers.new("Decimate", type='DECIMATE')
    mod.decimate_type = 'COLLAPSE'
    mod.ratio = min(1.0, ratio)
    mod.delimit = {'MATERIAL'}
    mod.use_collapse_triangulate = True

    bpy.context.view_layer.objects.active = lo_obj
    bpy.ops.object.select_all(action='DESELECT')
    lo_obj.select_set(True)
    bpy.ops.object.modifier_apply(modifier=mod.name)
    lo_obj.data.validate(clean_customdata=False)
    low_parts.append(lo_obj)

def join_objects(objs, name):
    bpy.ops.object.select_all(action='DESELECT')
    for ob in objs:
        ob.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    bpy.ops.object.join()
    res = bpy.context.view_layer.objects.active
    res.name = name
    res.data.validate(clean_customdata=False)
    return res

hi_merged = join_objects(high_parts, "LianheFanghu_High")
lo_merged = join_objects(low_parts, "LianheFanghu_Low")

# 统一外法线
bm = bmesh.new()
bm.from_mesh(lo_merged.data)
bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
bm.to_mesh(lo_merged.data)
bm.free()
lo_merged.data.validate(clean_customdata=False)

# 对低模做较高角度容差的 Smart UV（减少 UV 岛碎裂，降低导出顶点数与体积）
bpy.ops.object.select_all(action='DESELECT')
lo_merged.select_set(True)
bpy.context.view_layer.objects.active = lo_merged

while len(lo_merged.data.uv_layers) > 0:
    lo_merged.data.uv_layers.remove(lo_merged.data.uv_layers[0])
lo_merged.data.uv_layers.new(name="UVMap")

bpy.ops.object.mode_set(mode='EDIT')
bpy.ops.mesh.select_all(action='SELECT')
bpy.ops.uv.smart_project(angle_limit=math.radians(80), island_margin=0.002, area_weight=0.0, correct_aspect=True, scale_to_bounds=False)
bpy.ops.object.mode_set(mode='OBJECT')

# 1024px 自身烘焙 PBR 贴图
TEX_SIZE = 1024
img_base = bpy.data.images.new("Lianhe_BaseColor", width=TEX_SIZE, height=TEX_SIZE, alpha=False)
img_metal = bpy.data.images.new("Lianhe_Metallic", width=TEX_SIZE, height=TEX_SIZE, alpha=False)
img_metal.colorspace_settings.name = 'Non-Color'
img_rough = bpy.data.images.new("Lianhe_Roughness", width=TEX_SIZE, height=TEX_SIZE, alpha=False)
img_rough.colorspace_settings.name = 'Non-Color'

scene.render.engine = 'CYCLES'
scene.cycles.device = 'CPU'
scene.cycles.use_denoising = False
scene.render.bake.use_selected_to_active = False
scene.render.bake.margin = 4

unique_lo_mats = []
for idx, slot in enumerate(lo_merged.material_slots):
    if slot.material:
        m_copy = slot.material.copy()
        m_copy.name = f"LOBAKE_{idx}_{slot.material.name}"
        slot.material = m_copy
        unique_lo_mats.append(m_copy)

def prepare_self_bake_channel(channel_name, target_img):
    for m in unique_lo_mats:
        mnt = m.node_tree
        mo = next((n for n in mnt.nodes if n.type == 'OUTPUT_MATERIAL'), None)
        p = next((n for n in mnt.nodes if n.type == 'BSDF_PRINCIPLED'), None)
        if not mo or not p:
            continue
        for n in list(mnt.nodes):
            if n.name in ("__TMP_BAKE_EMIT__", "__TMP_BAKE_TEX__"):
                mnt.nodes.remove(n)

        em = mnt.nodes.new("ShaderNodeEmission")
        em.name = "__TMP_BAKE_EMIT__"
        inp = p.inputs.get(channel_name)
        if inp is not None:
            if inp.is_linked:
                mnt.links.new(inp.links[0].from_socket, em.inputs["Color"])
            else:
                val = inp.default_value
                if isinstance(val, (float, int)):
                    em.inputs["Color"].default_value = (float(val), float(val), float(val), 1.0)
                else:
                    em.inputs["Color"].default_value = tuple(val)
        mnt.links.new(em.outputs["Emission"], mo.inputs["Surface"])

        tx = mnt.nodes.new("ShaderNodeTexImage")
        tx.name = "__TMP_BAKE_TEX__"
        tx.image = target_img
        for n in mnt.nodes:
            n.select = False
        tx.select = True
        mnt.nodes.active = tx

bpy.ops.object.select_all(action='DESELECT')
lo_merged.select_set(True)
bpy.context.view_layer.objects.active = lo_merged
hi_merged.hide_render = True
lo_merged.hide_render = False

for ch, im in (("Base Color", img_base), ("Metallic", img_metal), ("Roughness", img_rough)):
    prepare_self_bake_channel(ch, im)
    scene.cycles.samples = 1
    bpy.ops.object.bake(type='EMIT')
    print(f"[Lianhe] Self-baked {im.name}")

# 合成单张 glTF 标准 ORM 贴图 + 温润青铜艺术校准（杜绝暗部死黑，凸显铜绿与鎏金层次）
arr_r = np.array(img_rough.pixels[:], dtype=np.float32).reshape(-1, 4)
arr_m = np.array(img_metal.pixels[:], dtype=np.float32).reshape(-1, 4)
rough_g = np.clip(arr_r[:, 0] * 0.72 + 0.24, 0.24, 0.85)
metal_b = np.clip(arr_m[:, 0] * 0.72, 0.08, 0.76)

arr_c = np.array(img_base.pixels[:], dtype=np.float32).reshape(-1, 4)
# 对极暗像素做柔和抬升（还原青铜压暗漆色但不变成纯黑空洞）
luma = arr_c[:, 0] * 0.299 + arr_c[:, 1] * 0.587 + arr_c[:, 2] * 0.114
dark_boost = np.clip((0.18 - luma) * 0.6, 0.0, 0.12)[:, None]
arr_c[:, :3] = np.clip(arr_c[:, :3] * 1.15 + dark_boost, 0.04, 1.0)
img_base.pixels.foreach_set(arr_c.ravel())
img_base.update()

img_orm = bpy.data.images.new("Lianhe_ORM", width=TEX_SIZE, height=TEX_SIZE, alpha=False)
img_orm.colorspace_settings.name = 'Non-Color'
arr_orm = np.ones((TEX_SIZE * TEX_SIZE, 4), dtype=np.float32)
arr_orm[:, 0] = 1.0
arr_orm[:, 1] = rough_g
arr_orm[:, 2] = metal_b
arr_orm[:, 3] = 1.0
img_orm.pixels.foreach_set(arr_orm.ravel())
img_orm.update()

final_mat = bpy.data.materials.new("LianheFanghu_Bronze_Metal_Master")
final_mat.use_nodes = True
fnt = final_mat.node_tree
fnt.nodes.clear()
f_out = fnt.nodes.new("ShaderNodeOutputMaterial")
f_bsdf = fnt.nodes.new("ShaderNodeBsdfPrincipled")
fnt.links.new(f_bsdf.outputs["BSDF"], f_out.inputs["Surface"])

t_base = fnt.nodes.new("ShaderNodeTexImage"); t_base.image = img_base
t_orm = fnt.nodes.new("ShaderNodeTexImage"); t_orm.image = img_orm
sep = fnt.nodes.new("ShaderNodeSeparateColor")

fnt.links.new(t_base.outputs["Color"], f_bsdf.inputs["Base Color"])
fnt.links.new(t_orm.outputs["Color"], sep.inputs["Color"])
fnt.links.new(sep.outputs["Green"], f_bsdf.inputs["Roughness"])
fnt.links.new(sep.outputs["Blue"], f_bsdf.inputs["Metallic"])

lo_merged.data.materials.clear()
lo_merged.data.materials.append(final_mat)

# 归一化尺寸（通高 0.25m，底足居中于 z=0）
bbox_pts = [lo_merged.matrix_world @ Vector(c) for c in lo_merged.bound_box]
min_v = Vector((min(p.x for p in bbox_pts), min(p.y for p in bbox_pts), min(p.z for p in bbox_pts)))
max_v = Vector((max(p.x for p in bbox_pts), max(p.y for p in bbox_pts), max(p.z for p in bbox_pts)))
height = max_v.z - min_v.z
center_xy = Vector(((min_v.x + max_v.x) * 0.5, (min_v.y + max_v.y) * 0.5, min_v.z))
norm_scale = 0.25 / max(height, 1e-6)
mat_norm = Matrix.Scale(norm_scale, 4) @ Matrix.Translation(-center_xy)

for obj in (lo_merged, hi_merged):
    obj.data.transform(mat_norm)
    obj.location = (0, 0, 0)
    obj.rotation_euler = (0, 0, 0)
    obj.scale = (1, 1, 1)

# 关键：平滑着色 + EdgeSplit (52°) 保护硬浮雕棱角，彻底消除跨直角平滑导致的黑斑！
for poly in lo_merged.data.polygons:
    poly.use_smooth = True

es = lo_merged.modifiers.new("EdgeSplit", type='EDGE_SPLIT')
es.split_angle = math.radians(68)
es.use_edge_angle = True
bpy.ops.object.select_all(action='DESELECT')
lo_merged.select_set(True)
bpy.context.view_layer.objects.active = lo_merged
bpy.ops.object.modifier_apply(modifier=es.name)

lo_merged.data.calc_loop_triangles()
print(f"[Lianhe] Final LowPoly verts={len(lo_merged.data.vertices)}, tris={len(lo_merged.data.loop_triangles)}")

img_base.pack()
img_orm.pack()

bpy.ops.export_scene.gltf(
    filepath=out_glb,
    export_format='GLB',
    use_selection=True,
    export_apply=True,
    export_texcoords=True,
    export_normals=True,
    export_materials='EXPORT',
    export_image_format='WEBP',
    export_image_quality=78,
    export_yup=True,
)
print(f"[Lianhe] Exported GLB: {out_glb} ({os.path.getsize(out_glb)/1024:.1f} KB)")

# 棚拍验证低模效果
world = bpy.data.worlds.new("PreviewStudioWorld")
scene.world = world
world.use_nodes = True
wnt = world.node_tree
wnt.nodes.clear()
wout = wnt.nodes.new("ShaderNodeOutputWorld")
wbg = wnt.nodes.new("ShaderNodeBackground")
wbg.inputs["Color"].default_value = (0.04, 0.068, 0.088, 1.0)
wbg.inputs["Strength"].default_value = 0.85
wnt.links.new(wbg.outputs["Background"], wout.inputs["Surface"])

def add_area_light(name, loc, target, energy, size, color):
    ld = bpy.data.lights.new(name, type='AREA')
    ld.energy = energy
    ld.size = size
    ld.color = color
    lo = bpy.data.objects.new(name, ld)
    work_col.objects.link(lo)
    lo.location = loc
    lo.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()

add_area_light("KeyLight", (0.35, -0.46, 0.34), (0, 0, 0.125), 16.0, 0.50, (1.0, 0.94, 0.84))
add_area_light("FillLight", (-0.42, -0.28, 0.20), (0, 0, 0.125), 9.0, 0.60, (0.74, 0.90, 1.0))
add_area_light("RimLight", (0.05, 0.48, 0.32), (0, 0, 0.14), 18.0, 0.45, (1.0, 0.86, 0.62))

scene.timeline_markers.clear()
cam_d = bpy.data.cameras.new("PreviewCam")
cam_d.lens = 65
cam_o = bpy.data.objects.new("PreviewCam", cam_d)
work_col.objects.link(cam_o)
cam_o.location = (0.0, -0.50, 0.132)
cam_o.rotation_euler = (Vector((0, 0, 0.126)) - cam_o.location).to_track_quat('-Z', 'Y').to_euler()
scene.camera = cam_o

scene.render.resolution_x = 640
scene.render.resolution_y = 640
scene.render.resolution_percentage = 100
scene.cycles.samples = 24
scene.cycles.use_denoising = True
scene.render.image_settings.file_format = 'PNG'

hi_merged.hide_render = True
lo_merged.hide_render = False
scene.render.filepath = out_verify
bpy.ops.render.render(write_still=True)
print(f"[Lianhe] Rendered low-poly verify: {out_verify}")
