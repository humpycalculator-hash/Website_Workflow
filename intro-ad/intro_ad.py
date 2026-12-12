"""
Humpy Calculator - 3D cartoon intro ad (Blender 5.0.1, runs headless on CPU).
Slapstick-cartoon motion: squash and stretch, anticipation, overshoot, double-take, swipe transition.

Usage (from the repository root):
    python intro-ad/intro_ad.py                      # all 1375 frames
    python intro-ad/intro_ad.py --start 1 --end 344  # a range of frames
    python intro-ad/intro_ad.py --stills 100,600 --scale 30   # quick previews

It needs the 'bpy' Python package (pip install bpy==5.0.1, Python 3.11).
Frames are written to output/frames/frame_0001.png ... frame_1375.png
If output/dialogue.json exists (made by generate_voice.py) the mouths and
speech bubbles follow the real voice timing.
"""
import argparse
import json
import math
import os
import random
import sys
from pathlib import Path

import bpy
from mathutils import Vector

# ----------------------------------------------------------------- settings
FPS = 25
TOTAL_FRAMES = 1375            # 55 seconds
WIDTH, HEIGHT = 1080, 1920
SITE = "humpycalculator.com"

ap = argparse.ArgumentParser()
ap.add_argument("--start", type=int, default=1)
ap.add_argument("--end", type=int, default=TOTAL_FRAMES)
ap.add_argument("--scale", type=int, default=int(os.environ.get("HC_SCALE", "100")),
                help="render size in percent (use 25-30 for quick tests)")
ap.add_argument("--samples", type=int, default=int(os.environ.get("HC_SAMPLES", "6")))
ap.add_argument("--stills", type=str, default="",
                help="comma separated frame numbers to render as single preview images")
ap.add_argument("--out", type=str, default=os.environ.get("HC_OUT", "output"))
_argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
ARGS, _ = ap.parse_known_args(_argv)

OUT = Path(ARGS.out).resolve()
FRAMES_DIR = OUT / "frames"


def sec(t):
    """seconds -> frame number (frame 1 is time 0)"""
    return int(round(t * FPS)) + 1


# ------------------------------------------------------------------ dialogue
DEFAULT_DIALOGUE = [
    {"id": "b1", "speaker": "boy", "text": "x + 18 = 42?\nI can't solve it!", "start": 1.2, "end": 5.5},
    {"id": "b2", "speaker": "boy", "text": "Why is this\nso hard?!", "start": 8.2, "end": 11.0},
    {"id": "b3", "speaker": "boy", "text": "Ugh... I give up.", "start": 14.0, "end": 16.0},
    {"id": "r1", "speaker": "robot", "text": "Don't worry!\nHumpy Calculator\ncan help!", "start": 21.2, "end": 25.0},
    {"id": "b4", "speaker": "boy", "text": "Really? Show me!", "start": 25.9, "end": 27.6},
    {"id": "r2", "speaker": "robot", "text": "Let me show you!", "start": 28.3, "end": 30.5},
    {"id": "r3", "speaker": "robot", "text": None, "start": 31.5, "end": 35.0},
    {"id": "r4", "speaker": "robot", "text": None, "start": 36.0, "end": 39.5},
    {"id": "r5", "speaker": "robot", "text": None, "start": 40.6, "end": 43.5},
    {"id": "b5", "speaker": "boy", "text": "x = 24!  Wow!", "start": 44.3, "end": 46.0},
    {"id": "r6", "speaker": "robot", "text": None, "start": 46.9, "end": 54.0},
]
dj = OUT / "dialogue.json"
if dj.exists():
    DIALOGUE = json.loads(dj.read_text(encoding="utf-8"))
    print("Using voice timing from", dj)
else:
    DIALOGUE = DEFAULT_DIALOGUE
    print("dialogue.json not found - using built-in timing")

# ------------------------------------------------------------------ scene
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.fps = FPS
scene.frame_start = 1
scene.frame_end = TOTAL_FRAMES
random.seed(7)


def safe_set(obj, name, value):
    try:
        setattr(obj, name, value)
    except Exception as exc:  # setting names differ a little between versions
        print("note: could not set %s (%s)" % (name, str(exc)[:60]))


# ---- materials
def mat(name, color, rough=0.5, metal=0.0, emit=0.0, emit_color=None):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bsdf = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = (color[0], color[1], color[2], 1.0)
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metal
    safe_set(m.cycles, "emission_sampling", "NONE")   # glow looks the same, renders faster
    if emit > 0:
        ec = emit_color or color
        bsdf.inputs["Emission Color"].default_value = (ec[0], ec[1], ec[2], 1.0)
        bsdf.inputs["Emission Strength"].default_value = emit
    return m


