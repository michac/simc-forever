# Dual-wield miss chance

Dual-wielded white swings miss far more often in the logs than in SimC. Over six logs
(Nov 28 – Dec 1, Betty at 41–43, mobs 1–9 levels below her), both hands missed 18–20%
of swings at every level difference. SimC gives 2%: its 5% base miss minus Precision's
3%, with no dual-wield penalty (`attack_t::miss_chance` in `engine/action/attack.cpp`).
Specials get no penalty: Sinister Strike missed 2 times in about 1,000 (SimC: 2%).

White swings are about 40% of Betty's damage, so SimC lands roughly a fifth too many of
them, and her simulated DPS is too high.

Classic's rule is +19% miss on white swings while dual-wielding, specials unaffected.
That fits: 5 + 19 − 3 = 21%, against 18–20% measured. How the miss chance moves with
the level difference is a separate open question (number 9 in `000-unknowns.md`).

**Then:** add the penalty in core, for white swings of any class that dual-wields, and
rerun logcheck's rate checks (`logcheck/README.md`), which should then pass for white
misses.
