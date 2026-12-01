# Backstab and Ambush

Backstab is in the module but untested against the game. Ambush isn't in the
module; the wiki's numbers for it are an estimate (250% × (weapon + 39 + 50), from
client data).

**Needs:** a log with a dagger (Black Menace: 31–58, speed 1.50) in the main hand: Backstab from
behind, Ambush from stealth, and a few Sinister Strikes for the dagger's
normalization (1.8, see 001).

So far: `WoWCombatLog-120126_112217.txt` has 2 Ambushes (rank 3, 350 and 373 before
armor) and 1 Backstab (146). Too few to fit, and that Backstab is rank 2 (2589),
while SimC uses the highest rank for the level (rank 5, 8721 at 43), so logcheck
skips it. Leveling players skip ranks they don't use, so the module needs a way to
use a lower rank (an action option like `backstab,rank=2`).