M = {
    "skin": mat("skin", (0.95, 0.68, 0.50), 0.55),
    "hair": mat("hair", (0.10, 0.06, 0.04), 0.6),
    "hoodie": mat("hoodie", (0.10, 0.28, 0.85), 0.7),
    "hoodie2": mat("hoodie2", (0.07, 0.20, 0.62), 0.7),
    "white": mat("white", (0.95, 0.95, 0.95), 0.35),
    "black": mat("black", (0.02, 0.02, 0.03), 0.3),
    "brow": mat("brow", (0.08, 0.05, 0.03), 0.6),
    "mouth": mat("mouth", (0.25, 0.04, 0.05), 0.5),
    "wood": mat("wood", (0.42, 0.25, 0.11), 0.55),
    "wood2": mat("wood2", (0.30, 0.17, 0.07), 0.6),
    "floor": mat("floor", (0.07, 0.16, 0.40), 0.25),
    "wall": mat("wall", (0.06, 0.09, 0.26), 0.9),
    "silver": mat("silver", (0.78, 0.82, 0.88), 0.28, 0.9),
    "dark": mat("dark", (0.04, 0.05, 0.09), 0.25, 0.4),
    "cyan": mat("cyan", (0.1, 0.9, 1.0), 0.3, 0.0, 6.0, (0.1, 0.9, 1.0)),
    "cyan_soft": mat("cyan_soft", (0.1, 0.8, 1.0), 0.3, 0.0, 2.0, (0.1, 0.8, 1.0)),
    "screen": mat("screen", (0.03, 0.08, 0.18), 0.2, 0.0, 1.2, (0.05, 0.25, 0.6)),
    "screen_text": mat("screen_text", (0.9, 1.0, 1.0), 0.3, 0.0, 4.0, (0.8, 1.0, 1.0)),
    "green": mat("green", (0.2, 1.0, 0.5), 0.3, 0.0, 5.0, (0.2, 1.0, 0.5)),
    "paper": mat("paper", (0.97, 0.95, 0.88), 0.8),
    "red_ink": mat("red_ink", (0.85, 0.08, 0.08), 0.5, 0.0, 0.4, (0.9, 0.1, 0.1)),
    "yellow": mat("yellow", (1.0, 0.8, 0.1), 0.45),
    "pink": mat("pink", (0.95, 0.45, 0.5), 0.6),
    "bubble": mat("bubble", (0.98, 0.98, 1.0), 0.6, 0.0, 0.5, (1, 1, 1)),
    "ink": mat("ink", (0.06, 0.08, 0.2), 0.5),
    "card": mat("card", (0.08, 0.18, 0.5), 0.4, 0.0, 0.4, (0.1, 0.25, 0.7)),
    "violet": mat("violet", (0.62, 0.45, 1.0), 0.3, 0.0, 4.0, (0.62, 0.45, 1.0)),
    "gold": mat("gold", (1.0, 0.78, 0.2), 0.3, 0.0, 3.0, (1.0, 0.78, 0.2)),
    "glow_w": mat("glow_w", (1, 1, 1), 0.3, 0.0, 5.0, (1, 1, 1)),
    "bokeh_a": mat("bokeh_a", (0.1, 0.5, 0.8), 0.5, 0.0, 0.35, (0.1, 0.5, 0.8)),
    "bokeh_b": mat("bokeh_b", (0.4, 0.25, 0.8), 0.5, 0.0, 0.35, (0.4, 0.25, 0.8)),
    "steam": mat("steam", (0.9, 0.9, 0.95), 0.9, 0.0, 0.3, (0.9, 0.9, 1.0)),
    "dust": mat("dust", (0.85, 0.85, 0.9), 0.9, 0.0, 0.25, (0.85, 0.85, 0.9)),
    "pink_e": mat("pink_e", (1.0, 0.4, 0.55), 0.4, 0.0, 3.0, (1.0, 0.4, 0.55)),
    "b_cyan": mat("b_cyan", (0.1, 0.8, 1.0), 0.4, 0.0, 1.0, (0.1, 0.8, 1.0)),
    "b_violet": mat("b_violet", (0.62, 0.45, 1.0), 0.4, 0.0, 1.0, (0.62, 0.45, 1.0)),
    "b_green": mat("b_green", (0.2, 1.0, 0.5), 0.4, 0.0, 1.0, (0.2, 1.0, 0.5)),
    "b_gold": mat("b_gold", (1.0, 0.78, 0.2), 0.4, 0.0, 1.0, (1.0, 0.78, 0.2)),
    "b_pink": mat("b_pink", (1.0, 0.4, 0.55), 0.4, 0.0, 1.0, (1.0, 0.4, 0.55)),
    "sw_violet": mat("sw_violet", (0.0, 0.0, 0.0), 1.0, 0.0, 1.0, (0.45, 0.25, 0.95)),
    "sw_cyan": mat("sw_cyan", (0.0, 0.0, 0.0), 1.0, 0.0, 1.0, (0.0, 0.7, 0.95)),
    "sw_gold": mat("sw_gold", (0.0, 0.0, 0.0), 1.0, 0.0, 1.0, (1.0, 0.7, 0.15)),
    "sym": mat("sym", (0.2, 0.5, 1.0), 0.5, 0.0, 1.2, (0.2, 0.5, 1.0)),
}


# ---- object helpers (everything is positioned relative to its parent)
def link(o):
    scene.collection.objects.link(o)
    return o


def empty(name, loc=(0, 0, 0), rot=(0, 0, 0), parent=None):
    o = link(bpy.data.objects.new(name, None))
    o.location = loc
    o.rotation_euler = rot
    if parent:
        o.parent = parent
    return o


def prim(kind, loc, scale, m, parent=None, rot=(0, 0, 0), smooth=True, bevel=0.0, name=None):
    if kind == "cube":
        bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    elif kind == "sphere":
        bpy.ops.mesh.primitive_uv_sphere_add(radius=0.5, segments=32, ring_count=16, location=loc)
    elif kind == "cyl":
        bpy.ops.mesh.primitive_cylinder_add(radius=0.5, depth=1, vertices=32, location=loc)
    elif kind == "cone":
        bpy.ops.mesh.primitive_cone_add(radius1=0.5, radius2=0.0, depth=1, vertices=32, location=loc)
    elif kind == "torus":
        bpy.ops.mesh.primitive_torus_add(major_radius=0.5, minor_radius=0.06, location=loc)
    else:
        raise ValueError(kind)
    o = bpy.context.active_object
    if name:
        o.name = name
    o.scale = scale
    o.rotation_euler = rot
    o.data.materials.append(m)
    if smooth and kind != "cube":
        for p in o.data.polygons:
            p.use_smooth = True
    if bevel > 0:
        b = o.modifiers.new("bevel", "BEVEL")
        b.width = bevel
        b.segments = 4
        for p in o.data.polygons:
            p.use_smooth = True
    if parent:
        o.parent = parent
    return o


SYM_FONT = None   # bundled font that has pi, sigma, root, divide, infinity ...
try:
    _fp = os.path.join(bpy.utils.resource_path("LOCAL"), "datafiles", "fonts", "DejaVuSansMono.woff2")
    if os.path.exists(_fp):
        SYM_FONT = bpy.data.fonts.load(_fp)
except Exception as _e:
    print("note: symbol font not loaded:", str(_e)[:60])


def text(body, size, loc, m, parent=None, align="CENTER", extrude=0.02, rot=(math.pi / 2, 0, 0), name="txt", font=None):
    c = bpy.data.curves.new(name, "FONT")
    if font is not None:
        c.font = font
    c.body = body
    c.size = size
    c.align_x = align
    c.align_y = "CENTER"
    c.extrude = extrude
    c.space_line = 1.05
    o = link(bpy.data.objects.new(name, c))
    o.location = loc
    o.rotation_euler = rot
    o.data.materials.append(m)
    if parent:
        o.parent = parent
    return o


def key(o, frame, **kw):
    """keyframe location / rotation_euler / scale at a frame"""
    if "loc" in kw:
        o.location = kw["loc"]
        o.keyframe_insert("location", frame=frame)
    if "rot" in kw:
        o.rotation_euler = kw["rot"]
        o.keyframe_insert("rotation_euler", frame=frame)
    if "scl" in kw:
        o.scale = kw["scl"]
        o.keyframe_insert("scale", frame=frame)


TINY = (0.001, 0.001, 0.001)


def pop(o, t_in, t_out=None, big=None):
    """Cartoon pop-in: invisible until t_in, then stretch tall, squash wide,
    settle. Optionally squashes and shrinks away at t_out."""
    base = tuple(big) if big else tuple(o.scale)
    bx, by, bz = base
    f_in = sec(t_in)
    key(o, 1, scl=TINY)
    if f_in > 2:
        key(o, f_in - 1, scl=TINY)
    key(o, f_in + 3, scl=(bx * 0.72, by, bz * 1.4))
    key(o, f_in + 6, scl=(bx * 1.22, by, bz * 0.8))
    key(o, f_in + 9, scl=(bx * 0.95, by, bz * 1.06))
    key(o, f_in + 12, scl=base)
    if t_out is not None:
        f_out = sec(t_out)
        key(o, f_out, scl=base)
        key(o, f_out + 3, scl=(bx * 1.15, by, bz * 0.85))
        key(o, f_out + 8, scl=TINY)


def hop(o, t, h, base_loc, base_scl=(1, 1, 1)):
    """Jump with a crouch before, stretch in the air, squash on landing."""
    bx, by, bz = base_scl
    x, y, z = base_loc
    key(o, sec(t - 0.12), loc=base_loc, scl=(bx * 1.12, by * 1.12, bz * 0.85))
    key(o, sec(t + 0.08), loc=(x, y, z + h), scl=(bx * 0.92, by * 0.92, bz * 1.15))
    key(o, sec(t + 0.30), loc=base_loc, scl=(bx * 1.14, by * 1.14, bz * 0.82))
    key(o, sec(t + 0.45), loc=base_loc, scl=(bx * 0.97, by * 0.97, bz * 1.04))
    key(o, sec(t + 0.60), loc=base_loc, scl=base_scl)


