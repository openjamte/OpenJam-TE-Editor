"""all_values.tsv -> ant/out/values.sqlite (numeric fields only) for fast browsing in the editor."""
import os
import sqlite3

import sys as _sys, os as _os  # noqa: E402
_sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '..', '..'))
import paths  # noqa: E402
OUT = paths.ANT_OUT
KINDS = {"f32", "s32", "u32", "s16", "u16", "s8", "u8", "bool"}
db_path = os.path.join(OUT, "values.sqlite")
if os.path.exists(db_path):
    os.remove(db_path)
con = sqlite3.connect(db_path)
con.execute("create table v (type text, asset text, asset_off integer, field text, kind text, off integer)")
rows = []
with open(os.path.join(OUT, "all_values.tsv"), encoding="utf-8") as f:
    hdr = f.readline().rstrip("\n").split("\t")
    for line in f:
        r = line.rstrip("\n").split("\t")
        if len(r) == len(hdr) and r[4] in KINDS:
            rows.append((r[0], r[1], int(r[2], 16), r[3], r[4], int(r[5], 16)))
con.executemany("insert into v values (?,?,?,?,?,?)", rows)
con.execute("create table assets as select type, asset, asset_off, count(*) as n from v group by asset_off")
con.execute("create index v_asset on v(asset_off)")
con.commit()
print(len(rows), "values,", con.execute("select count(*) from assets").fetchone()[0], "assets")
