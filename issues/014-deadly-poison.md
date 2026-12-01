# Deadly Poison

The module has only Instant Poison. Deadly Poison is the other damage poison, and
which one to put on which weapon is a rotation question.

Spell data for Deadly Poison II (38): the coat (2824) procs 30% of hits; the debuff
(2819) ticks 9 Nature every 3 s for 12 s and stacks to 5. Ranks III–V come at 46, 54
and 60. The coat has an unexplained dummy effect of 115, and Instant Poison hits 12%
above its spell data (open question 10), so the numbers need checking against a log.

**Needs:** a session with Deadly Poison on one weapon and Instant on the other, long
enough fights to stack it (elites or mobs at or above Betty's level).

**Then:** add it and a `rogue.*_hand_poison=deadly_poison_N` option, and check tick
damage, stacking and proc rate with logcheck.
