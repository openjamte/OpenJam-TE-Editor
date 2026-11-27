"""Hand-picked ANT values worth experimenting with: (group, label, file offset, kind, note).

Offsets are positions in data/xenon/anim/bounce.cba (identical in the base game and the
Legends mod). The stock value is read from bounce.cba.original when shown, so it is never
hard-coded here. Notes say what the value seems to do; most are untested in game.
"""

PICKS = [
    # --- players & movement -------------------------------------------------
    ("Players & movement", "Player size (everyone)", 0x2AAE4C, "f32", "stat_PlayerScale. 1 = normal; try 1.5 giants or 0.6 tiny"),
    ("Players & movement", "Run speed", 0x2ABE70, "f32", "LocoTuner MaxRunSpeed"),
    ("Players & movement", "Turbo run speed", 0x2ABE74, "f32", "LocoTuner MaxRunSpeedTurbo"),
    ("Players & movement", "Slowest run speed", 0x2ABE68, "f32", "LocoTuner MinRunSpeed"),
    ("Players & movement", "Slowest turbo speed", 0x2ABE6C, "f32", "LocoTuner MinRunSpeedTurbo"),
    ("Players & movement", "Backpedal speed", 0x2ABE64, "f32", "LocoTuner BackpedalSpeedMod"),
    ("Players & movement", "Slow-down time", 0x1A00C, "f32", "PlayerLogic DecelerationDuration"),
    # --- turbo ---------------------------------------------------------------
    ("Turbo", "Turbo tank size", 0x2AA978, "f32", "stat_PlayerTurbo"),
    ("Turbo", "Turbo drain (player)", 0x191D4, "f32", "0 = turbo never runs out"),
    ("Turbo", "Turbo refill (player)", 0x191D0, "f32", "higher = refills faster"),
    ("Turbo", "Turbo drain (team turbo modes)", 0x293B8, "f32", ""),
    ("Turbo", "Turbo refill (team turbo modes)", 0x293B4, "f32", ""),
    ("Turbo", "Turbo needed to shove", 0x2AA8D0, "f32", "0 = shove any time"),
    ("Turbo", "Turbo needed for ankle-breaker", 0x2AA74C, "f32", ""),
    ("Turbo", "Turbo needed to throw elbows", 0x2AAD30, "f32", ""),
    ("Turbo", "Turbo needed for turbo pass", 0x2AA5B8, "f32", ""),
    ("Turbo", "Turbo needed to turbo-run", 0x2AABAC, "f32", ""),
    # --- defence & moves -----------------------------------------------------
    ("Defence & moves", "Block reach", 0x19FF4, "f32", "PlayerLogic BlockDistance"),
    ("Defence & moves", "Steal reach", 0x19FF8, "f32", "PlayerLogic StealDistance"),
    ("Defence & moves", "Shove reach", 0x19FFC, "f32", "try 30 for long-range shoves"),
    ("Defence & moves", "Spin move distance", 0x1A000, "f32", ""),
    ("Defence & moves", "Pump-fake distance", 0x1A004, "f32", ""),
    ("Defence & moves", "Ankle-breaker distance", 0x1A008, "f32", ""),
    # --- dunks ---------------------------------------------------------------
    ("Dunks", "Max dunk distance", 0x2AC30C, "f32", "PlayerModuleData; try 40 for full-court dunks"),
    ("Dunks", "Dunk release delay", 0x2AC308, "f32", ""),
    ("Dunks", "Under-the-basket dunk range", 0x2A6654, "f32", "DunkTuner"),
    ("Dunks", "Long dunk range", 0x2A665C, "f32", "DunkTuner out-of-range max"),
    ("Dunks", "Over-the-top dunk range", 0x2A6668, "f32", "DunkTuner"),
    ("Dunks", "Minimum dunk rating to dunk", 0x2A666C, "f32", "0 = anyone can dunk"),
    ("Dunks", "Max angle to basket (radians)", 0x2A6670, "f32", "1.57 = 90 degrees; 3.14 = dunk facing away"),
    # --- shooting -------------------------------------------------------------
    ("Shooting", "Worst shot chance", 0x2AE210, "f32", "ShotTuner Classic MinSuccess; 1 = every shot goes in"),
    ("Shooting", "Best shot chance", 0x2AE214, "f32", "ShotTuner Classic MaxSuccess; 0 = nothing goes in"),
    ("Shooting", "On-fire shooting bonus", 0x19984, "f32", "On Fire Rule"),
    ("Shooting", "Hot spot bonus (inner)", 0x1BEE4, "f32", ""),
    ("Shooting", "Hot spot bonus (outer)", 0x1BEE8, "f32", ""),
    ("Shooting", "Clutch bonus", 0x1C260, "f32", "Clutch Rule"),
    ("Shooting", "Goaltending arc (classic)", 0x1ABC4, "f32", "how high on its arc a shot can be blocked"),
    # --- ball & physics -------------------------------------------------------
    ("Ball & physics", "Ball bounciness", 0x2D2C2C, "f32", "BallVolume restitution; try 1.2"),
    ("Ball & physics", "Floor bounciness", 0x2D26E0, "f32", "try 0.2 for a dead floor"),
    ("Ball & physics", "Backboard bounciness", 0x2DCD7C, "f32", ""),
    ("Ball & physics", "Player body bounciness", 0x2DBAE4, "f32", ""),
    # --- comeback assist (rubber banding) -------------------------------------
    # ShotTuner - Classic's PointDiffFunctions curve: score gap -10..+10 -> a shot-chance change
    # between these two ends (no change within 3 points, the full amount at 10). 0 and 0 = off.
    ("Comeback assist", "Shot bonus when trailing by 10+", 0x2C5564, "f32", "0.1 = +10% (stock). 0 = off; 0.3 = strong"),
    ("Comeback assist", "Shot change when leading by 10+", 0x2C5560, "f32", "-0.1 = -10% (stock). 0 = off; -0.3 = strong"),
    ("Comeback assist", "CPU adaptive AI (Classic)", 0x18E48, "bool", "255 = on (stock), 0 = off"),
    ("Comeback assist", "CPU adaptive AI (Passive)", 0x1EC6C, "bool", "255 = on (stock), 0 = off"),
    ("Comeback assist", "CPU adaptive AI (Domination)", 0x2D44C, "bool", "255 = on (stock), 0 = off"),
    ("Ball & physics", "Ball radius (half court)", 0x4AB58, "f32", "TuneableCourtData; collision size only, not the look"),
    ("Ball & physics", "Ball radius (full court)", 0x2A7B40, "f32", "TuneableCourtData; collision size only, not the look"),
    # --- power-ups -------------------------------------------------------------
    ("Power-ups", "Shrink power-up size", 0x2BD2B4, "f32", "0.35 = shrinks to about a third"),
    ("Power-ups", "Shrink power-up dribble bonus", 0x2BCFCC, "f32", ""),
    ("Power-ups", "Power power-up growth", 0x2BC088, "f32", "1.1 = 10% bigger; try 2"),
    ("Power-ups", "Power power-up strength", 0x2BC6BC, "f32", ""),
    ("Power-ups", "Quickness power-up speed", 0x2BB90C, "f32", "2 = double speed"),
    ("Power-ups", "One-Shot On Fire baskets", 0x2CD028, "f32", "baskets needed to catch fire with it"),
    ("Power-ups", "Fire Killer strength", 0x2B67CC, "f32", "puts out the other team's fire"),
    # --- bosses -----------------------------------------------------------------
    ("Boss battles", "Shaq's power growth", 0x2CB12C, "f32", "PowerShaq scale"),
    ("Boss battles", "Shaq's power strength", 0x2CAFB8, "f32", ""),
    ("Boss battles", "Wade's quickness speed", 0x2CD6F0, "f32", ""),
    ("Boss battles", "Ming's intro growth", 0x769C9C, "f32", "how much Yao grows in his intro"),
    ("Boss battles", "ShrinkMing size change", 0x2CDC68, "f32", "negative = shrinks"),
    ("Boss battles", "Kobe speed boost", 0x2B5250, "f32", "each Kobe power-up adds 0.1"),
    ("Boss battles", "Kobe dunk boost", 0x2B595C, "f32", ""),
    ("Boss battles", "Kobe 3-pt boost", 0x2B5530, "f32", ""),
]
