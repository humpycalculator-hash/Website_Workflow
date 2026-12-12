import bpy
import math
from mathutils import Vector
from pathlib import Path

# Humpy Calculator 3D intro ad
# Render target: 1080x1920 portrait, 25 fps, 55 seconds.
# Original primitive-based cartoon characters and props.

OUT = Path("output")import bpy
import math
from mathutils import Vector
from pathlib import Path

# Humpy Calculator 3D intro ad
# 1080x1920 portrait, 25 fps, 55 seconds (1375 PNG frames).

OUT = Path("output")
OUT.mkdir(parents=True, exist_ok=True)
FRAMES = OUT / "frames"
FRAMES.mkdir(parents=True, exist_ok=True)

FPS = 25
DURATION = 55
END = FPS * DURATION

# Reset the default scene.
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete(use_global=False)
scene = bpy.context.scene

# Select an available render engine.
available_engines = {
    item.identifier
    for item in scene.render.bl_rna.properties["engine"].enum_items
}
if "BLENDER_EEVEE_NEXT" in available_engines:
    scene.render.engine = "BLENDER_EEVEE_NEXT"
elif "BLENDER_EEVEE" in available_engines:
    scene.render.engine = "BLENDER_EEVEE"
else:
    scene.render.engine = "BLENDER_WORKBENCH"

# Keep Eevee settings compatible across Blender versions.
if hasattr(scene, "eevee") and hasattr(scene.eevee, "taa_render_samples"):
    scene.eevee.taa_render_samples = 16

scene.render.resolution_x = 1080
scene.render.resolution_y = 1920
scene.render.resolution_percentage = 100
scene.render.fps = FPS
scene.frame_start = 1
scene.frame_end = END
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGB"
scene.render.image_settings.color_depth = "8"
scene.render.use_file_extension = True
scene.render.filepath = str((FRAMES / "frame_").resolve())

if scene.world is None:
    scene.world = bpy.data.worlds.new("Humpy Calculator World")
scene.world.color = (0.035, 0.045, 0.085)

scene.view_settings.view_transform = "Standard"
try:
    scene.view_settings.look = "Medium High Contrast"
except (TypeError, AttributeError):
    pass
scene.view_settings.exposure = 0
scene.view_settings.gamma = 1

# Materials and helpers.
def mat(name, color, metallic=0.0, rough=0.55, emission=0.0):
    material = bpy.data.materials.new(name)
    material.diffuse_color = (*color, 1)
    material.use_nodes = True
    bs = material.node_tree.nodes.get("Principled BSDF")
    if bs:
        bs.inputs["Base Color"].default_value = (*color, 1)
        bs.inputs["Metallic"].default_value = metallic
        bs.inputs["Roughness"].default_value = rough
        emission_color = bs.inputs.get("Emission Color")
        if emission_color:
            emission_color.default_value = (*color, 1)
        emission_strength = bs.inputs.get("Emission Strength")
        if emission_strength:
            emission_strength.default_value = emission
    return material


def assign(obj, material):
    obj.data.materials.append(material)
    return obj


def cube(name, loc, scale, material, bevel=0.12):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    obj = bpy.context.object
    obj.name = name
    obj.dimensions = scale
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if bevel:
        modifier = obj.modifiers.new("Soft cartoon edges", "BEVEL")
        modifier.width = bevel
        modifier.segments = 3
        obj.modifiers.new("Weighted corner normals", "WEIGHTED_NORMAL")
    return assign(obj, material)


def uv(name, loc, scale, material):
    bpy.ops.mesh.primitive_uv_sphere_add(
        segments=24, ring_count=16, location=loc
    )
    obj = bpy.context.object
    obj.name = name
    obj.scale = scale
    bpy.ops.object.shade_smooth()
    return assign(obj, material)


def cylinder(name, loc, radius, depth, material, rotation=(0, 0, 0)):
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=32, radius=radius, depth=depth,
        location=loc, rotation=rotation
    )
    obj = bpy.context.object
    obj.name = name
    obj.modifiers.new("Rounded edges", "BEVEL").width = 0.06
    obj.modifiers.new("Weighted normals", "WEIGHTED_NORMAL")
    return assign(obj, material)