def slide(o, t_in, t_out, from_dir):
    """Card slides in from the side with overshoot and leaves the other way.
    from_dir = -1 (comes from the left) or +1 (comes from the right)."""
    x0, y0, z0 = tuple(o.location)
    far = 8.5 * from_dir
    f = sec(t_in)
    key(o, 1, loc=(x0 + far, y0, z0), rot=(0, 0.25 * from_dir, 0), scl=(1, 1, 1))
    key(o, f - 1, loc=(x0 + far, y0, z0), rot=(0, 0.25 * from_dir, 0), scl=(1, 1, 1))
    key(o, f + 4, loc=(x0 + far * 0.3, y0, z0), rot=(0, 0.12 * from_dir, 0), scl=(1.1, 1, 0.92))
    key(o, f + 9, loc=(x0 - 0.35 * from_dir, y0, z0), rot=(0, -0.05 * from_dir, 0), scl=(0.96, 1, 1.04))
    key(o, f + 14, loc=(x0, y0, z0), rot=(0, 0, 0), scl=(1, 1, 1))
    fo = sec(t_out)
    key(o, fo, loc=(x0, y0, z0), rot=(0, 0, 0), scl=(1, 1, 1))
    key(o, fo + 4, loc=(x0 + 0.3 * from_dir, y0, z0), rot=(0, -0.08 * from_dir, 0), scl=(1.05, 1, 0.95))
    key(o, fo + 12, loc=(x0 - far, y0, z0), rot=(0, 0.25 * from_dir, 0), scl=(1.15, 1, 0.9))


def wiggle(o, axis, amp, period_s, t0, t1, base_rot):
    """oscillate one rotation axis between t0 and t1 (seconds)"""
    n = int((t1 - t0) / (period_s / 2.0))
    for i in range(n + 1):
        t = t0 + i * period_s / 2.0
        r = list(base_rot)
        r[axis] = base_rot[axis] + amp * (1 if i % 2 == 0 else -1)
        key(o, sec(t), rot=tuple(r))


# ---- world, floor, walls
world = bpy.data.worlds.new("world")
scene.world = world
world.use_nodes = True
bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
bg.inputs["Color"].default_value = (0.05, 0.08, 0.22, 1)
bg.inputs["Strength"].default_value = 0.9

prim("cube", (0, 2.0, -0.1), (40, 40, 0.2), M["floor"], smooth=False, name="floor")
prim("cube", (0, 7.0, 10), (40, 0.3, 40), M["wall"], smooth=False, name="wall")

# soft glowing discs on the wall (bokeh) and floating math symbols
for i in range(14):
    x = random.uniform(-6, 6)
    z = random.uniform(1.0, 11.0)
    s = random.uniform(0.4, 1.2)
    glow = prim("cyl", (x, 6.7, z), (s, s, 0.05), M["bokeh_a"] if i % 2 else M["bokeh_b"],
                rot=(math.pi / 2, 0, 0), name="bokeh")
    key(glow, 1, loc=(x, 6.7, z))
    key(glow, TOTAL_FRAMES, loc=(x, 6.7, z + random.uniform(-1.5, 1.5)))
SYMS = ["π", "Σ", "√", "÷", "×", "∞", "=", "%", "x", "18", "42"]
for i, s in enumerate(SYMS + SYMS[:7]):
    x = random.uniform(-5.5, 5.5)
    z = random.uniform(5.2, 11.0)
    t = text(s, random.uniform(0.7, 1.3), (x, 6.5, z), M["sym"], extrude=0.05, name="sym", font=SYM_FONT)
    r0 = (math.pi / 2, 0, random.uniform(-0.4, 0.4))
    t.rotation_euler = r0
    key(t, 1, loc=(x, 6.5, z), rot=r0)
    key(t, TOTAL_FRAMES, loc=(x + random.uniform(-0.8, 0.8), 6.5, z + random.uniform(-1.2, 1.2)),
        rot=(math.pi / 2, 0, r0[2] + random.uniform(-0.8, 0.8)))

# ---- desk, laptop, notebook, pencil
desk = empty("desk", (-1.15, -0.25, 0))
prim("cube", (0, 0, 1.5), (3.8, 1.7, 0.16), M["wood"], parent=desk, bevel=0.04, name="desk_top")
for dx in (-1.75, 1.75):
    for dy in (-0.7, 0.7):
        prim("cube", (dx, dy, 0.72), (0.14, 0.14, 1.44), M["wood2"], parent=desk, name="desk_leg")

laptop = empty("laptop", (-2.15, -0.35, 1.58), parent=None)
prim("cube", (0, 0, 0.03), (1.9, 1.2, 0.07), M["silver"], parent=laptop, bevel=0.02, name="laptop_base")
hinge = empty("laptop_hinge", (0, 0.5, 0.06), (-0.24, 0, 0), parent=laptop)
prim("cube", (0, 0, 0.58), (1.9, 0.07, 1.16), M["silver"], parent=hinge, bevel=0.02, name="laptop_back")
prim("cube", (0, -0.045, 0.58), (1.74, 0.02, 1.0), M["screen"], parent=hinge, name="laptop_screen")
eq = text("x + 18 = 42", 0.2, (0, -0.07, 0.68), M["screen_text"], parent=hinge, extrude=0.01, name="equation")
qm = text("?", 0.34, (0.0, -0.07, 0.30), M["gold"], parent=hinge, extrude=0.01, name="qmark")
# answer shown on the screen later
ans = text("x = 24", 0.34, (0, -0.07, 0.62), M["green"], parent=hinge, extrude=0.01, name="answer")
tick = text("OK", 0.30, (0, -0.07, 0.25), M["green"], parent=hinge, extrude=0.01, name="answer_ok")

# the equation + question mark disappear when the answer appears
T_ANS_IN, T_ANS_OUT = 36.0, 44.8
for o in (eq, qm):
    b = tuple(o.scale)
    key(o, 1, scl=b)
    key(o, sec(T_ANS_IN) - 1, scl=b)
    key(o, sec(T_ANS_IN) + 6, scl=TINY)
    key(o, sec(T_ANS_OUT) + 12, scl=TINY)
    key(o, sec(T_ANS_OUT) + 20, scl=b)
pop(ans, T_ANS_IN, T_ANS_OUT + 0.4)
pop(tick, T_ANS_IN + 0.5, T_ANS_OUT + 0.4)

nb = empty("notebook", (0.5, -0.72, 1.62), (-0.55, 0, 0.12))
prim("cube", (0, 0, 0.5), (1.45, 0.06, 1.0), M["paper"], parent=nb, bevel=0.015, name="nb_page")
prim("cube", (0, 0.05, 0.5), (1.5, 0.05, 1.05), M["hoodie2"], parent=nb, bevel=0.015, name="nb_cover")
text("TRY\nAGAIN!", 0.19, (0, -0.045, 0.52), M["red_ink"], parent=nb, extrude=0.005, name="nb_text")

