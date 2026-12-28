"""Does the add-on read and write where a face's texture crop STARTS the way Panzer Elite does?

    blender -b --factory-startup --python-exit-code 1 --python tools/test_crop_origin.py -- ["L:/Panzer Elite"] [addon folder]

Works on copies in a temporary folder: it never writes to the Panzer Elite folder. The expected rectangles are
worked out here, straight from the file's bytes, not with the add-on's own functions.
"""
import os
import shutil
import struct
import sys
import tempfile

import bpy

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
PE = ARGS[0] if ARGS else "L:/Panzer Elite"
sys.path.insert(0, ARGS[1] if len(ARGS) > 1 else os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import io_import_rrf as rrf  # noqa: E402

passed, failed = 0, []


def check(name, ok, detail=""):
    global passed
    passed += bool(ok)
    if not ok:
        failed.append(name)
    print(("PASS  " if ok else "FAIL  ") + name + (f"   {detail}" if detail else ""))


def stored(data, part, face, parts):
    """(crop fields' rect, corner fields' rect or None, slot, id) as x, y, w, h in pixels, from the raw bytes."""
    v1, v2, v3, tex, half, mat = struct.unpack_from("<6I", data, rrf._face_record_offset(data, part, 0, face))
    slot, ident = (tex >> 12) & 15, tex & 0xFFF
    if ident not in parts and ident > 2047:
        ident -= 2048
    tiles = parts[ident][2] // 16
    start = (tex >> 16) & 0x7FFF
    size = (((mat >> 8) & 15) + 1) * 16, (((mat >> 12) & 15) + 1) * 16
    crop = (start % tiles * 16, start // tiles * 16) + size
    up = [(f >> 16) & 0xFFFF for f in (v1, v2, v3)]
    corners = None
    if any(up):
        n = lambda b: b + 1 if b else 0
        corners = n(up[1] & 255), n(up[1] >> 8), n(up[0] & 255), n(up[2] >> 8)
    return crop, corners, slot, ident


def load(model, library):
    """Import a copy of a stock model that uses one library. Returns (rrf path, library parts)."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    if hasattr(bpy.types, "IMPORT_SCENE_OT_pe_rrf"):
        rrf.unregister()
    rrf.register()
    d = tempfile.mkdtemp(prefix="pe_crop_")
    dirs.append(d)
    path = shutil.copyfile(f"{PE}/CustomC/{model}.RRF", f"{d}/{model}.RRF")
    for name in os.listdir(f"{PE}/Texture"):
        if os.path.splitext(name)[0].lower().split("_")[0] == library.lower():
            shutil.copyfile(f"{PE}/Texture/{name}", f"{d}/{name}")
    bpy.ops.import_scene.pe_rrf(filepath=path, tlb_search_folder=d, use_rri=False)
    tlb = next(f"{d}/{n}" for n in os.listdir(d) if n.lower() == library.lower() + ".tlb")
    return path, rrf.read_tlb(tlb)


def uv_rect(mesh, poly, entry):
    """The face's rectangle in Blender, in pixels inside its library entry: x0, y0, x1, y1."""
    uv = [mesh.uv_layers.active.data[i].uv for i in poly.loop_indices]
    xs = [u[0] * 256 - entry[0] * 16 for u in uv]
    ys = [(1 - u[1]) * 4096 - entry[1] * 16 for u in uv]
    return min(xs), min(ys), max(xs), max(ys)


def objects():
    return [o for o in bpy.data.objects if o.type == "MESH" and "pe_part_index" in o]


def resolved(data, obj, parts):
    for poly in obj.data.polygons:
        tex = struct.unpack_from("<I", data, rrf._face_record_offset(data, obj["pe_part_index"], 0, poly.index) + 12)[0]
        ident = tex & 0xFFF
        if tex >> 31 and (ident in parts or (ident > 2047 and ident - 2048 in parts)):
            yield poly


def run_on(obj, faces, operator):
    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    for p in obj.data.polygons:
        p.select = p.index in faces
    for v in obj.data.vertices:
        v.select = False
    bpy.context.tool_settings.mesh_select_mode = (False, False, True)
    bpy.ops.object.mode_set(mode="EDIT")
    result = operator()
    bpy.ops.object.mode_set(mode="OBJECT")
    return result


dirs = []
try:
    # 1. Reading: every face of a stock Panther must land on the rectangle its own bytes name.
    path, parts = load("PantherD", "CustomC1")
    data = open(path, "rb").read()
    total = moved = wrong = 0
    for obj in objects():
        for poly in resolved(data, obj, parts):
            crop, corners, _, ident = stored(data, obj["pe_part_index"], poly.index, parts)
            if corners:
                continue
            total += 1
            moved += crop[:2] != (0, 0)
            e = parts[ident]
            want = crop[0], crop[1], min(crop[0] + crop[2], e[2]), min(crop[1] + crop[3], e[3])
            wrong += max(abs(a - b) for a, b in zip(uv_rect(obj.data, poly, e), want)) > 0.51
    check("the Panther has faces that start away from the corner", moved > 100, f"{moved} of {total}")
    check("every face shows the part of the texture its file names", not wrong, f"{wrong} wrong of {total}")

    # 2. The crop button, with nothing moved, must leave every face looking at the same rectangle.
    obj = max(objects(), key=lambda o: len(o.data.polygons))
    part = obj["pe_part_index"]
    faces = [p.index for p in resolved(data, obj, parts)]
    before = {f: stored(data, part, f, parts) for f in faces}
    run_on(obj, set(faces), bpy.ops.mesh.pe_set_face_crop)
    data = open(path, "rb").read()
    after = {f: stored(data, part, f, parts) for f in faces}
    fits = [f for f in faces if before[f][0][0] + before[f][0][2] <= parts[before[f][3]][2]
            and before[f][0][1] + before[f][0][3] <= parts[before[f][3]][3]]
    bad = [f for f in fits if after[f][0] != (before[f][1] or before[f][0])]
    check("the crop button, nothing moved: the crop fields stay the same", fits and not bad, f"{len(bad)} changed of {len(fits)}")
    bad = [f for f in fits if after[f][1] is None or after[f][1] != after[f][0]]
    check("the crop button: both places in the file agree", not bad, f"{len(bad)} disagree of {len(fits)}")
    check("the crop button: every face keeps its texture", all(after[f][2:] == before[f][2:] for f in faces))

    # 3. Move one face's crop by 16 pixels in the UV editor, write it, and read it back.
    pick = next(f for f in fits if (lambda c, e: c[0] and c[1] and c[0] + c[2] + 16 <= e[2])(after[f][0], parts[after[f][3]]))
    for i in obj.data.polygons[pick].loop_indices:
        obj.data.uv_layers.active.data[i].uv[0] += 16 / 256
    run_on(obj, {pick}, bpy.ops.mesh.pe_set_face_crop)
    data = open(path, "rb").read()
    x, y, w, h = after[pick][0]
    got = stored(data, part, pick, parts)
    check("a crop moved 16 pixels right is written 16 pixels right", got[0] == got[1] == (x + 16, y, w, h), f"{after[pick][0]} -> {got[0]}, {got[1]}")

    # 4. "Detach" copies the whole cell, so the crop inside it must not move.
    old = stored(data, part, pick, parts)
    result = run_on(obj, {pick}, bpy.ops.mesh.pe_detach_face_texture)
    data = open(path, "rb").read()
    parts2 = rrf.read_tlb(next(os.path.join(dirs[-1], n) for n in os.listdir(dirs[-1]) if n.lower() == "customc1.tlb"))
    new = stored(data, part, pick, parts2) if result == {"FINISHED"} else None
    check("a detached face keeps its crop and its library", new and new[3] != old[3] and new[0] == old[0] and new[2] == old[2], f"{result} {old} -> {new}")

    # 5. The Tiger's libraries sit above slot 16, where 2048 is added to the texture number.
    path, parts = load("TigerE", "CustomC17")
    data = open(path, "rb").read()
    obj, face = next((o, p.index) for o in objects() for p in resolved(data, o, parts)
                     if stored(data, o["pe_part_index"], p.index, parts)[0][2] <= 128
                     and struct.unpack_from("<I", data, rrf._face_record_offset(data, o["pe_part_index"], 0, p.index) + 12)[0] & 0xF800 == 0x0800)
    result = run_on(obj, {face}, bpy.ops.mesh.pe_set_face_crop)
    check("the crop button works on the high libraries too", result == {"FINISHED"}, str(result))
finally:
    for d in dirs:
        shutil.rmtree(d, ignore_errors=True)
print(f"\n{passed} passed, {len(failed)} failed")
if failed:
    raise SystemExit(1)