def text_obj(body, loc, size, material, name=None):
    curve = bpy.data.curves.new(name or body, "FONT")
    curve.body = body
    curve.size = size
    curve.extrude = 0.006
    curve.align_x = "CENTER"
    curve.align_y = "CENTER"
    obj = bpy.data.objects.new(name or body, curve)
    scene.collection.objects.link(obj)
    obj.location = loc
    obj.rotation_euler = (math.radians(90), 0, 0)
    obj.data.materials.append(material)
    return obj


def key_loc(obj, frame, loc):
    obj.location = loc
    obj.keyframe_insert(data_path="location", frame=frame)


def key_scale(obj, frame, scale):
    obj.scale = scale
    obj.keyframe_insert(data_path="scale", frame=frame)


def show_between(obj, start, end):
    key_scale(obj, max(1, start - 1), (0.001, 0.001, 0.001))
    key_scale(obj, start, (1, 1, 1))
    key_scale(obj, end, (1, 1, 1))
    key_scale(obj, min(END, end + 1), (0.001, 0.001, 0.001))


# Palette.
navy = mat("Deep midnight blue", (0.018, 0.035, 0.09))
blue = mat("Humpy electric blue", (0.04, 0.28, 0.95), 0.15, emission=0.25)
cyan = mat("Bright cyan", (0.05, 0.8, 1.0), 0.1, emission=0.35)
white = mat("Warm white", (0.92, 0.96, 1.0), rough=0.35)
skin = mat("Warm skin", (0.72, 0.39, 0.22))
hair = mat("Dark hair", (0.045, 0.025, 0.02))
shirt = mat("Boy blue hoodie", (0.06, 0.22, 0.62))
pants = mat("Dark trousers", (0.035, 0.055, 0.12))
metal = mat("Robot pearl silver", (0.55, 0.68, 0.78), 0.72, 0.25)
dark = mat("Robot joints", (0.045, 0.08, 0.13), 0.45)
green = mat("Success green", (0.1, 0.9, 0.48), emission=0.3)
yellow = mat("Warm desk light", (1.0, 0.55, 0.08), emission=0.2)

# Background and floor.
cube("Studio backdrop", (0, 2, 4.5), (14, 0.5, 12), navy, 0.2)
floor_material = mat("Floor blue", (0.035, 0.065, 0.14))
cube("Floor", (0, 0, -0.22), (14, 14, 0.4), floor_material, 0.1)

# Desk.
desk_material = mat("Desk oak", (0.38, 0.19, 0.09))
cube("Study desk top", (0, -0.2, 1.75), (5.7, 2.0, 0.22), desk_material, 0.12)
for x in (-2.45, 2.45):
    cube("Desk leg", (x, 0.35, 0.85), (0.18, 0.18, 1.7), dark, 0.04)

# Laptop, notebook and pencil.
cube("Laptop base", (0.2, -0.45, 1.91), (1.7, 1.0, 0.10), dark, 0.06)
cube("Laptop screen", (0.2, 0.02, 2.48), (1.7, 0.10, 1.05), dark, 0.07)
cube("Laptop display", (0.2, -0.04, 2.48), (1.48, 0.025, 0.83), blue, 0.025)
text_obj("x + 18 = 42", (0.2, -0.065, 2.48), 0.19, white, "Laptop equation")
cube("Notebook", (-1.65, -0.35, 1.91), (1.15, 0.82, 0.055), white, 0.03)
text_obj("TRY AGAIN!", (-1.65, -0.79, 1.96), 0.14, blue, "Notebook writing")
cylinder("Pencil", (1.65, -0.45, 1.98), 0.035, 0.9, yellow, (0, math.radians(90), 0))

# Boy character.
boy_parts = [
    uv("Boy head", (-1.35, -1.25, 3.2), (0.52, 0.45, 0.58), skin),
    uv("Boy hair", (-1.35, -1.22, 3.58), (0.54, 0.46, 0.28), hair),
    uv("Boy body", (-1.35, -1.2, 2.45), (0.55, 0.42, 0.72), shirt),
    uv("Boy left eye", (-1.53, -1.67, 3.25), (0.055, 0.035, 0.07), dark),
    uv("Boy right eye", (-1.17, -1.67, 3.25), (0.055, 0.035, 0.07), dark),
    uv("Boy nose", (-1.35, -1.69, 3.12), (0.07, 0.05, 0.08), skin),
]
arm1 = cylinder("Boy left arm", (-1.85, -1.12, 2.08), 0.14, 0.85, skin, (0, math.radians(65), 0))
arm2 = cylinder("Boy right arm", (-0.85, -1.12, 2.08), 0.14, 0.85, skin, (0, math.radians(-65), 0))
boy_parts.extend([arm1, arm2])
for part in boy_parts:
    part["character"] = "boy"

