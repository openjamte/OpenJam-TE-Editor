"""Sort ANT assets into plain categories, by name keywords first and asset type second."""
import re

# Checked in order; the first match wins.
BY_NAME = [
    ("Boss battles", r"boss|kobe|shaq|malone|wade|\bming|magic|drj|\bbird\b|\bpaul\b|bossjames|intro nis|king_james|mamba"),
    ("Power-ups & special effects", r"power up|power down|powerup|achievement:|spawner|power ups|shrink|growth|rubber|3xscore"),
    ("Tutorial", r"tutorial"),
    ("On fire & hot spots", r"onfire|on fire|fire\b|fire |hotspot|superspot|super spot|meteor"),
    ("Game modes, rules & scoring", r"scoring|mechanic|\brule|config_|clock|inbound|jumpball|domination|smash|\b21\b|"
                                    r"ones?and?twos|overtime|quarter"),
    ("AI", r"realai|\bai\b|ai module|aimode|strategy|drone|zone"),
    ("Dunks, layups & alley-oops", r"dunk|alley|layup|oop\b"),
    ("Shooting", r"shot|shoot|jumper|3pt|2pt|fadeaway|perfectrelease|release|heave"),
    ("Rebounds, passing & catching", r"\breb_|rebound|\bpass|pass_|passto|passtarget|\brec_|receiv|catch|tipoff|tip off|tipin"),
    ("Defense: blocks, steals, shoves", r"block|steal|shove|swat|elbow|goaltend|knockdown|react"),
    ("Dribbling & ball-handling moves", r"dribble|spin|crossover|ankle|jab|protect|triplethreat|pumpfake|fake"),
    ("Movement & turbo", r"loco|turbo|\brun|speed|mg_|offball|steering|accel|backpedal|deceleration|movement"),
    ("Ball, rim & physics", r"\bball|phy_|backboard|\brim|stanchion|floor|net\b|bounce|scenepart"),
    ("Camera & presentation", r"camera|\bnis\b|nis_|victory|celebrat|rumble|taunt"),
    ("Audio & commentary", r"audio|sfx|speech|sound|announcer"),
    ("Controls", r"gamepad|\bgp_|input|button|trigger"),
    ("Visual effects & jersey", r"vfx|jersey|blendshape|flash|glow"),
]
BY_TYPE = [
    ("Animation blending & timing", r"blend|bezier|branch|subtrack|clipinit|initparams|movegroup|stateflow|syncpoint|mirror|"
                                    r"looping|interceptpoint|savepos|saveperfect|savefuture|bonemarker|layout|sequence|"
                                    r"actorcontroller|clipcontroller|chooser"),
    ("Game logic & state", r"gamestate|relay|expression|comparison|query|commonmeasures|^boolasset|^integerasset|"
                           r"^floatasset|enumeration|effecttag|signal"),
    ("Controls", r"gamepad"),
    ("Power-ups & special effects", r"effect"),
    ("Game modes, rules & scoring", r"rule|mechanic|config"),
]
CATEGORIES = [c for c, _ in BY_NAME] + ["Animation blending & timing", "Game logic & state", "Other"]
_name = [(c, re.compile(p, re.I)) for c, p in BY_NAME]
_type = [(c, re.compile(p, re.I)) for c, p in BY_TYPE]


def category(typ, name):
    for c, p in _name:
        if name and p.search(name):
            return c
    for c, p in _type:
        if p.search(typ):
            return c
    return "Other"