pencil = prim("cyl", (0.85, -0.95, 1.6), (0.07, 0.07, 0.9), M["yellow"], rot=(0, math.pi / 2, 0.35), name="pencil")

# ---- the boy
boy = empty("boy", (-0.5, 0.95, 0))
BODY_Z = 2.35
prim("sphere", (0, 0, BODY_Z), (1.75, 1.15, 2.05), M["hoodie"], parent=boy, name="boy_torso")
prim("sphere", (0, -0.42, 1.95), (1.0, 0.45, 0.6), M["hoodie2"], parent=boy, name="boy_pocket")
prim("sphere", (0, 0.5, 3.55), (1.3, 0.75, 0.55), M["hoodie2"], parent=boy, name="boy_hood")

head = empty("boy_head", (0, 0, 3.65), parent=boy)
HZ = 0.65  # head centre height above the pivot
prim("sphere", (0, 0, HZ), (1.75, 1.6, 1.65), M["skin"], parent=head, name="boy_skull")
prim("sphere", (0, 0.16, HZ + 0.3), (1.84, 1.62, 1.35), M["hair"], parent=head, name="boy_hair")
prim("sphere", (0, -0.12, HZ + 0.72), (0.9, 0.7, 0.55), M["hair"], parent=head, name="boy_fringe")
prim("sphere", (-0.9, 0.02, HZ - 0.05), (0.34, 0.26, 0.42), M["skin"], parent=head, name="boy_ear")
prim("sphere", (0.9, 0.02, HZ - 0.05), (0.34, 0.26, 0.42), M["skin"], parent=head, name="boy_ear")
prim("sphere", (0, -0.78, HZ - 0.12), (0.2, 0.22, 0.2), M["skin"], parent=head, name="boy_nose")
eyes = []
pupils = []
for sx in (-1, 1):
    ew = prim("sphere", (sx * 0.3, -0.7, HZ + 0.1), (0.42, 0.26, 0.5), M["white"], parent=head, name="boy_eye")
    pupils.append(prim("sphere", (sx * 0.3, -0.83, HZ + 0.08), (0.21, 0.12, 0.25), M["black"], parent=head, name="boy_pupil"))
    prim("sphere", (sx * 0.34, -0.88, HZ + 0.15), (0.07, 0.04, 0.08), M["glow_w"], parent=head, name="boy_shine")
    eyes.append(ew)
brows = []
for sx in (-1, 1):
    b = prim("cube", (sx * 0.32, -0.76, HZ + 0.46), (0.4, 0.06, 0.09), M["brow"], parent=head, bevel=0.02, name="boy_brow")
    b.rotation_euler = (0, sx * 0.0, sx * 0.4)           # worried: inner ends up
    brows.append((b, sx))
EYE_BASE = [tuple(e.scale) for e in eyes]
PUPIL_BASE = [tuple(q.scale) for q in pupils]
mouth = prim("sphere", (0, -0.78, HZ - 0.48), (0.3, 0.1, 0.1), M["mouth"], parent=head, name="boy_mouth")
sweat = prim("sphere", (0.72, -0.5, HZ + 0.55), (0.14, 0.12, 0.22), M["cyan"], parent=head, name="sweat")

# arms: pivot at the shoulder, hanging along -Z (rotating about X swings it toward the camera)
def make_arm(parent, side, z, mat_arm, mat_hand, length=1.5, radius=0.2, prefix="arm"):
    piv = empty(prefix + "_pivot", (side * 0.98, 0, z), (-1.0, 0, 0), parent=parent)
    prim("cyl", (0, 0, -length / 2), (radius * 2, radius * 2, length), mat_arm, parent=piv, name=prefix)
    prim("sphere", (0, 0, -length - 0.02), (radius * 2.3, radius * 2.3, radius * 2.3), mat_hand, parent=piv, name=prefix + "_hand")
    return piv


boy_arm_l = make_arm(boy, -1, 3.1, M["hoodie"], M["skin"], prefix="boy_arm")
boy_arm_r = make_arm(boy, 1, 3.1, M["hoodie"], M["skin"], prefix="boy_arm")

# ---- the robot
robot = empty("robot", (1.85, 0.15, 0))
prim("cyl", (-0.4, 0, 0.5), (0.42, 0.42, 1.0), M["dark"], parent=robot, name="rob_leg")
prim("cyl", (0.4, 0, 0.5), (0.42, 0.42, 1.0), M["dark"], parent=robot, name="rob_leg")
prim("cube", (-0.4, -0.18, 0.14), (0.62, 0.95, 0.28), M["silver"], parent=robot, bevel=0.08, name="rob_foot")
prim("cube", (0.4, -0.18, 0.14), (0.62, 0.95, 0.28), M["silver"], parent=robot, bevel=0.08, name="rob_foot")
prim("cube", (0, 0, 1.95), (1.45, 1.05, 1.6), M["silver"], parent=robot, bevel=0.22, name="rob_torso")
prim("cube", (0, -0.55, 1.95), (0.85, 0.06, 0.85), M["dark"], parent=robot, bevel=0.1, name="rob_chest_plate")
logo = text("HC", 0.46, (0, -0.6, 1.95), M["cyan"], parent=robot, extrude=0.03, name="rob_logo")
prim("cyl", (0, 0, 2.85), (0.4, 0.4, 0.22), M["dark"], parent=robot, name="rob_neck")

rhead = empty("rob_head", (0, 0, 3.0), parent=robot)
prim("cube", (0, 0, 0.55), (1.75, 1.35, 1.25), M["silver"], parent=rhead, bevel=0.3, name="rob_skull")
prim("cube", (0, -0.62, 0.58), (1.4, 0.12, 0.85), M["dark"], parent=rhead, bevel=0.14, name="rob_face")
reyes = []
for sx in (-1, 1):
    e = prim("sphere", (sx * 0.37, -0.72, 0.68), (0.3, 0.08, 0.3), M["cyan"], parent=rhead, name="rob_eye")
    reyes.append(e)
rmouth = prim("cube", (0, -0.72, 0.30), (0.55, 0.05, 0.07), M["cyan"], parent=rhead, bevel=0.02, name="rob_mouth")
prim("cyl", (0, 0, 1.3), (0.07, 0.07, 0.38), M["silver"], parent=rhead, name="rob_antenna")
ant = prim("sphere", (0, 0, 1.56), (0.22, 0.22, 0.22), M["gold"], parent=rhead, name="rob_bulb")
for sx in (-1, 1):
    prim("cyl", (sx * 0.92, 0, 0.55), (0.26, 0.26, 0.3), M["dark"], parent=rhead,
         rot=(0, math.pi / 2, 0), name="rob_ear")

rob_arm_l = make_arm(robot, -1, 2.55, M["silver"], M["dark"], length=1.35, radius=0.16, prefix="rob_arm")
rob_arm_r = make_arm(robot, 1, 2.55, M["silver"], M["dark"], length=1.35, radius=0.16, prefix="rob_arm")
rob_arm_l.location = (-0.98, 0, 2.55)
rob_arm_r.location = (0.98, 0, 2.55)

