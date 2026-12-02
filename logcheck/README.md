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
   profile from it: level, talents, both weapons, attack power, agility (for crit), the
   mobs' level, the spell ranks the log used (players skip training some), and Instant
   Poison if it procced. It prints the character sheet's crit beside SimC's.
3. Runs SimC once per Eviscerate combo-point count seen in the log, with real damage
   rolls (`average_range=0`).
4. For each ability, compares the log's damage before armor and crit (the
   `baseAmount` field) with SimC's non-crit hits, with SimC's armor reduction divided
   back out. It flags hits outside SimC's range, and an average more than 3 standard
   errors off.

5. Compares rates, with the log's 95% interval, and flags those more than 3 standard
   errors from SimC's:
   - the hit table (miss, dodge, glancing, crit) of white swings by hand and of each
     special, separately for each mob level with at least 50 attacks, since it depends
     on the level difference. A special's crit is a share of its landed hits: it rolls
     crit only after it lands.
   - Instant Poison and Hack and Slash procs per landed weapon hit that can proc them,
     over all mob levels.

White hits aren't marked main or off hand in the log, so they're sorted by which
hand's SimC range they fall in; a glancing or critical hit's logged base is the plain
hit's, so they sort the same way. Misses carry their hand. A mob's level comes from
the lines that describe it (spell damage and `SWING_DAMAGE_LANDED`).

## Limits

- No rotation or DPS comparison (play and the sim's priority list differ).
- Parries and blocks are listed but not compared: SimC attacks from behind, and play
  doesn't. They don't change the other rates, which sit in their own parts of the table.
- The profile poisons both hands with the most-procced rank, so poison procs are per
  landed hit of either hand, over the whole setup: a poison that ran out partway reads
  low.
- A setup is one value of the logged attack power field, which most buffs don't move
  (strength ran 67–105 in one setup on 2026-12-02: a group member's buffs, a mob's
  debuff). Hits under more or less attack power than the chosen snapshot land 1–2
  outside SimC's range, or nudge an average past 3 standard errors.
- A logged rank the module has no spell for is reported and skipped, and so is a
  finisher hit whose cast line (and so its combo points) the log doesn't show.
- Weapon type comes from `weapons.json`, keyed by item id; add new weapons from their
  tooltip. Speed comes from the snapshots, or from a `speed` entry there when no
  snapshot recorded one.
- Only abilities in `SIM_ACTIONS` are compared; everything else is listed as not in
  the module.
