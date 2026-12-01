# logcheck

Checks the rogue module's damage against a WoW: Forever combat log.

```
python3 -I logcheck/logcheck.py \
  --log ".../_forever_/Logs/WoWCombatLog-120126_112217.txt" \
  --recorder ".../_forever_/WTF/Account/<ACCOUNT>/SavedVariables/CombatRecorder.lua" \
  --player Betty
```

Needs a built `build/simc`, an advanced combat log, and the CombatRecorder addon's
stat snapshots from the same session.

## What it does

1. Splits the player's hits by weapon setup, using the attack power field the log
   writes on the player's own lines (it changes with the main-hand weapon).
2. Finds a CombatRecorder snapshot taken while each setup was worn, and builds a SimC
   profile from it: level, talents, both weapons, attack power, the mobs' level, the
   spell ranks the log used (players skip training some), and Instant Poison if it
   procced.
3. Runs SimC once per Eviscerate combo-point count seen in the log, with real damage
   rolls (`average_range=0`).
4. For each ability, compares the log's damage before armor and crit (the
   `baseAmount` field) with SimC's non-crit hits, with SimC's armor reduction divided
   back out. It flags hits outside SimC's range, and an average more than 3 standard
   errors off.

White hits aren't marked main or off hand in the log, so they're sorted by which
hand's SimC range they fall in.

## Limits

- Damage only: no crit, dodge or proc rates yet, and no rotation or DPS comparison
  (play and the sim's priority list differ).
- A logged rank the module has no spell for is reported and skipped, and so is a
  finisher hit whose cast line (and so its combo points) the log doesn't show.
- Weapon type comes from `weapons.json`, keyed by item id; add new weapons from their
  tooltip. Speed comes from the snapshots, or from a `speed` entry there when no
  snapshot recorded one.
- Only abilities in `SIM_ACTIONS` are compared; everything else is listed as not in
  the module.