# Robot character.
robot_parts = [
    uv("Robot torso", (3.7, -1.0, 2.65), (0.55, 0.42, 0.72), metal),
    cube("Robot chest screen", (3.7, -1.43, 2.72), (0.58, 0.06, 0.38), dark, 0.08),
    text_obj("HC", (3.7, -1.48, 2.72), 0.20, cyan, "Robot chest logo"),
    cylinder("Robot neck", (3.7, -1.0, 3.38), 0.16, 0.2, dark),
    uv("Robot head", (3.7, -1.0, 3.85), (0.62, 0.46, 0.48), metal),
    cube("Robot face panel", (3.7, -1.43, 3.83), (0.78, 0.07, 0.32), dark, 0.13),
    uv("Robot left eye", (3.48, -1.49, 3.85), (0.08, 0.035, 0.08), cyan),
    uv("Robot right eye", (3.92, -1.49, 3.85), (0.08, 0.035, 0.08), cyan),
    cylinder("Robot antenna", (3.7, -1.0, 4.42), 0.045, 0.35, dark),
    uv("Robot antenna light", (3.7, -1.0, 4.62), (0.12, 0.12, 0.12), yellow),
]
for side in (-1, 1):
    robot_parts.extend([
        cylinder("Robot arm", (3.7 + side * 0.72, -1.0, 2.65), 0.13, 0.72, metal, (0, math.radians(90), 0)),
        uv("Robot hand", (3.7 + side * 1.08, -1.0, 2.65), (0.18, 0.18, 0.18), dark),
        cylinder("Robot leg", (3.7 + side * 0.28, -1.0, 1.75), 0.16, 0.75, metal),
        uv("Robot foot", (3.7 + side * 0.28, -1.15, 1.35), (0.28, 0.38, 0.15), dark),
    ])

# Robot enters from the right and stops beside the student.
for part in robot_parts:
    start = part.location.copy()
    final = (start.x - 2.25, start.y, start.z)
    key_loc(part, 1, start)
    key_loc(part, 470, start)
    key_loc(part, 520, final)
    key_loc(part, END, final)

# Speech bubble and feature cards.
bubble = cube("Robot speech panel", (0.55, -2.1, 5.15), (4.6, 0.16, 1.05), blue, 0.22)
bubble_text = text_obj("LET'S SOLVE IT!", (0.55, -2.21, 5.15), 0.34, white, "Robot speech")
show_between(bubble, 525, 760)
show_between(bubble_text, 525, 760)

card1 = cube("Feature card one", (0, -2.0, 5.1), (5.2, 0.16, 0.82), blue, 0.16)
card1t = text_obj("USEFUL ONLINE CALCULATORS", (0, -2.11, 5.1), 0.25, white, "Feature one")
card2 = cube("Feature card two", (0, -2.0, 4.0), (5.2, 0.16, 0.82), blue, 0.16)
card2t = text_obj("DIFFERENT CALCULATION CATEGORIES", (0, -2.11, 4.0), 0.22, white, "Feature two")
card3 = cube("Feature card three", (0, -2.0, 2.9), (5.2, 0.16, 0.82), blue, 0.16)
card3t = text_obj("QUICK RESULTS + STEP-BY-STEP HELP", (0, -2.11, 2.9), 0.21, white, "Feature three")
for obj in (card1, card1t, card2, card2t, card3, card3t):
    show_between(obj, 780, 1160)

# Final brand card.
end_panel = cube("End card panel", (0, -2.35, 4.45), (6.3, 0.18, 2.55), blue, 0.3)
end_logo = text_obj("HUMPY", (0, -2.48, 5.05), 0.68, white, "Humpy logo")
end_calc = text_obj("CALCULATOR", (0, -2.48, 4.42), 0.44, cyan, "Calculator logo")
end_url = text_obj("humpycalculator.com", (0, -2.48, 3.82), 0.34, white, "Website address")
tagline = text_obj("COMPUTE SMARTER. EVERY DAY.", (0, -2.48, 3.25), 0.19, white, "Tagline")
for obj in (end_panel, end_logo, end_calc, end_url, tagline):
    show_between(obj, 1165, END)

