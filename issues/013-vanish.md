# Vanish

The module has stealth only at the start of a fight. Vanish (1856, rank 2 at 42:
5 min cooldown, no cost) would let a long fight open a second time: wait until energy
is full, Vanish, then Cheap Shot, Garrote or Ambush.

Vanish does give Poised. Poised triggers on entering combat while at full energy and
out of combat (1328825), and in `WoWCombatLog-120126_152815.txt` at 15:38:53 Betty
vanished mid-fight at 100/100 energy: Poised was applied 0.5 s later, and the Garrote
that followed cost about 30 (energy 100 before it, 81 a second later), which is 50 less
Poised's 20. One sample; whether it also works below full energy is untested.

**Then:** add Vanish (back into stealth, Poised when at full energy) and an example
long-fight line in `rogue-43.simc`.