# ================================================================ animation
# --- boy struggles (0 - 20 s)
ARMS_DOWN = (-1.0, 0, 0)
key(boy_arm_l, 1, rot=ARMS_DOWN)
key(boy_arm_r, 1, rot=ARMS_DOWN)
key(head, 1, rot=(0.12, 0, 0))
# head shakes and tilts: "I can't do this"
wiggle(head, 2, 0.16, 1.5, 0.5, 18.5, (0.12, 0, 0))
# right hand taps the desk
wiggle(boy_arm_r, 0, 0.14, 0.7, 0.5, 8.0, (-1.0, 0, 0))
wiggle(boy_arm_r, 0, 0.14, 0.7, 10.0, 11.8, (-1.0, 0, 0))
wiggle(boy_arm_r, 0, 0.14, 0.7, 13.6, 18.5, (-1.0, 0, 0))
# left hand scratches the head (8 - 13 s)
key(boy_arm_l, sec(7.6), rot=ARMS_DOWN)
key(boy_arm_l, sec(8.6), rot=(-2.55, 0, -0.45))
wiggle(boy_arm_l, 2, 0.16, 0.5, 8.6, 12.4, (-2.55, 0, -0.45))
key(boy_arm_l, sec(13.2), rot=(-2.55, 0, -0.45))
key(boy_arm_l, sec(14.2), rot=ARMS_DOWN)
# head drops in defeat at "I give up"
key(head, sec(14.0), rot=(0.12, 0, 0))
key(head, sec(15.0), rot=(0.55, 0, 0.0))
key(head, sec(19.0), rot=(0.55, 0, 0.0))
# robot arrives: boy looks up, then cheers up
key(head, sec(21.0), rot=(-0.12, 0.0, -0.12))
key(head, sec(23.5), rot=(-0.05, 0, -0.18))
key(head, sec(26.0), rot=(0.0, 0, -0.1))
wiggle(head, 1, 0.05, 1.6, 27.0, 46.0, (0.0, 0, -0.1))
# sweat drop falls while worried
for i, t in enumerate(range(2, 19, 3)):
    key(sweat, sec(t), loc=(0.72, -0.5, HZ + 0.55), scl=(0.14, 0.12, 0.22))
    key(sweat, sec(t + 1.6), loc=(0.78, -0.55, HZ - 0.3), scl=(0.14, 0.12, 0.22))
    key(sweat, sec(t + 1.9), loc=(0.78, -0.55, HZ - 0.3), scl=TINY)
    key(sweat, sec(t + 2.0), loc=(0.72, -0.5, HZ + 0.55), scl=TINY)
key(sweat, sec(20.0), scl=TINY)
key(sweat, sec(46.0), scl=TINY)

# brows: worried -> happy at 21 s
for b, sx in brows:
    key(b, 1, rot=(0, 0, sx * 0.4))
    key(b, sec(20.8), rot=(0, 0, sx * 0.4))
    key(b, sec(21.8), rot=(0, 0, sx * -0.15))
    key(b, sec(55), rot=(0, 0, sx * -0.15))

# robot waves hello while the boy's arms come up
key(boy_arm_r, sec(18.6), rot=ARMS_DOWN)
key(boy_arm_r, sec(19.6), rot=ARMS_DOWN)
key(boy_arm_r, sec(26.0), rot=ARMS_DOWN)
key(boy_arm_r, sec(26.8), rot=(-2.7, 0, 0.55))
wiggle(boy_arm_r, 2, 0.25, 0.6, 26.8, 28.4, (-2.7, 0, 0.55))       # excited wave
key(boy_arm_r, sec(29.0), rot=ARMS_DOWN)
key(boy_arm_r, sec(43.9), rot=ARMS_DOWN)
key(boy_arm_r, sec(44.6), rot=(-2.7, 0, 0.55))                      # "wow!"
wiggle(boy_arm_r, 2, 0.25, 0.6, 44.6, 46.2, (-2.7, 0, 0.55))
key(boy_arm_r, sec(46.8), rot=ARMS_DOWN)

# blinking
for t in [2.2, 5.1, 9.0, 16.1, 23.2, 24.6, 30.2, 34.0, 38.4, 42.3, 47.0, 51.0]:
    for e in eyes:
        s = tuple(e.scale)
        key(e, sec(t) - 2, scl=s)
        key(e, sec(t), scl=(s[0], s[1], s[2] * 0.08))
        key(e, sec(t) + 2, scl=s)
    for e in reyes:
        s = tuple(e.scale)
        key(e, sec(t) - 2, scl=s)
        key(e, sec(t), scl=(s[0], s[1], s[2] * 0.1))
        key(e, sec(t) + 2, scl=s)

# --- robot zooms in (18.7 s), skids to a stop with overshoot (20.7 s)
R_FINAL = (1.85, 0.15, 0.0)
key(robot, 1, loc=(7.8, 0.15, 0.0), rot=(0, 0, 0), scl=(1, 1, 1))
key(robot, sec(18.5), loc=(7.8, 0.15, 0.0), rot=(0, 0.25, 0), scl=(0.95, 1, 1.06))     # wind-up
key(robot, sec(18.95), loc=(6.6, 0.15, 0.0), rot=(0, -0.35, 0), scl=(1.2, 1, 0.88))   # zoom!
key(robot, sec(19.35), loc=(4.4, 0.15, 0.25), rot=(0, -0.35, 0), scl=(1.2, 1, 0.9))
key(robot, sec(19.7), loc=(2.7, 0.15, 0.0), rot=(0, -0.35, 0), scl=(1.2, 1, 0.9))
key(robot, sec(19.95), loc=(1.75, 0.15, 0.0), rot=(0, -0.5, 0), scl=(1.15, 1, 0.9))     # brakes
key(robot, sec(20.2), loc=(1.3, 0.15, 0.0), rot=(0, 0.3, 0), scl=(0.92, 1, 1.1))        # overshoot
key(robot, sec(20.5), loc=(1.95, 0.15, 0.0), rot=(0, -0.1, 0), scl=(1.05, 1, 0.96))
key(robot, sec(20.75), loc=R_FINAL, rot=(0, 0, 0), scl=(1, 1, 1))
key(robot, sec(55), loc=R_FINAL, rot=(0, 0, 0))

# speed lines trailing the robot while it zooms in
for i, zz in enumerate((0.5, 1.1, 1.7, 2.3, 2.9, 3.4)):
    L = 1.8 + random.uniform(0, 1.0)
    sl = prim("cube", (2.6 + random.uniform(0, 0.8), -0.3, zz), (L, 0.04, 0.07), M["glow_w"],
              parent=robot, smooth=False, name="speedline")
    b = tuple(sl.scale)
    a = sec(18.95 + i * 0.03)
    key(sl, 1, scl=TINY)
    key(sl, a, scl=TINY)
    key(sl, a + 3, scl=b)
    key(sl, sec(19.85), scl=b)
    key(sl, sec(19.95), scl=TINY)

# dust cloud where the robot skids
for i in range(9):
    dx = 3.0 + i * 0.28
    sz = random.uniform(0.3, 0.5)
    dp = prim("sphere", (dx, 0.0, 0.15), (sz, sz, sz), M["dust"], name="dust")
    f0 = sec(19.9) + (i % 3)
    key(dp, 1, loc=(dx, -0.1, 0.15), scl=TINY)
    key(dp, f0, loc=(dx, -0.1, 0.15), scl=TINY)
    key(dp, f0 + 6, loc=(dx + 0.3, -0.1, 0.5), scl=(sz, sz, sz))
    key(dp, f0 + 16, loc=(dx + 0.6, -0.1, 1.0), scl=(sz * 1.5, sz * 1.5, sz * 1.5))
    key(dp, f0 + 24, loc=(dx + 0.8, -0.1, 1.3), scl=TINY)

