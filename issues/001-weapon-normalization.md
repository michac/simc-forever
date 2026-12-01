# Forever's weapon normalization speeds

Forever normalizes weapon damage at 2.6 for one-handers and 1.8 for daggers, not
Classic's 2.4 and 1.7. A SimC Discord thread (2026-11-17) gives these, plus 3.6 for
two-handers and 3.0 for ranged.

Our logs agree for one-handers and daggers:

- **Sinister Strike** (rank 6, spell 8621) is (weapon + 2.6 × AP / 14 + 33) × 1.15
  (Aggression), with the spell data's 33. Level 43, Dreadfrost Saber (46–86, speed
  2.40), 339 AP: predicted 163–209, average 186; 33 hits landed 163–205, average 187.
  At 2.4 the top of the range would be 204, and two hits were 205.
- **The combat log's attack power field** is AP + 14 × main-hand average damage /
  normalization speed + a small level-dependent amount. With 2.6 and 1.8 that amount
  came out the same (28) for the Saber and for a dagger (Black Menace, 31–58).
  With 2.4 and 1.7 it would be −2 and +8.

Log: `WoWCombatLog-120126_112217.txt` in the wow-forever workspace.

**Then:** change `weapon_t::get_normalized_speed()` in `engine/player/weapon.hpp`,
which still returns Classic's 1.7 / 2.4 / 3.3 / 2.8. It's core code, so it changes
every class's normalized attacks. Two-hander and ranged values are the thread's, not ours.
