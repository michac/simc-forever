# Open questions

Everything we don't know yet about Forever's combat math, in one place. Docs and
other issues can say how sure they are, but each open question is listed here. When
one is answered, delete its line and put the answer where it belongs (module, wiki
or issue). Logs are in the wow-forever workspace's game folder, `_forever_/Logs/`.

| # | Question | Why it matters | What would settle it | Detail |
|---|---|---|---|---|
| 1 | Does the ×1.027-per-level damage bonus against higher-level targets apply below 60, and against lower-level targets? | Every fit on mobs not at Betty's level | Rupture or Garrote ticks on mobs 2–3 levels above and below, same session | `002-target-level-damage-factor.md` |
| 2 | Sinister Strike averages about 1% under SimC in the three biggest samples (n = 247, 264, 293), though its range matches. White hits don't show it. Chance, or something SS-only? | Small, but it's systematic | More SS hits; compare against mob level (question 1) | logcheck on the Nov 28–29 logs |
| 3 | What adds 0 or about 27 to the combat log's attack power field? Same talents, either value. | Reading attack power off the log | Compare sessions with and without it: buffs, gear, zone | wow-forever `addon-dev/wiki/combat-log.md` |
| 4 | In the buff-heavy Nov 29 evening session some bleed ticks come in under the setup's snapshot: Rupture 30 for SimC's 32 (3 points) and 17 for 25 (1 point), Garrote 70–72 for 72–73. Do bleeds lock in attack power when cast? Was the 1-point combo count misread? | Bleeds under changing buffs | A session with an attack power buff that drops while a bleed is ticking | `WoWCombatLog-112926_204413.txt` |
| 5 | A few white hits per log land 1–2 outside SimC's range for their setup. Attack power changing between log lines, or something else? | Noise in logcheck's white-hit checks | Look at the lines around them | logcheck output, "neither hand's range" |
| 6 | Do missed or dodged finishers refund energy, and how much? SimC charges 20% on a miss. | Energy budget | Energy before and after missed finishers in a log | `sc_rogue.cpp` TODO in `rogue_action_t` |
| 7 | Ambush's formula. The wiki's 250% × (weapon + 39 + 50) is an estimate from client data. | Dagger openers | Ambushes with a dagger in the main hand | `006-backstab-ambush.md` |
| 8 | Two-hander and ranged normalization (3.6, 3.0) come from the SimC Discord, not our logs. | Other classes only | Not ours to test | engine `weapon.hpp` |
| 9 | Crit, miss, dodge and glancing rates by level difference, and Remorseless Attacks' crit bonus. | Everything that isn't a damage roll | Rate checks in logcheck and a few hundred swings per mob level | `008-log-validation-script.md`, `005-energy-and-combat-talents.md` |