# Floating mathematical symbols.
for i, (x, z) in enumerate([(-3.0, 5.5), (3.0, 5.9), (-2.8, 4.2), (2.8, 3.7)]):
    obj = text_obj("+", (x, -1.9, z), 0.6, cyan, f"Floating plus {i}")
    key_loc(obj, 1, (x, -1.9, z - 0.2))
    key_loc(obj, END, (x, -1.9, z + 0.35))

# Lighting.
def area(name, loc, power, color, size, target):
    bpy.ops.object.light_add(type="AREA", location=loc)
    light = bpy.context.object
    light.name = name
    light.data.energy = power
    light.data.color = color
    light.data.shape = "DISK"
    light.data.size = size
    light.rotation_euler = (Vector(target) - light.location).to_track_quat("-Z", "Y").to_euler()
    return light

area("Key softbox", (0, -8, 8), 1700, (0.72, 0.83, 1.0), 7, (0, 0, 3))
area("Blue rim", (5, 1, 6), 1300, (0.12, 0.35, 1.0), 5, (0, 0, 3))
area("Warm fill", (-5, -3, 4), 900, (1.0, 0.58, 0.3), 4, (0, 0, 2.5))

# Portrait camera.
bpy.ops.object.camera_add(location=(0, -17, 5.1))
cam = bpy.context.object
cam.name = "Portrait camera"
target = Vector((0, -0.2, 3.35))
cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
cam.data.lens = 45
scene.camera = cam

# Opening headline and answer graphic.
headline = text_obj("STUCK ON A CALCULATION?", (0, -2.2, 6.25), 0.32, white, "Opening headline")
show_between(headline, 1, 450)
answer = text_obj("24", (0, -2.25, 5.95), 0.7, green, "Answer graphic")
show_between(answer, 900, 1120)

for frame, label in [
    (1, "Boy struggles"),
    (470, "Robot enters"),
    (525, "Robot speaks"),
    (780, "Feature showcase"),
    (1165, "Website end card"),
]:
    scene.timeline_markers.new(label, frame=frame)

# Smooth interpolation where the Blender version exposes F-curves.
for obj in scene.objects:
    anim = obj.animation_data
    if not anim or not anim.action:
        continue
    action = anim.action
    try:
        for layer in action.layers:
            for strip in layer.strips:
                if strip.type == "KEYFRAME":
                    for channelbag in strip.channelbags:
                        for fcurve in channelbag.fcurves:
                            for key in fcurve.keyframe_points:
                                key.interpolation = "BEZIER"
    except (AttributeError, TypeError, RuntimeError) as exc:
        print(f"Interpolation adjustment skipped for {obj.name}: {exc}")

# Save the editable Blender project, then render the PNG sequence.
scene.camera = cam
scene.frame_set(1)
project_path = OUT / "humpycalculator_intro_project.blend"
bpy.ops.wm.save_as_mainfile(filepath=str(project_path.resolve()))

print("HUMPY CALCULATOR INTRO")
print("Blender:", bpy.app.version_string)
print("Project:", project_path.resolve())
print("Camera:", scene.camera.name if scene.camera else "MISSING")
print("Frames:", END)
print("PNG output:", FRAMES.resolve())

if scene.camera is None:
    raise RuntimeError("Cannot render: active scene camera is missing.")

bpy.ops.render.render(animation=True)
print("BLENDER RENDER COMPLETED")

OUT.mkdir(parents=True, exist_ok=True)

FPS = 25
DURATION = 55
END = FPS * DURATION

# -------------------------------------------------------------------
# RESET SCENE
# -------------------------------------------------------------------
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete(use_global=False)

scene = bpy.context.scene

# -------------------------------------------------------------------
# RENDER ENGINE AND OUTPUT SETTINGS
# -------------------------------------------------------------------
available_engines = scene.render.bl_rna.properties["engine"].enum_items.keys()

if "BLENDER_EEVEE_NEXT" in available_engines:
    scene.render.engine = "BLENDER_EEVEE_NEXT"
elif "BLENDER_EEVEE" in available_engines:
    scene.render.engine = "BLENDER_EEVEE"
else:
    scene.render.engine = "BLENDER_WORKBENCH"

# Blender 5.x Eevee sampling, when the property is available.
if hasattr(scene, "eevee") and hasattr(scene.eevee, "taa_render_samples"):
    scene.eevee.taa_render_samples = 16

