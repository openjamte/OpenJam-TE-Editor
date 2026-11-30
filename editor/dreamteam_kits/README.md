# USA Dream Team kits (for the usa-dream-team-1992 mod)

1. `show.py BOS_LEGEND_HOME_CM` - exports the template kit from the mod's archive (PNG, local only).
2. `make_kits.py` - paints USA_HOME.png (white) and USA_AWAY.png (navy) from it: trim recoloured,
   CELTICS erased, USA lettered, the cloth's shading kept.
3. `install_kits.py` - writes them over MING_HOME/AWAY_JERSEY_CM (unused by any pack) in the mod's
   ge_player_big.ast and points the team-31 players' packs at them in its attribdb_big.ast.
   Both files are written new and swapped in, so the Legends mod's hard-linked copies are untouched;
   the .original backups are hard links.

The game art these work on stays on this machine; nothing here contains it.
