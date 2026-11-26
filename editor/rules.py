"""Game rules: the <Float>/<Integer> settings in data/common/gamemode/*.xml.

Each setting has a default, a range (the options the in-game menu offers), and
editable/visible flags (whether the menu shows it). Edits are made in the XML
text itself so the rest of each file stays byte-for-byte the same.
"""
import collections
import glob
import os
import re
import shutil

def choices(rng):
    """The values a range string allows: '2,3,5', '0-10:1', '-50-50:1', or a mix."""
    out = set()
    for part in rng.split(","):
        part = part.strip()
        m = re.fullmatch(r"(-?[\d.]+)-(-?[\d.]+):([\d.]+)", part)
        if m:
            lo, hi, step = map(float, m.groups())
            v = lo
            while v <= hi + 1e-9 and step > 0:
                out.add(round(v, 4))
                v += step
        elif part:
            out.add(round(float(part), 4))
    return out


SETTING = re.compile(r'<(Float|Integer)\s+([^>]*?)/>')
ATTR = re.compile(r'(\w+)="([^"]*)"')

LABELS = {
    "GameClock_TimeLimit": "Quarter length (minutes)",
    "GameClock_PeriodLimit": "Number of quarters",
    "GameClock_PeriodsOfOvertime": "Overtime periods (-1 = unlimited)",
    "ShotClock_TimeLimit": "Shot clock (seconds, 0 = off)",
    "PlayerTurbo_MaxValue": "Turbo amount (-1 = unlimited)",
    "ScoringMechanic_2PtJumperPoints": "Points: 2-pt jumper",
    "ScoringMechanic_3PtJumperPoints": "Points: 3-pt jumper",
    "ScoringMechanic_LayupPoints": "Points: layup",
    "ScoringMechanic_ShortDunkPoints": "Points: short dunk",
    "ScoringMechanic_LongDunkPoints": "Points: long dunk",
    "ScoringMechanic_OverDunkPoints": "Points: dunk over a defender",
    "ScoringMechanic_ShortAlleyPoints": "Points: short alley-oop",
    "ScoringMechanic_LongAlleyPoints": "Points: long alley-oop",
    "ScoringMechanic_OverAlleyPoints": "Points: alley-oop over a defender",
    "ScoringMechanic_PutbackShot": "Points: putback",
    "ScoringMechanic_TauntShotExtraPoints": "Extra points for taunt shots",
    "ScoringMechanic_Goaltending": "Goaltending called (1/0)",
    "ScoringMechanic_MakeItTakeIt": "Make it, take it (1/0)",
    "ScoringMechanic_InboundAfterMadeBasket": "Inbound after a made basket (1/0)",
    "OnFire_BasketsToGoOnFire": "Baskets in a row to go on fire (-1 = never)",
    "OnFire_AlleyOopsToGoOnFire": "Alley-oops to put the team on fire",
    "OnFire_OnFireMaxiumBaskets": "Baskets you stay on fire for",
    "OnFire_TeamFireDuration": "Team fire duration",
    "HotSpot_BasketsToHotSpotUnlock": "Baskets to unlock hot spots",
    "SuperSpot_Disable": "Disable super spots (1/0)",
    "PlayerLogic_MiniMan": "Mini players (1/0)",
    "GameMode_IsJamSession": "Jam session mode (1/0)",
    "Audio_TrackSetting": "Music track setting",
    "Rendering_HudScene": "HUD layout",
    "Domination_PointsToWin": "Domination: points to win",
    "OnesAndTwos_PointsToWin": "21: points to win",
    "OnesAndTwos_PointsDifferenceToWin": "21: win by",
    "OnesAndTwos_PointsLostIncrement": "21: bust back to",
    "OnesAndTwos_ClearoutRequired": "21: clear-out required (1/0)",
    "OnesAndTwos_ClearScoreOnPutback": "21: putback clears score (1/0)",
}


def set_in_text(text, setting, attr, value):
    """text with setting's attr set to value (added if missing), or None if there is no such setting."""
    for m in SETTING.finditer(text):
        if 'type="%s"' % setting not in m.group(2):
            continue
        body = m.group(2)
        if re.search(r'\b%s="[^"]*"' % attr, body):
            new = re.sub(r'\b(%s)="[^"]*"' % attr, lambda mm: '%s="%s"' % (mm.group(1), value), body, count=1)
        else:
            new = body.rstrip() + ' %s="%s" ' % (attr, value)
        return text[:m.start(2)] + new + text[m.end(2):]
    return None