scene.render.resolution_x = 1080
scene.render.resolution_y = 1920
scene.render.resolution_percentage = 100
scene.render.fps = FPS
scene.frame_start = 1
scene.frame_end = END

# Render PNG frames; GitHub Actions FFmpeg step creates the MP4.
FRAMES = OUT / "frames"
FRAMES.mkdir(parents=True, exist_ok=True)

scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGB"
scene.render.image_settings.color_depth = "8"
scene.render.use_file_extension = True
scene.render.filepath = str((FRAMES / "frame_").resolve())

# Set a world background safely.
if scene.world is None:
    scene.world = bpy.data.worlds.new("Humpy Calculator World")
scene.world.color = (0.035, 0.045, 0.085)

# Color management.
scene.view_settings.view_transform = "Standard"
try:
    scene.view_settings.look = "Medium High Contrast"
except (TypeError, AttributeError):
    pass
scene.view_settings.exposure = 0
scene.view_settings.gamma = 1

# -------------------------------------------------------------------
# MATERIALS AND HELPERS
# -------------------------------------------------------------------
def mat(name, color, metallic=0.0, rough=0.55, emission=0.0):
    material = bpy.data.materials.new(name)
    material.diffuse_color = (*color, 1)
    material.use_nodes = True
    bs = material.node_tree.nodes.get("Principled BSDF")

    if bs:
        bs.inputs["Base Color"].default_value = (*color, 1)
        bs.inputs["Metallic"].default_value = metallic
        bs.inputs["Roughness"].default_value = rough

        emission_color = bs.inputs.get("Emission Color")
        if emission_color:
            emission_color.default_value = (*color, 1)

        emission_strength = bs.inputs.get("Emission Strength")
        if emission_strength:
            emission_strength.default_value = emission

    return material


def assign(obj, material):
    obj.data.materials.append(material)
    return obj


def cube(name, loc, scale, material, bevel=0.12):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    obj = bpy.context.object
    obj.name = name
    obj.dimensions = scale
    bpy.ops.object.transform_apply(
        location=False, rotation=False, scale=True
    )

    if bevel:
        modifier = obj.modifiers.new("Soft cartoon edges", "BEVEL")
        modifier.width = bevel
        modifier.segments = 3
        obj.modifiers.new("Weighted corner normals", "WEIGHTED_NORMAL")

    return assign(obj, material)


def uv(name, loc, scale, material):
    bpy.ops.mesh.primitive_uv_sphere_add(
        segments=24, ring_count=16, location=loc
    )
    obj = bpy.context.object
    obj.name = name
    obj.scale = scale
    bpy.ops.object.shade_smooth()
    return assign(obj, material)


def cylinder(name, loc, radius, depth, material, rotation=(0, 0, 0)):
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=32,
        radius=radius,
        depth=depth,
        location=loc,
        rotation=rotation
    )
    obj = bpy.context.object
    obj.name = name
    obj.modifiers.new("Rounded edges", "BEVEL").width = 0.06
    obj.modifiers.new("Weighted normals", "WEIGHTED_NORMAL")
    return assign(obj, material)


def text_obj(body, loc, size, material, name=None):
    curve = bpy.data.curves.new(name or body, "FONT")
    curve.body = body
    curve.size = size
    curve.extrude = 0.006
    curve.align_x = "CENTER"
    curve.align_y = "CENTER"

    obj = bpy.data.objects.new(name or body, curve)
    scene.collection.objects.link(obj)
    obj.location = loc

    # Text faces the camera, which is on the negative Y side.
    obj.rotation_euler = (math.radians(90), 0, 0)
    obj.data.materials.append(material)
    return obj


def key_loc(obj, frame, loc):
    obj.location = loc
    obj.keyframe_insert(data_path="location", frame=frame)


def key_scale(obj, frame, scale):
    obj.scale = scale
    obj.keyframe_insert(data_path="scale", frame=frame)


def show_between(obj, start, end):
    key_scale(obj, max(1, start - 1), (0.001, 0.001, 0.001))
    key_scale(obj, start, (1, 1, 1))
    key_scale(obj, end, (1, 1, 1))
    key_scale(obj, min(END, end + 1), (0.001, 0.001, 0.001))


