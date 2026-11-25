"""Build ant/out/dunk_clips.json from all_values.tsv: per dunk/layup/alley clip, the file
offsets of its playback speed (ClipControllerAsset.FPSScale) and, for intercept
controllers, its vertical/horizontal warp curves and scalar warp settings."""
import collections
import json
import os
import re

import sys as _sys, os as _os  # noqa: E402
_sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '..', '..'))
import paths  # noqa: E402
OUT = paths.ANT_OUT
clips = collections.defaultdict(lambda: {"fps": [], "vcurve": [], "hcurve": [], "scalars": {}})
want_scalars = {"VerticalNormExtent", "AquireTargetDuration", "VerticalWarpCurveStart", "VerticalWarpCurveDuration",
                "HorizontalWarpCurveStart", "HorizontalWarpCurveDuration"}
pat = re.compile(r"^(seq_|int_|multi_)?(dunk|alley|layup)_")
with open(os.path.join(OUT, "all_values.tsv"), encoding="utf-8") as f:
    hdr = f.readline().rstrip("\n").split("\t")
    for line in f:
        r = line.rstrip("\n").split("\t")
        if len(r) != len(hdr):
            continue
        typ, asset, field, kind, off = r[0], r[1], r[3], r[4], r[5]
        if not pat.match(asset) or kind != "f32":
            continue
        base = re.sub(r"^(int_|multi_)", "", asset)
        if typ == "ClipControllerAsset" and field == "FPSScale":
            clips[base]["fps"].append(int(off, 16))
        elif typ == "InterceptControllerAsset":
            if field.startswith("VerticalWarpCurve["):
                clips[base]["vcurve"].append(int(off, 16))
            elif field.startswith("HorizontalWarpCurve["):
                clips[base]["hcurve"].append(int(off, 16))
            elif field in want_scalars:
                clips[base]["scalars"][field] = int(off, 16)
json.dump(clips, open(os.path.join(OUT, "dunk_clips.json"), "w"), indent=0, sort_keys=True)
print(len(clips), "clips;", sum(1 for c in clips.values() if c["fps"]), "with speed;",
      sum(1 for c in clips.values() if c["vcurve"]), "with height curve")