class Rules:
    def __init__(self, game_root):
        self.dir = os.path.join(game_root, "data", "common", "gamemode")
        self.files = {}  # name -> text
        for p in sorted(glob.glob(os.path.join(self.dir, "*.xml"))):
            with open(p, "rb") as f:
                self.files[os.path.basename(p)] = f.read().decode("utf-8")
        self.orig = dict(self.files)
        self.names = {}  # file -> friendly mode name
        idx = self.files.get("fgm_index.xml", "")
        for cfg, name in re.findall(r'config="([^"]+)" name="([^"]+)"', idx):
            self.names.setdefault(cfg + ".xml", name.replace("TXT_", "").replace("_", " ").title())

    def modes(self):
        return [f for f in self.files if f != "fgm_index.xml" and SETTING.search(self.files[f])]

    def settings(self, fname):
        out = collections.OrderedDict()
        for m in SETTING.finditer(self.files[fname]):
            a = dict(ATTR.findall(m.group(2)))
            a["_kind"] = m.group(1)
            out[a["type"]] = a
        return out

    def summary(self):
        """setting -> (most common default, most common range, files with it, files shown in menu)."""
        defaults, ranges, count, shown = (collections.defaultdict(collections.Counter) for _ in range(4))
        for f in self.modes():
            for t, a in self.settings(f).items():
                defaults[t][a.get("default")] += 1
                ranges[t][a.get("range")] += 1
                count[t][0] += 1
                if a.get("visible") == "true" and a.get("editable") == "true":
                    shown[t][0] += 1
        return {t: (defaults[t].most_common(1)[0][0], ranges[t].most_common(1)[0][0], count[t][0], shown[t][0])
                for t in defaults}

    def check(self, fname, setting, attr, value):
        """Why value can't go in, or None. A default must be one of the setting's choices:
        the game drops one that isn't (a 1-minute quarter in a mode offering 2, 3 or 5
        minutes played with no clock at all)."""
        a = self.settings(fname).get(setting)
        if a is None:
            return None
        default = value if attr == "default" else a.get("default")
        rng = value if attr == "range" else a.get("range")
        if attr not in ("default", "range") or not rng or default is None:
            return None
        try:
            ok = round(float(default), 4) in choices(rng)
        except ValueError:
            return None
        if ok:
            return None
        return "%s: %s isn't one of the choices %s" % (fname, default, rng)

    def set(self, fname, setting, attr, value):
        why = self.check(fname, setting, attr, value)
        if why:
            raise ValueError(why)
        new = set_in_text(self.files[fname], setting, attr, value)
        if new is None or new == self.files[fname]:
            return False
        self.files[fname] = new
        return True

    def set_all(self, setting, attr, value):
        """Every mode that has the setting and allows the value. Modes that don't allow it
        are left alone and listed in self.skipped."""
        self.skipped = [f for f in self.modes() if self.check(f, setting, attr, value)]
        return sum(self.set(f, setting, attr, value) for f in self.modes() if f not in self.skipped)

    def show_in_menu(self, fname, setting, on=True):
        v = "true" if on else "false"
        a = self.set(fname, setting, "visible", v)
        b = self.set(fname, setting, "editable", v)
        return a or b

    def dirty(self):
        return self.files != self.orig

    def save(self):
        backup = self.dir + ".original"
        if not os.path.exists(backup):
            shutil.copytree(self.dir, backup)
        for f, text in self.files.items():
            if text != self.orig[f]:
                tmp = os.path.join(self.dir, f + ".new")
                with open(tmp, "wb") as fh:
                    fh.write(text.encode("utf-8"))
                os.replace(tmp, os.path.join(self.dir, f))
        self.orig = dict(self.files)

    def restore(self):
        backup = self.dir + ".original"
        if os.path.exists(backup):
            for p in glob.glob(os.path.join(backup, "*")):
                shutil.copy2(p, os.path.join(self.dir, os.path.basename(p)))
