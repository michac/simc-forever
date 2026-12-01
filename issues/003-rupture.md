# Rupture

Not in the module yet.

Measured (rank 2, spell 8639, level 40–42): ticks every 2 s for 6 s + 2 s per combo
point. Each tick is base + per-point × CP + 0.03 × AP (24% of AP over a 5-point
Rupture). Ignores armor, can crit. Costs 25 energy.

**Then:** add it as a combo-point finisher with a periodic effect, following
Eviscerate in `engine/class_modules/sc_rogue.cpp`, and a test profile.
