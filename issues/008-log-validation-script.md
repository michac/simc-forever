# Check SimC against combat logs

Proposal, not started. A script that:

1. Turns a combat log plus CombatRecorder's stat snapshots into one row per hit:
   ability, rank, attack power, combo points, crit or not, damage before armor.
2. Runs SimC with Betty's profile at each attack power level with no target armor,
   and reads each ability's min, max and average hit from the JSON report.
3. Reports every hit outside SimC's range, and each rate (crit, dodge, procs) with
   its margin of error.

Bleed ticks should match exactly; weapon hits and Eviscerate must fall within range.
It can't check the rotation or damage share; play and the sim's priority list differ.

Worth building once there's a log from the in-game checklist to run it on.