# --- the boy's classic cartoon double-take (19.9 s): eyes pop out, jaw drops, jumps
T_TAKE = 19.9
BOY_LOC = (-0.5, 0.95, 0.0)
key(boy, 1, loc=BOY_LOC, scl=(1, 1, 1))
key(boy, sec(15.0), loc=BOY_LOC, scl=(1, 1, 1))
key(boy, sec(15.6), loc=BOY_LOC, scl=(1.06, 1.06, 0.9))          # slumps after "I give up"
key(boy, sec(19.6), loc=BOY_LOC, scl=(1.06, 1.06, 0.9))
hop(boy, T_TAKE, 0.9, BOY_LOC)
for e, eb in zip(eyes, EYE_BASE):
    key(e, sec(T_TAKE) - 1, scl=eb)
    key(e, sec(T_TAKE) + 2, scl=(eb[0] * 1.7, eb[1] * 1.3, eb[2] * 1.7))
    key(e, sec(21.4), scl=(eb[0] * 1.7, eb[1] * 1.3, eb[2] * 1.7))
    key(e, sec(21.9), scl=eb)
for q, qb in zip(pupils, PUPIL_BASE):
    loc0 = tuple(q.location)
    key(q, sec(T_TAKE) - 1, loc=loc0, scl=qb)
    key(q, sec(T_TAKE) + 2, loc=(loc0[0], loc0[1] - 0.1, loc0[2]), scl=(qb[0] * 0.5, qb[1] * 0.5, qb[2] * 0.5))
    key(q, sec(21.4), loc=(loc0[0], loc0[1] - 0.1, loc0[2]), scl=(qb[0] * 0.5, qb[1] * 0.5, qb[2] * 0.5))
    key(q, sec(21.9), loc=loc0, scl=qb)
for b, sx in brows:
    l0 = tuple(b.location)
    key(b, sec(T_TAKE) - 1, loc=l0)
    key(b, sec(T_TAKE) + 3, loc=(l0[0], l0[1] - 0.1, l0[2] + 0.38))
    key(b, sec(21.4), loc=(l0[0], l0[1] - 0.1, l0[2] + 0.38))
    key(b, sec(21.9), loc=l0)
key(head, sec(19.8), rot=(0.55, 0, 0))
key(head, sec(20.1), rot=(-0.5, 0, 0))
key(head, sec(20.6), rot=(-0.3, 0, 0.05))

# --- frustration at 12 - 13.5 s: steam from the ears, fist slams the desk, pencil flies
for t0_ in (11.6, 12.2, 12.8):
    for sx in (-1, 1):
        puff = prim("sphere", (sx * 0.95, 0.0, HZ + 0.1), (0.2, 0.2, 0.2), M["steam"], parent=head, name="steam")
        f0 = sec(t0_)
        key(puff, 1, scl=TINY)
        key(puff, f0, loc=(sx * 0.95, 0, HZ + 0.1), scl=TINY)
        key(puff, f0 + 6, loc=(sx * 1.05, 0, HZ + 0.5), scl=(0.38, 0.38, 0.38))
        key(puff, f0 + 16, loc=(sx * 1.15, 0, HZ + 1.1), scl=(0.55, 0.5, 0.5))
        key(puff, f0 + 22, loc=(sx * 1.2, 0, HZ + 1.4), scl=TINY)
key(boy_arm_r, sec(11.8), rot=(-1.0, 0, 0))
key(boy_arm_r, sec(12.45), rot=(-2.5, 0, 0.3))                   # fist up
key(boy_arm_r, sec(12.78), rot=(-0.85, 0, 0))                    # SLAM
key(boy_arm_r, sec(13.3), rot=(-1.0, 0, 0))
fs = sec(12.8)
for o_, z_, dz_ in ((desk, 0.0, 0.16), (laptop, 1.58, 0.32), (nb, 1.62, 0.26)):
    x_, y_ = o_.location.x, o_.location.y
    key(o_, fs - 1, loc=(x_, y_, z_))
    key(o_, fs + 2, loc=(x_, y_, z_ + dz_))
    key(o_, fs + 5, loc=(x_, y_, z_))
    key(o_, fs + 7, loc=(x_, y_, z_ + dz_ * 0.3))
    key(o_, fs + 9, loc=(x_, y_, z_))
p0 = tuple(pencil.location)
r0_ = tuple(pencil.rotation_euler)
key(pencil, 1, loc=p0, rot=r0_)
key(pencil, fs - 1, loc=p0, rot=r0_)
key(pencil, fs + 6, loc=(p0[0] + 0.2, p0[1], p0[2] + 1.9), rot=(r0_[0] + 3.0, r0_[1], r0_[2]))
key(pencil, fs + 14, loc=(p0[0] + 0.1, p0[1] - 0.1, p0[2] + 0.4), rot=(r0_[0] + 6.28, r0_[1], r0_[2]))
key(pencil, fs + 18, loc=p0, rot=(r0_[0] + 6.28, r0_[1], r0_[2]))
key(pencil, fs + 22, loc=p0, rot=(r0_[0] + 6.28, r0_[1], r0_[2]))

# gentle idle bounce
for t in range(22, 54, 2):
    key(rhead, sec(t), rot=(0, 0, 0.05))
    key(rhead, sec(t + 1), rot=(0, 0, -0.05))
key(rhead, sec(18.8), rot=(0, 0, 0))
key(rhead, 1, rot=(0, 0, 0))
# antenna pulse
for t in range(19, 55, 1):
    s = 0.22 + (0.06 if t % 2 else 0.0)
    key(ant, sec(t), scl=(s, s, s))

ARM_DOWN_R = (-0.25, 0, 0)
key(rob_arm_l, 1, rot=(-0.05, 0, -0.18))
key(rob_arm_r, 1, rot=(-0.05, 0, 0.18))
key(rob_arm_r, sec(20.6), rot=(-0.05, 0, 0.18))
key(rob_arm_r, sec(21.2), rot=(-0.4, 0, 2.5))                      # wave
wiggle(rob_arm_r, 2, 0.3, 0.55, 21.2, 24.2, (-0.4, 0, 2.5))
key(rob_arm_r, sec(25.0), rot=(-0.05, 0, 0.18))
# presenting gestures: point up at the cards (31 - 45 s)
key(rob_arm_l, sec(28.0), rot=(-0.05, 0, -0.18))
key(rob_arm_l, sec(29.0), rot=(-1.0, 0, -0.6))
key(rob_arm_l, sec(31.0), rot=(-2.7, 0, -0.55))
wiggle(rob_arm_l, 0, 0.18, 1.2, 31.0, 45.0, (-2.7, 0, -0.55))
key(rob_arm_l, sec(46.5), rot=(-2.7, 0, -0.55))
key(rob_arm_l, sec(47.5), rot=(-0.05, 0, -0.18))

