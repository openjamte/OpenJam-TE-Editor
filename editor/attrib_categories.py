"""Plain categories and hand-picked values for ATTRIBDB (the 'Graphics & Models' tab)."""
import re

# (category, class names) - checked first
BY_CLASS = [
    ("Fire meter", {"#12bedc0f"}),
    ("Player models", {"ge_gen3player"}),
    ("Team & player colours", {"render_recolouring"}),
    ("Lighting & screen effects", {"fx_variables", "postfx", "#7ee4e7dd", "render_materials", "ge_gen3shadow",
                                   "#b3c0f0f7", "#9b63639a"}),
    ("Scoreboard & HUD", {"ge_gen3hud", "ge_gen3hudscene", "ge_gen3overlay", "ge_gen3playerhud", "#9a4c022d",
                          "#2585339c", "#7b84696e"}),
    ("Uniforms & player textures", {"ge_gen3texturepack", "ge_gen3playertexturepackcollection", "#31dfcabb"}),
    ("Balls", {"ge_gen3ball"}),
    ("Courts & arenas", {"ge_gen3environment", "#16ea7265", "#abd3d6b9", "#f4ab6218"}),
    ("Online", {"online"}),
]
# (category, entry-name pattern) - checked next
BY_NAME = [
    ("Crowd", r"crowd|cheerlead|mascot|fingers|cameraman"),
    ("Scoreboard & HUD", r"score|\bnum_|turbo_bar|hud|shotclock|great_shot|quarter|bsmash|overlay"),
    ("Balls", r"_ball|ball_"),
    ("Courts & arenas", r"court|\btour_|\bstan_|dorna|powerring|vip_lights|sideline|rafter|venue|arena|stadium|"
                        r"backboard|\bnet\b|floor|roswell"),
    ("Uniforms & player textures", r"jersey|shoes|_head|body|_cm\b|uniform|rim_mask|headband"),
    ("Lighting & screen effects", r"shadow|light|reflect|glow"),
]
# (category, class names) - fallback
FALLBACK = [
    ("Meshes & geometry", {"ge_mesh", "ge_geometry", "#d5f0a2b0", "#c5c7ac60", "#6c00cb1f"}),
    ("Materials & textures", {"ge_material", "ge_texture"}),
]
CATEGORIES = ([c for c, _ in BY_CLASS] + ["Crowd"] + ["Meshes & geometry", "Materials & textures", "Other"])
CATEGORIES = list(dict.fromkeys(CATEGORIES))
_name = [(c, re.compile(p, re.I)) for c, p in BY_NAME]


def category(class_name, entry_name):
    for c, classes in BY_CLASS:
        if class_name in classes:
            return c
    for c, p in _name:
        if entry_name and p.search(entry_name):
            return c
    for c, classes in FALLBACK:
        if class_name in classes:
            return c
    if entry_name and entry_name.endswith("_mat"):
        return "Materials & textures"
    return "Other"


# (group, label, class, entry, field, note). Resolved by name when shown; missing ones are skipped.
PICKS = [
    ("Lighting", "Stadium exposure (brightness)", "fx_variables", "stadium", "exposure", "full-court arenas"),
    ("Lighting", "Stadium floor reflections", "fx_variables", "stadium", "reflection_weight", "0 = no shine"),
    ("Lighting", "Stadium shadow strength", "fx_variables", "stadium", "shadow_weight", ""),
    ("Lighting", "Half-court exposure", "fx_variables", "halfstadium", "exposure", "half-court venues"),
    ("Lighting", "Half-court floor reflections", "fx_variables", "halfstadium", "reflection_weight", ""),
    ("Lighting", "Half-court shadow strength", "fx_variables", "halfstadium", "shadow_weight", ""),
    ("Screen effects", "Colour grading amount", "postfx", "default", "colourlookup_blend", "0 = no colour grade"),
    ("Screen effects", "Vignette colour (R, G, B, A)", "postfx", "default", "vignette_colour", "darkened screen edges"),
    ("Screen effects", "Vignette edges", "postfx", "default", "vignette_fadeoffbounds", ""),
    ("Screen effects", "Depth-of-field sharpness", "postfx", "default", "dof_sharp_threshold", ""),
    ("Fire meter", "Block (doer, victim)", "#12bedc0f", "#49718da2", "Block", "points towards catching fire"),
    ("Fire meter", "Steal (doer, victim)", "#12bedc0f", "#49718da2", "Steal", ""),
    ("Fire meter", "Shove (doer, victim)", "#12bedc0f", "#49718da2", "Shove", ""),
    ("Fire meter", "Interception (doer, victim)", "#12bedc0f", "#49718da2", "Interception", ""),
    ("Fire meter", "Backboard smash (doer, victim)", "#12bedc0f", "#49718da2", "BackboardSmash", ""),
    ("Fire meter", "Ankle-breaker (doer, victim)", "#12bedc0f", "#49718da2", "Anklebreaker", ""),
    ("Fire meter", "Spin (doer, victim)", "#12bedc0f", "#49718da2", "Spin", ""),
    ("Fire meter", "Clear-out (doer, victim)", "#12bedc0f", "#49718da2", "ClearOut", ""),
    ("Fire meter", "Constant (unknown, 500)", "#12bedc0f", "constants", "#605a608d", "possibly the fire threshold"),
    ("Fire meter", "Constant (unknown, 0.9)", "#12bedc0f", "constants", "#bad883ea", "possibly decay"),
    ("Team colours", "Team accessory tint (R, G, B, A)", "render_recolouring", "team", "#cc4cba7b",
     "default for all teams; unconfirmed"),
    ("Team colours", "Team colour 2", "render_recolouring", "team", "#3a080530", ""),
    ("Team colours", "Team colour 3", "render_recolouring", "team", "#86f29e52", ""),
    ("Team colours", "Player accessory tint", "render_recolouring", "player", "#cc4cba7b", ""),
]