# -------------------------------------------------------------------
# COLORS
# -------------------------------------------------------------------
navy = mat("Deep midnight blue", (0.018, 0.035, 0.09))
blue = mat(
    "Humpy electric blue", (0.04, 0.28, 0.95),
    metallic=0.15, emission=0.25
)
cyan = mat(
    "Bright cyan", (0.05, 0.8, 1.0),
    metallic=0.1, emission=0.35
)
white = mat("Warm white", (0.92, 0.96, 1.0), rough=0.35)
skin = mat("Warm skin", (0.72, 0.39, 0.22))
hair = mat("Dark hair", (0.045, 0.025, 0.02))
shirt = mat("Boy blue hoodie", (0.06, 0.22, 0.62))
pants = mat("Dark trousers", (0.035, 0.055, 0.12))
metal = mat(
    "Robot pearl silver", (0.55, 0.68, 0.78),
    metallic=0.72, rough=0.25
)
dark = mat("Robot joints", (0.045, 0.08, 0.13), metallic=0.45)
green = mat("Success green", (0.1, 0.9, 0.48), emission=0.3)
yellow = mat("Warm desk light", (1.0, 0.55, 0.08), emission=0.2)

# -------------------------------------------------------------------
# BACKGROUND AND FLOOR
# -------------------------------------------------------------------
cube("Studio backdrop", (0, 2, 4.5), (14, 0.5, 12), navy, 0.2)
floor_material = mat("Floor blue", (0.035, 0.065, 0.14))
cube("Floor", (0, 0, -0.22), (14, 14, 0.4), floor_material, 0.1)

# -------------------------------------------------------------------
# DESK
# -------------------------------------------------------------------
desk_material = mat("Desk oak", (0.38, 0.19, 0.09))
cube("Study desk top", (0, -0.2, 1.75), (5.7, 2.0, 0.22), desk_material, 0.12)

for x in (-2.45, 2.45):
    cube("Desk leg", (x, 0.35, 0.85), (0.18, 0.18, 1.7), dark, 0.04)

# -------------------------------------------------------------------
# LAPTOP, NOTEBOOK AND PENCIL
# -------------------------------------------------------------------
cube("Laptop base", (0.2, -0.45, 1.91), (1.7, 1.0, 0.10), dark, 0.06)
cube("Laptop screen", (0.2, 0.02, 2.48), (1.7, 0.10, 1.05), dark, 0.07)
cube("Laptop display", (0.2, -0.04, 2.48), (1.48, 0.025, 0.83), blue, 0.025)
text_obj("x + 18 = 42", (0.2, -0.065, 2.48), 0.19, white, "Laptop equation")

cube("Notebook", (-1.65, -0.35, 1.91), (1.15, 0.82, 0.055), white, 0.03)
text_obj("TRY AGAIN!", (-1.65, -0.79, 1.96), 0.14, blue, "Notebook writing")
cylinder(
    "Pencil", (1.65, -0.45, 1.98), 0.035, 0.9,
    yellow, (0, math.radians(90), 0)
)

# -------------------------------------------------------------------
# BOY: STYLIZED STUDENT
# -------------------------------------------------------------------
boy_parts = [
    uv("Boy head", (-1.35, -1.25, 3.2), (0.52, 0.45, 0.58), skin),
    uv("Boy hair", (-1.35, -1.22, 3.58), (0.54, 0.46, 0.28), hair),
    uv("Boy body", (-1.35, -1.2, 2.45), (0.55, 0.42, 0.72), shirt),
    uv("Boy left eye", (-1.53, -1.67, 3.25), (0.055, 0.035, 0.07), dark),
    uv("Boy right eye", (-1.17, -1.67, 3.25), (0.055, 0.035, 0.07), dark),
    uv("Boy nose", (-1.35, -1.69, 3.12), (0.07, 0.05, 0.08), skin),
]

arm1 = cylinder(
    "Boy left arm", (-1.85, -1.12, 2.08), 0.14, 0.85,
    skin, (0, math.radians(65), 0)
)
arm2 = cylinder(
    "Boy right arm", (-0.85, -1.12, 2.08), 0.14, 0.85,
    skin, (0, math.radians(-65), 0)
)
boy_parts.extend([arm1, arm2])

for part in boy_parts:
    part["character"] = "boy"