# --- mouths follow the dialogue timing
def talk(mesh, speaker, closed, opened):
    for d in DIALOGUE:
        if d["speaker"] != speaker:
            continue
        f0, f1 = sec(d["start"]), sec(d["end"])
        key(mesh, f0 - 1, scl=closed)
        k, is_open = f0, True
        while k < f1:
            key(mesh, k, scl=opened if is_open else closed)
            is_open = not is_open
            k += 3
        key(mesh, f1, scl=closed)


mouth_closed = (0.3, 0.1, 0.07)
mouth_open = (0.34, 0.1, 0.24)
key(mouth, 1, scl=mouth_closed)
talk(mouth, "boy", mouth_closed, mouth_open)
rm_closed = (0.55, 0.05, 0.05)
rm_open = (0.5, 0.05, 0.24)
key(rmouth, 1, scl=rm_closed)
talk(rmouth, "robot", rm_closed, rm_open)
key(mouth, sec(55), scl=mouth_closed)
key(rmouth, sec(55), scl=rm_closed)

# --- speech bubbles
def bubble(d):
    if not d.get("text"):
        return
    lines = d["text"].count("\n") + 1
    longest = max(len(s) for s in d["text"].split("\n"))
    size = 0.46
    w = max(2.8, longest * size * 0.58 + 0.9)
    h = lines * size * 1.2 + 0.6
    spk_x = -0.6 if d["speaker"] == "boy" else 1.85
    x = max(-3.2 + w / 2 + 0.1, min(3.2 - w / 2 - 0.1, spk_x * 0.8))
    z = 6.6 + (lines - 1) * 0.25
    g = empty("bubble_" + d["id"], (x, -1.2, z))
    prim("cube", (0, 0, 0), (w, 0.12, h), M["bubble"], parent=g, bevel=min(0.3, h * 0.3), name="bubble_panel")
    tail_x = (spk_x - x) * 0.6
    prim("cube", (tail_x, 0, -h / 2 - 0.05), (0.5, 0.12, 0.5), M["bubble"], parent=g,
         rot=(0, math.pi / 4, 0), smooth=False, name="bubble_tail")
    inkm = M["ink"]
    text(d["text"], size, (0, -0.1, 0.0), inkm, parent=g, extrude=0.01, name="bubble_text")
    pop(g, d["start"] - 0.05, d["end"] + 0.5, big=(1, 1, 1))


for d in DIALOGUE:
    bubble(d)

# --- the three feature cards: they slide in from the sides with overshoot
def card_shell(index, zc, h):
    g = empty("card%d" % index, (0, -1.3, zc))
    prim("cube", (0, 0, 0), (5.6, 0.18, h), M["card"], parent=g, bevel=min(0.3, h * 0.2), name="card_panel")
    return g


def text_card(index, title, zc, t_in, color, from_dir):
    g = card_shell(index, zc, 1.05)
    prim("cube", (-2.55, -0.1, 0), (0.14, 0.06, 0.8), color, parent=g, name="card_bar")
    text(title, 0.36, (0.15, -0.14, 0.0), M["glow_w"], parent=g, extrude=0.02, name="card_text")
    slide(g, t_in, 44.0, from_dir)


# the six categories of the real website
CATS = [
    ("MATH", "π", M["b_cyan"], 0.55, SYM_FONT),
    ("PHYSICS", "F=ma", M["b_violet"], 0.24, None),
    ("CHEMISTRY", "H2O", M["b_green"], 0.3, None),
    ("FINANCE", "$", M["b_gold"], 0.5, None),
    ("HEALTH", "♥", M["b_pink"], 0.5, SYM_FONT),
    ("CONVERTERS", "⇄", M["b_cyan"], 0.5, SYM_FONT),
]


def category_card(index, zc, t_in, from_dir):
    g = card_shell(index, zc, 2.3)
    for i, (label, glyph, cm, gs, gf) in enumerate(CATS):
        col, row = i % 3, i // 3
        x = (-1.85, 0.0, 1.85)[col]
        zz = (0.68, -0.45)[row]
        it = empty("cat_" + label, (x, -0.12, zz), parent=g)
        prim("cyl", (0, 0, 0), (0.82, 0.82, 0.12), cm, parent=it, rot=(math.pi / 2, 0, 0), name="cat_disc")
        text(glyph, gs, (0, -0.1, 0), M["ink"], parent=it, extrude=0.01, name="cat_glyph", font=gf)
        text(label, 0.18, (0, -0.05, -0.64), M["glow_w"], parent=it, extrude=0.01, name="cat_label")
        pop(it, t_in + 0.45 + 0.13 * i, None, big=(1, 1, 1))
    slide(g, t_in, 44.0, from_dir)


text_card(0, "USEFUL ONLINE\nCALCULATORS", 9.8, 31.2, M["cyan"], -1)
category_card(1, 7.9, 35.9, +1)
text_card(2, "QUICK RESULTS +\nSTEP-BY-STEP HELP", 5.85, 40.5, M["green"], -1)

# --- sparkle burst around the laptop when the answer appears
for i in range(26):
    ang = random.uniform(0, math.tau)
    dist = random.uniform(0.8, 2.4)
    s = random.uniform(0.08, 0.2)
    sp = prim("sphere", (0, 0, 0), (s, s, s), random.choice([M["gold"], M["green"], M["cyan"], M["violet"]]),
              name="sparkle")
    x0, y0, z0 = -2.15, -0.9, 2.5
    key(sp, 1, loc=(x0, y0, z0), scl=TINY)
    key(sp, sec(T_ANS_IN), loc=(x0, y0, z0), scl=TINY)
    key(sp, sec(T_ANS_IN) + 4, loc=(x0, y0, z0), scl=(s, s, s))
    key(sp, sec(T_ANS_IN) + 30, loc=(x0 + math.cos(ang) * dist, y0 - 0.2, z0 + math.sin(ang) * dist), scl=(s * 0.8,) * 3)
    key(sp, sec(T_ANS_IN) + 50, loc=(x0 + math.cos(ang) * dist * 1.1, y0 - 0.2, z0 + math.sin(ang) * dist - 0.6), scl=TINY)

# --- end card (46.6 s -> end)
T_END = 46.6


def swipe(t0):
    """three coloured bars sweep across the screen; the scene changes while they cover it"""
    for i, mt in enumerate((M["sw_violet"], M["sw_cyan"], M["sw_gold"])):
        bar = prim("cube", (0, 0, 0), (7.5, 0.3, 20), mt, smooth=False, name="swipe")
        bar.rotation_euler = (0, 0.3, 0)
        f0 = sec(t0 + i * 0.09)
        y = -4.6 + i * 0.1          # violet bar is nearest the camera and leads
        key(bar, 1, loc=(11, y, 5.4))
        key(bar, f0, loc=(11, y, 5.4))
        key(bar, f0 + 9, loc=(0.0, y, 5.4))
        key(bar, f0 + 18, loc=(-11, y, 5.4))


swipe(T_END - 0.36)
hop(boy, 44.4, 0.6, BOY_LOC)                       # boy jumps for joy at "Wow!"
for ch in (boy, robot):
    key(ch, sec(T_END) - 1, scl=(1, 1, 1))
    key(ch, sec(T_END) + 1, scl=TINY)
for o in (desk, laptop, nb):
    key(o, sec(T_END) - 1, scl=(1, 1, 1))
    key(o, sec(T_END) + 1, scl=TINY)
