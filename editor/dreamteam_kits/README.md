# USA Dream Team kits (for the usa-dream-team-1992 mod)

1. `show.py BOS_LEGEND_HOME_CM` - exports the template kit from the mod's archive (PNG, local only).
2. `make_kits.py` - paints USA_HOME.png (white) and USA_AWAY.png (navy) from it: trim recoloured,
   CELTICS erased, USA lettered, the cloth's shading kept.
3. `install_kits.py` - writes them over MING_HOME/AWAY_JERSEY_CM (unused by any pack) in the mod's
   ge_player_big.ast and points the team-31 players' packs at them in its attribdb_big.ast.
   Both files are written new and swapped in, so the Legends mod's hard-linked copies are untouched;
   the .original backups are hard links.

The game art these work on stays on this machine; nothing here contains it.

## Team name and logo

The game draws a team's logo and name plates from the art set its `RenderAssetID` picks (render 1 =
Boston's, 14 = Miami's, ...), not from the database's City/Name. The progress saves keep their own
copy of the team table and the game reads theirs: the save still had team 31 as "Miami Heat".

4. `make_team_art.py GE_HUD_BIG OUTDIR` - paints Dream Team art the size of a spare set (SSX, render
   39, unused in this mod): the scoreboard "USA" plate, the small "USA" logo, "USA WINS!" and the
   intro's stars-and-stripes LED panel with "DREAM TEAM".
5. `install_team_art.py GAME_ROOT OUTDIR` - writes them into the mod's ge_hud_big.ast (new file;
   the original kept as a hard link) and sets team 31's RenderAssetID to 39 in the mod's database and
   its progress saves.

Arena (Environment 14) and announcer line (SpeechID 14) are still Miami's.