# -------------------------------------------------------------------
# ROBOT
# -------------------------------------------------------------------
robot_parts = [
    uv("Robot torso", (3.7, -1.0, 2.65), (0.55, 0.42, 0.72), metal),
    cube("Robot chest screen", (3.7, -1.43, 2.72), (0.58, 0.06, 0.38), dark, 0.08),
    text_obj("HC", (3.7, -1.48, 2.72), 0.20, cyan, "Robot chest logo"),
    cylinder("Robot neck", (3.7, -1.0, 3.38), 0.16, 0.2, dark),
    uv("Robot head", (3.7, -1.0, 3.85), (0.62, 0.46, 0.48), metal),
    cube("Robot face panel", (3.7, -1.43, 3.83), (0.78, 0.07, 0.32), dark, 0.13),
    uv("Robot left eye", (3.48, -1.49, 3.85), (0.08, 0.035, 0.08), cyan),
    uv("Robot right eye", (3.92, -1.49, 3.85), (0.08, 0.035, 0.08), cyan),
    cylinder("Robot antenna", (3.7, -1.0, 4.42), 0.045, 0.35, dark),
    uv("Robot antenna light", (3.7, -1.0, 4.62), (0.12, 0.12, 0.12), yellow),
]

for side in (-1, 1):
    robot_parts.append(
        cylinder(
            "Robot arm", (3.7 + side * 0.72, -1.0, 2.65),
            0.13, 0.72, metal, (0, math.radians(90), 0)
        )
    )
    robot_parts.append(
        uv("Robot hand", (3.7 + side * 1.08, -1.0, 2.65), (0.18, 0.18, 0.18), dark)
    )
    robot_parts.append(
        cylinder("Robot leg", (3.7 + side * 0.28, -1.0, 1.75), 0.16, 0.75, metal)
    )
    robot_parts.append(
        uv("Robot foot", (3.7 + side * 0.28, -1.15, 1.35), (0.28, 0.38, 0.15), dark)
    )

# Move the robot from off-screen right to beside the boy.
for part in robot_parts:
    start = part.location.copy()
    final = (start.x - 2.25, start.y, start.z)
    key_loc(part, 1, start)
    key_loc(part, 470, start)
    key_loc(part, 520, final)
    key_loc(part, END, final)

# -------------------------------------------------------------------
# ROBOT SPEECH BUBBLE AND FEATURE CARDS
# -------------------------------------------------------------------
bubble = cube("Robot speech panel", (0.55, -2.1, 5.15), (4.6, 0.16, 1.05), blue, 0.22)
bubble_text = text_obj("LET'S SOLVE IT!", (0.55, -2.21, 5.15), 0.34, white, "Robot speech")
show_between(bubble, 525, 760)
show_between(bubble_text, 525, 760)

card1 = cube("Feature card one", (0, -2.0, 5.1), (5.2, 0.16, 0.82), blue, 0.16)
card1t = text_obj("USEFUL ONLINE CALCULATORS", (0, -2.11, 5.1), 0.25, white, "Feature one")

card2 = cube("Feature card two", (0, -2.0, 4.0), (5.2, 0.16, 0.82), blue, 0.16)
card2t = text_obj("DIFFERENT CALCULATION CATEGORIES", (0, -2.11, 4.0), 0.22, white, "Feature two")

card3 = cube("Feature card three", (0, -2.0, 2.9), (5.2, 0.16, 0.82), blue, 0.16)
card3t = text_obj("QUICK RESULTS + STEP-BY-STEP HELP", (0, -2.11, 2.9), 0.21, white, "Feature three")

for obj in (card1, card1t, card2, card2t, card3, card3t):
    show_between(obj, 780, 1160)

# -------------------------------------------------------------------
# END CARD
# -------------------------------------------------------------------
end_panel = cube("End card panel", (0, -2.35, 4.45), (6.3, 0.18, 2.55), blue, 0.3)
end_logo = text_obj("HUMPY", (0, -2.48, 5.05), 0.68, white, "Humpy logo")
end_calc = text_obj("CALCULATOR", (0, -2.48, 4.42), 0.44, cyan, "Calculator logo")
end_url = text_obj("humpycalculator.com", (0, -2.48, 3.82), 0.34, white, "Website address")
tagline = text_obj("COMPUTE SMARTER. EVERY DAY.", (0, -2.48, 3.25), 0.19, white, "Tagline")

for obj in (end_panel, end_logo, end_calc, end_url, tagline):
    show_between(obj, 1165, END)

