"""Give the Dream Team players models of their own, so the USA kit stops showing on other teams that
share their models (Jordan and Pippen on the Bulls teams).

The Dream Team rows used models other teams' players use too, and the kit is chosen per model. So:
  * each Dream Team player gets a model nobody on the roster uses (it has its own two uniform packs);
  * that model takes the original's meshes, head scale and id, and its packs take the original's
    head/body/shoes pictures with the USA kit as the jersey;
  * the reflection model (_r) gets the same meshes, where the spare has one;
  * the original models' packs go back to how they are in the untouched file (.original);
  * the Dream Team roster rows point at the new models.
Everything is written to new files and swapped in (os.replace), so hard links are never written through.
Run with --dry to only print the plan."""
import os, struct, sys
sys.path.insert(0, r"C:\Users\you\projects\nbajam-ofe-tools\editor")
import player_editor as pe

DRY = "--dry" in sys.argv
MOD = os.path.join(pe.GAME, "mods", "usa-dream-team-1992")
RU = os.path.join(MOD, "rend_roster_update_big.ast")
from bgfa import Archive
if not os.path.exists(RU + ".original"):
    os.link(RU, RU + ".original")
WORK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ru_work")
os.makedirs(WORK, exist_ok=True)
ATTRIB = os.path.join(WORK, "attribdb_ru.ast")
for src, dst in ((RU + ".original", ATTRIB + ".original"), (RU, ATTRIB)):
    _a = Archive(src)
    open(dst, "wb").write(_a.read(_a.entries[0]))
assert Archive(RU).entries[0]["name"] == "ATTRIBDB_BIG"
TEAM = 31

r = pe.Roster(MOD)
rows = [x for x in r.p.t.rows() if not r.p.get(x, "Deleted")]
key = lambda x, f: str(r.p.get(x, f)).strip().lower()
used = {key(x, "AttribKey") for x in rows} | {key(x, "ReflectionKey") for x in rows}
team_rows = [x for x in rows if r.p.get(x, "TeamId") == TEAM]

m = pe.Model(ATTRIB)
orig = pe.Model(ATTRIB + ".original")
m._index_collections()


def all_players(model):
    out = {}
    for _k, t, _s, off in model.v.exports:
        if t != pe.T_COLL:
            continue
        k, ck = struct.unpack_from(">II", model.v.vlt, off)
        if ck == pe.PLAYER_CLASS:
            lay = model.v.ptr.get(off + 0x1C)
            if lay is not None:
                out[model.v.n(k)] = lay
    return out


allp = all_players(m)
tpc_users, pack_users = {}, {}
for n, lay in allp.items():
    tpc_users.setdefault(pe.u32(m.data, lay + 4), []).append(n)
for n in allp:
    if not n.endswith("_r"):
        m.players.setdefault(n, allp[n])
for n in list(m.players):
    for pk, _ in m.packs(n):
        pack_users.setdefault(pk, set()).add(n)


def spare_ok(k):
    if k.startswith("#") or k.endswith("_r") or k in used or k + "_r" in used:
        return False
    if set(tpc_users[pe.u32(m.data, allp[k] + 4)]) - {k, k + "_r"}:
        return False
    ps = m.packs(k)
    return len(ps) == 2 and all(pack_users[p] == {k} for p, _ in ps)


spares = sorted((k for k in m.players if spare_ok(k)), key=lambda k: (k + "_r" not in allp, k))
plan = []
for x, spare in zip(team_rows, spares):
    plan.append((x, key(x, "AttribKey"), key(x, "ReflectionKey"), spare))
if len(plan) < len(team_rows):
    sys.exit("not enough spare models")

# fields copied from the original model: the 4 meshes (12..60), PlayerId, the unknown int, HeadScale
# (64..76). Kept: the pack collection ref (0..12) and the PlayerName pointer (60).
def copy_layout(src, dst):
    a, b = allp[src], allp[dst]
    m.data[b + 12:b + 60] = m.data[a + 12:a + 60]
    m.data[b + 64:b + 76] = m.data[a + 64:a + 76]


slots = ("Head", "Body", "Shoes", "Jersey")
for x, src, src_r, spare in plan:
    name = r.p.get(x, "LastName")
    # the original's packs, from the untouched file (so the Bulls' Jordan gets his own kit back)
    src_packs = orig.packs(src)
    home = [lay for _p, lay in src_packs if "away" not in orig.pack_get(lay, "Jersey").lower()]
    away = [lay for _p, lay in src_packs if "away" in orig.pack_get(lay, "Jersey").lower()]
    print("%-9s %-20s -> %-22s refl %s" % (name, src, spare, spare + "_r" if spare + "_r" in allp else src_r + " (kept)"))
    # 1. put the original model's packs back
    for (_p, lay), (_q, olay) in zip(m.packs(src), src_packs):
        for s in slots:
            v = orig.pack_get(olay, s)
            if v and m.pack_get(lay, s) != v:
                if not DRY:
                    m.pack_set(lay, s, v)
                print("    %s %s back to %s" % (src, s, v))
    # 2. the spare: meshes and packs of the original, USA kit
    copy_layout(src, spare)
    for _p, lay in m.packs(spare):
        is_away = "away" in m.pack_get(lay, "Jersey").lower()
        from_lay = (away if is_away else home) or home or away
        for s in slots[:3]:
            v = orig.pack_get(from_lay[0], s)
            if v:
                m.pack_set(lay, s, v)
        m.pack_set(lay, "Jersey", "ming_%s_jersey_cm" % ("away" if is_away else "home"))
    if spare + "_r" in allp and src_r in allp:
        copy_layout(src_r, spare + "_r")
    # 3. the roster row
    r.p.set(x, "AttribKey", spare)
    if spare + "_r" in allp:
        r.p.set(x, "ReflectionKey", spare + "_r")

if DRY:
    print("dry run: nothing written")
else:
    m.save()
    r.save()
    print("saved; attrib own file:", os.stat(ATTRIB).st_nlink == 1)
    # the roster update archive with its ATTRIBDB_BIG replaced
    outer = Archive(RU)
    outer.write(RU + ".new", {0: open(ATTRIB, "rb").read()})
    chk = Archive(RU + ".new")
    assert chk.read(chk.entries[0]) == open(ATTRIB, "rb").read()
    os.replace(RU + ".new", RU)
    print("roster update written; own file:", os.stat(RU).st_nlink == 1)
