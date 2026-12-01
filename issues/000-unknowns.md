# Open questions

Everything we don't know yet about Forever's combat math, in one place. Docs and
other issues can say how sure they are, but each open question is listed here. When
one is answered, delete its line and put the answer where it belongs (module, wiki
or issue). Logs are in the wow-forever workspace's game folder, `_forever_/Logs/`.

| # | Question | Why it matters | What would settle it | Detail |
|---|---|---|---|---|
| 1 | Does the ×1.027-per-level damage bonus against higher-level targets apply below 60, and against lower-level targets? | Every fit on mobs not at Betty's level | Rupture or Garrote ticks on mobs 2–3 levels above and below, same session | `002-target-level-damage-factor.md` |
| 2 | Sinister Strike averages about 0.5% under SimC in the three biggest samples (n = 247, 264, 293; about 1 standard error each), though its range matches. White hits don't show it. Chance, or something SS-only? | Small, but it's the same sign every time | More SS hits; compare against mob level (question 1) | logcheck on the Nov 28–29 logs |
| 3 | What adds 0 or about 27 to the combat log's attack power field? Same talents, either value. | Reading attack power off the log | Compare sessions with and without it: buffs, gear, zone | wow-forever `addon-dev/wiki/combat-log.md` |
| 4 | In the buff-heavy Nov 29 evening session some bleed ticks come in under the setup's snapshot: Rupture 30 for SimC's 32 (3 points) and 17 for 25 (1 point), Garrote 70–72 for 72–73. Do bleeds lock in attack power when cast? Was the 1-point combo count misread? | Bleeds under changing buffs | A session with an attack power buff that drops while a bleed is ticking | `WoWCombatLog-112926_204413.txt` |
| 5 | A few white hits per log land 1–2 outside SimC's range for their setup. Attack power changing between log lines, or something else? | Noise in logcheck's white-hit checks | Look at the lines around them | logcheck output, "neither hand's range" |
| 6 | How much energy does a missed or dodged finisher, Garrote or Ambush cost? Their spells are flagged "Discount Power On Miss"; SimC charges 20%. | Energy budget | Energy before and after missed finishers and openers in a log | `sc_rogue.cpp` `MISSED_ATTACK_COST` |
| 7 | Backstab and Ambush rest on 1 and 2 logged hits (Dec 1). All three fall inside SimC's ranges, and the Ambushes rule out an unmultiplied flat bonus or the dagger's real speed, but the averages are untested. | Dagger builds | A dagger session with a dozen Ambush openers and Backstabs | `WoWCombatLog-120126_112217.txt` |
| 8 | Two-hander and ranged normalization (3.6, 3.0) come from the SimC Discord, not our logs. | Other classes only | Not ours to test | engine `weapon.hpp` |
| 9 | Crit, miss, dodge and glancing rates by level difference, and Remorseless Attacks' crit bonus. | Everything that isn't a damage roll | Rate checks in logcheck and a few hundred swings per mob level | `008-log-validation-script.md` |
| 10 | Instant Poison hits 12% harder than its spell data (rank 3: 36.5 average against 33), with no trend in attack power or mob level. Where does the 12% come from, and does it hold for other ranks? | Poison damage; the module hardcodes ×1.12 | Procs from another rank, or with a talent that changes poisons | `sc_rogue.cpp` `instant_poison_t` |
| 11 | Is Hack and Slash per weapon? The module gives each hit the bonus for the weapon that made it: an off-hand dagger's hits get the crit, not the sword's extra attack. Off-hand white crits ran 19.8% against 14.0% main hand with a dagger off hand, and 15.2% against 14.5% with an axe: suggestive, about 1.5 standard errors. | Mixed weapon setups | A few hundred more white swings with a dagger off hand | `sc_rogue.cpp` `trigger_hack_and_slash` |