key(pencil, sec(T_END) - 1, scl=tuple(pencil.scale))
key(pencil, sec(T_END) + 1, scl=TINY)

end = empty("endcard", (0, -1.0, 5.4))
ring = prim("torus", (0, 0, 2.0), (1.9, 1.9, 1.9), M["cyan"], parent=end, rot=(math.pi / 2, 0, 0), name="end_ring")
ring.modifiers.new("solid", "SOLIDIFY")
ring2 = prim("torus", (0, 0, 2.0), (2.35, 2.35, 2.35), M["violet"], parent=end, rot=(math.pi / 2, 0, 0), name="end_ring2")
hc = text("HC", 1.05, (0, -0.1, 2.0), M["glow_w"], parent=end, extrude=0.06, name="end_hc")
t1 = text("HUMPY", 1.1, (0, -0.1, 0.4), M["cyan"], parent=end, extrude=0.08, name="end_humpy")
t2 = text("CALCULATOR", 0.62, (0, -0.1, -0.4), M["glow_w"], parent=end, extrude=0.05, name="end_calc")
t3 = text(SITE, 0.36, (0, -0.1, -1.15), M["gold"], parent=end, extrude=0.02, name="end_url")
t4 = text("COMPUTE ANYTHING.\nUNDERSTAND EVERYTHING.", 0.25, (0, -0.1, -1.85), M["violet"], parent=end, extrude=0.02, name="end_tag")
pop(end, T_END + 0.1, None, big=(1, 1, 1))
for r_, spin in ((ring, 1.0), (ring2, -1.0)):
    r0 = tuple(r_.rotation_euler)
    key(r_, 1, rot=r0)
    key(r_, TOTAL_FRAMES, rot=(r0[0], r0[1] + spin * math.tau, r0[2]))
for i, t_ in enumerate((t1, t2, t3, t4)):
    base = tuple(t_.scale)
    key(t_, 1, scl=TINY)
    key(t_, sec(T_END + 0.4 + i * 0.35), scl=TINY)
    key(t_, sec(T_END + 0.4 + i * 0.35) + 6, scl=tuple(v * 1.12 for v in base))
    key(t_, sec(T_END + 0.4 + i * 0.35) + 11, scl=base)
# URL pulse at the end
for t in range(50, 55):
    key(t3, sec(t), scl=(1, 1, 1))
    key(t3, sec(t + 0.5), scl=(1.08, 1.08, 1.08))

# ================================================================== lights
def light(name, kind, loc, rot, energy, color=(1, 1, 1), size=None):
    ld = bpy.data.lights.new(name, kind)
    ld.energy = energy
    ld.color = color
    if size is not None:
        if kind == "AREA":
            ld.size = size
        elif kind == "SUN":
            ld.angle = size
    o = link(bpy.data.objects.new(name, ld))
    o.location = loc
    o.rotation_euler = rot
    return o


light("key", "SUN", (0, -8, 10), (math.radians(55), 0, math.radians(-18)), 3.2, (1.0, 0.96, 0.9), 0.15)
light("fill", "AREA", (-6, -7, 5), (math.radians(90), 0, math.radians(-40)), 900, (0.6, 0.75, 1.0), 6)
light("rim", "AREA", (6, 2, 6), (math.radians(80), 0, math.radians(120)), 700, (0.4, 0.9, 1.0), 4)
light("front", "AREA", (0, -9, 4), (math.radians(90), 0, 0), 500, (1, 1, 1), 8)

# ================================================================== camera
cam_data = bpy.data.cameras.new("cam")
cam_data.lens = 35
cam_data.sensor_fit = "VERTICAL"
cam_data.sensor_height = 36
cam = link(bpy.data.objects.new("camera", cam_data))
cam.rotation_euler = (math.pi / 2, 0, 0)
scene.camera = cam
CZ = 5.1
key(cam, 1, loc=(0, -11.9, CZ))
key(cam, sec(18.5), loc=(0, -11.6, CZ))
key(cam, sec(19.95), loc=(0, -10.9, CZ - 0.1))        # punch in on the double-take
key(cam, sec(22.5), loc=(0, -11.4, CZ))
key(cam, sec(31), loc=(0, -11.7, CZ + 0.1))
key(cam, sec(46.6), loc=(0, -11.6, CZ + 0.1))
key(cam, TOTAL_FRAMES, loc=(0, -11.0, CZ))
for i in range(9):                                   # shake when the robot skids in
    a = 0.02 * (1 - i / 9.0) * (1 if i % 2 else -1)
    key(cam, sec(19.95) + i * 2, rot=(math.pi / 2 + a, 0, a * 0.7))
# subtle hand-held shake
for fr in range(1, TOTAL_FRAMES + 40, 40):
    key(cam, min(fr, TOTAL_FRAMES), rot=(math.pi / 2 + random.uniform(-0.006, 0.006), 0, random.uniform(-0.006, 0.006)))

# ================================================================== render
r = scene.render
r.engine = "CYCLES"
r.resolution_x = WIDTH
r.resolution_y = HEIGHT
r.resolution_percentage = ARGS.scale
r.fps = FPS
r.image_settings.file_format = "PNG"
r.image_settings.color_mode = "RGB"
r.image_settings.compression = 15
r.use_overwrite = True
r.use_file_extension = True
safe_set(r, "use_persistent_data", True)
safe_set(r, "use_motion_blur", True)
safe_set(r, "motion_blur_shutter", 0.4)

cy = scene.cycles
safe_set(cy, "device", "CPU")
safe_set(cy, "samples", ARGS.samples)
safe_set(cy, "use_adaptive_sampling", True)
safe_set(cy, "adaptive_threshold", 0.03)
safe_set(cy, "use_denoising", True)
safe_set(cy, "denoiser", "OPENIMAGEDENOISE")
safe_set(cy, "denoising_quality", "FAST")
safe_set(cy, "max_bounces", int(os.environ.get("HC_BOUNCES", "2")))
safe_set(cy, "diffuse_bounces", 1)
safe_set(cy, "glossy_bounces", 2)
safe_set(cy, "transmission_bounces", 0)
safe_set(cy, "volume_bounces", 0)
safe_set(cy, "transparent_max_bounces", 2)
safe_set(cy, "caustics_reflective", False)
safe_set(cy, "caustics_refractive", False)
safe_set(cy, "sample_clamp_indirect", 6.0)
safe_set(scene.view_settings, "view_transform", "Standard")

if ARGS.stills:
    OUT.mkdir(parents=True, exist_ok=True)
    for fr in [int(x) for x in ARGS.stills.split(",") if x.strip()]:
        scene.frame_set(fr)
        r.filepath = str(OUT / ("still_%04d.png" % fr))
        bpy.ops.render.render(write_still=True)
        print("STILL DONE", fr)
else:
    FRAMES_DIR.mkdir(parents=True, exist_ok=True)
    scene.frame_start = ARGS.start
    scene.frame_end = ARGS.end
    r.filepath = str(FRAMES_DIR / "frame_")
    print("Rendering frames %d-%d at %d%% (%d samples)" % (ARGS.start, ARGS.end, ARGS.scale, ARGS.samples))
    bpy.ops.render.render(animation=True)
    print("RENDER DONE")