# -------------------------------------------------------------------
# FLOATING PLUS SIGNS
# -------------------------------------------------------------------
for i, (x, z) in enumerate([
    (-3.0, 5.5), (3.0, 5.9), (-2.8, 4.2), (2.8, 3.7)
]):
    obj = text_obj("+", (x, -1.9, z), 0.6, cyan, f"Floating plus {i}")
    key_loc(obj, 1, (x, -1.9, z - 0.2))
    key_loc(obj, END, (x, -1.9, z + 0.35))

# -------------------------------------------------------------------
# LIGHTING
# -------------------------------------------------------------------
def area(name, loc, power, color, size, target):
    bpy.ops.object.light_add(type="AREA", location=loc)
    light = bpy.context.object
    light.name = name
    light.data.energy = power
    light.data.color = color
    light.data.shape = "DISK"
    light.data.size = size
    light.rotation_euler = (
        Vector(target) - light.location
    ).to_track_quat("-Z", "Y").to_euler()
    return light


area("Key softbox", (0, -8, 8), 1700, (0.72, 0.83, 1.0), 7, (0, 0, 3))
area("Blue rim", (5, 1, 6), 1300, (0.12, 0.35, 1.0), 5, (0, 0, 3))
area("Warm fill", (-5, -3, 4), 900, (1.0, 0.58, 0.3), 4, (0, 0, 2.5))

# -------------------------------------------------------------------
# CAMERA (THIS WAS MISSING FROM THE ACTIVE SCENE IN THE PREVIOUS FILE)
# -------------------------------------------------------------------
bpy.ops.object.camera_add(location=(0, -17, 5.1))
cam = bpy.context.object
cam.name = "Portrait camera"

target = Vector((0, -0.2, 3.35))
cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
cam.data.lens = 45
scene.camera = cam  # Required: assign the camera to the scene.

# -------------------------------------------------------------------
# HEADLINE, ANSWER GRAPHIC AND TIMELINE MARKERS
# -------------------------------------------------------------------
headline = text_obj(
    "STUCK ON A CALCULATION?",
    (0, -2.2, 6.25), 0.32, white, "Opening headline"
)
show_between(headline, 1, 450)

answer = text_obj(
    "24",
    (0, -2.25, 5.95), 0.7, green, "Answer graphic"
)
show_between(answer, 900, 1120)

for frame, label in [
    (1, "Boy struggles"),
    (470, "Robot enters"),
    (525, "Robot speaks"),
    (780, "Feature showcase"),
    (1165, "Website end card"),
]:
    scene.timeline_markers.new(label, frame=frame)

# -------------------------------------------------------------------
# SMOOTH ANIMATION INTERPOLATION
# -------------------------------------------------------------------
# Blender 5.x Actions may use layered storage. Keep rendering safe if a
# particular action does not expose editable F-curves through this API.
for obj in scene.objects:
    animation_data = obj.animation_data
    if not animation_data:
        continue

    action = animation_data.action
    if action is None:
        continue

    try:
        for layer in action.layers:
            for strip in layer.strips:
                if strip.type == "KEYFRAME":
                    for channelbag in strip.channelbags:
                        for fcurve in channelbag.fcurves:
                            for key in fcurve.keyframe_points:
                                key.interpolation = "BEZIER"
    except (AttributeError, TypeError, RuntimeError) as error:
        print(
            "Interpolation adjustment skipped for",
            obj.name,
            "because:",
            error
        )

# -------------------------------------------------------------------
# SAVE PROJECT AND RENDER
# -------------------------------------------------------------------
scene.camera = cam
scene.frame_set(1)

project_path = OUT / "humpycalculator_intro_project.blend"
bpy.ops.wm.save_as_mainfile(filepath=str(project_path.resolve()))

print("======================================")
print("HUMPY CALCULATOR INTRO AD")
print("Blender project saved:", project_path.resolve())
print("Active camera:", scene.camera.name if scene.camera else "MISSING")
print("Starting PNG frame rendering...")
print("Total frames:", END)
print("Output directory:", FRAMES.resolve())
print("======================================")

if scene.camera is None:
    raise RuntimeError("Cannot render: active scene camera is missing.")

bpy.ops.render.render(animation=True)

print("======================================")
print("BLENDER RENDER COMPLETED")
print("PNG frames saved successfully.")
print("======================================")
