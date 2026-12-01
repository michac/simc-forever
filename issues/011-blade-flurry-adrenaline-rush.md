# Blade Flurry and Adrenaline Rush

Betty's two Combat cooldowns aren't in the module. Both are talents she has.

- **Blade Flurry** (13877): 25 energy, 15 s, 2 min cooldown. +20% melee attack speed
  (aura 319), and each melee hit also strikes a second nearby enemy. In the log the
  copies are SPELL_DAMAGE events named "Blade Flurry": 80 in the Dec 1 afternoon log,
  6–10% of her damage across the two Dec 1 sessions. With one target only the speed
  counts. The copies need a second target (`desired_targets=2`).
- **Adrenaline Rush** (13750): no cost, 15 s, 5 min cooldown, +100% energy regeneration
  (aura 110). Used about twice per session.

**Then:** add both to `rogue-43.simc`'s rotation, and have logcheck compare Blade
Flurry's copies with the hits they copy.
