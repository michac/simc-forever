#!/usr/bin/env python3
"""Check SimC's per-ability damage against a WoW: Forever combat log.

For each weapon setup seen in the log, builds a SimC profile from CombatRecorder's
stat snapshot for that setup, runs SimC, and compares the range and average of each
ability's damage before armor with what the log recorded.

    python3 -I logcheck/logcheck.py --log WoWCombatLog-....txt \\
        --recorder .../SavedVariables/CombatRecorder.lua --player Betty

See logcheck/README.md.
"""

import argparse
import bisect
import collections
import csv
import datetime as dt
import itertools
import json
import math
import pathlib
import re
import subprocess
import tempfile

HERE = pathlib.Path(__file__).resolve().parent

# Log abilities SimC has an action for: log spell name -> SimC action name.
SIM_ACTIONS = {
    "Sinister Strike": "sinister_strike",
    "Eviscerate": "eviscerate",
    "Backstab": "backstab",
    "Rupture": "rupture",
    "Garrote": "garrote",
    "Shank": "shank",
    "Ambush": "ambush",
}
# Poisons are weapon options, not actions: log name -> rank.
POISONS = {"Instant Poison": 1, "Instant Poison II": 2, "Instant Poison III": 3,
           "Instant Poison IV": 4, "Instant Poison V": 5, "Instant Poison VI": 6}
SIM_ACTIONS.update({name: "instant_poison" for name in POISONS})
NOT_PHYSICAL = {"instant_poison"}  # no armor to divide out
FINISHERS = {"Eviscerate", "Rupture"}
# Weapon strikes (they can proc poisons and Hack and Slash) and the hand each uses: log names,
# then SimC actions (the ones with a weapon-damage effect). Riposte isn't in the module, but it's
# a weapon strike in game, so its landed hits count as proc chances in the log.
WEAPON_STRIKES = {"Sinister Strike": "main_hand", "Backstab": "main_hand", "Ambush": "main_hand",
                  "Riposte": "main_hand", "Shank": "off_hand"}
SIM_WEAPON_ACTIONS = {"main_hand": "main_hand", "hack_and_slash": "main_hand", "off_hand": "off_hand",
                      "sinister_strike": "main_hand", "backstab": "main_hand", "ambush": "main_hand",
                      "shank": "off_hand"}
# Specials whose hit table is checked: the ones that land with a damage line (bleeds don't).
RATE_SPECIALS = ["Sinister Strike", "Backstab", "Ambush", "Shank", "Eviscerate"]
LANDED = ("hit", "crit", "glance")
MIN_RATE_ATTACKS = 50     # attacks on mobs of one level before their rates are compared
MIN_RATE_ROW = 20         # and of one kind (white swings of a hand, or one special) before it's shown
SNAPSHOT_WINDOW = 5              # seconds from a snapshot to the log line it describes
FINISHER_TICK_WINDOW = 22         # seconds; longer than any bleed a finisher applies
OFF_HAND_SHEET_FACTOR = 0.5   # the character sheet halves off-hand damage (checked with Black Menace)


# --- SavedVariables ------------------------------------------------------------------

LUA_TOKEN = re.compile(r'''
    (?P<ws>\s+|--[^\n]*)
  | (?P<str>"(?:\\.|[^"\\])*")
  | (?P<num>-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)
  | (?P<word>[A-Za-z_]\w*)
  | (?P<sym>[{}\[\]=,;])
''', re.X | re.S)

LUA_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", '"': '"', "'": "'", "\\": "\\"}


def lua_string(s):
    def esc(m):
        c = m.group(1)
        if c.isdigit():
            return chr(int(c))
        return LUA_ESCAPES.get(c, c)
    return re.sub(r'\\(\d{1,3}|.)', esc, s[1:-1], flags=re.S)


def parse_saved_variables(text):
    """Parses `Name = {...}` assignments of a SavedVariables file into a dict."""
    tokens = [(m.lastgroup, m.group()) for m in LUA_TOKEN.finditer(text) if m.lastgroup != "ws"]
    pos = 0

    def value():
        nonlocal pos
        kind, tok = tokens[pos]
        pos += 1
        if kind == "str":
            return lua_string(tok)
        if kind == "num":
            return float(tok) if re.search(r'[.eE]', tok) else int(tok)
        if kind == "word":
            return {"true": True, "false": False, "nil": None}[tok]
        if tok == "{":
            return table()
        raise ValueError(f"unexpected {tok!r}")

    def table():
        nonlocal pos
        out, n = {}, 0
        while tokens[pos][1] != "}":
            if tokens[pos][1] == "[":
                pos += 1
                key = value()
                pos += 2          # "]" "="
                out[key] = value()
            else:
                n += 1
                out[n] = value()
            if tokens[pos][1] in (",", ";"):
                pos += 1
        pos += 1
        if out and all(isinstance(k, int) for k in out) and sorted(out) == list(range(1, len(out) + 1)):
            return [out[i] for i in range(1, len(out) + 1)]
        return out

    result = {}
    while pos < len(tokens):
        name = tokens[pos][1]
        pos += 2                  # name "="
        result[name] = value()
    return result


def load_recorder(path, player):
    db = parse_saved_variables(pathlib.Path(path).read_text(encoding="utf-8"))["CombatRecorderDB"]
    for key, char in db["characters"].items():
        if key.split("-")[0] == player:
            return char.get("snapshots", [])
    raise SystemExit(f"no CombatRecorder data for {player!r}; have {list(db['characters'])}")


# --- Combat log ----------------------------------------------------------------------

def log_time(stamp):
    """'12/1/2026 11:27:14.560-7' -> naive local datetime."""
    date, clock = stamp.split()
    clock = re.sub(r'[-+]\d+$', '', clock)
    return dt.datetime.strptime(f"{date} {clock}", "%m/%d/%Y %H:%M:%S.%f")


def read_log(path, player):
    """Returns (hits, player_lines, attacks) for one player.

    player_lines: (time, logged attack power) from lines whose advanced block describes
    the player; the logged value changes with the main-hand weapon and attack power, so
    it identifies the setup in effect.

    attacks: the outcome of each attack, for rate checks: "hit", "crit", "glance", or the
    log's miss type in lower case ("miss", "dodge", "parry", "absorb", ...). Misses carry
    their hand; landed white hits carry their base damage, to be sorted by range. Hack and
    Slash's extra attacks are listed with result "extra" and their count.
    """
    casts, hits, player_lines, attacks = [], [], [], []
    mob_levels = {}
    me, setup = None, None
    with open(path, encoding="utf-8") as f:
        for line in f:
            if "  " not in line:
                continue
            stamp, rest = line.rstrip("\n").split("  ", 1)
            fields = next(csv.reader([rest]))
            if len(fields) < 9 or not fields[2].split("-")[0] == player:
                continue
            me = me or fields[1]
            event = fields[0]
            t = log_time(stamp)
            info = 9 if event.startswith("SWING") else 12
            if len(fields) > info + 18 and fields[info] == me:
                setup = int(fields[info + 4])
                player_lines.append((t, setup))
            # Lines whose advanced block describes the target give its level.
            if len(fields) > info + 18 and fields[info] == fields[5]:
                mob_levels[fields[5]] = int(fields[info + 18])
            attack = {"t": t, "setup": setup, "target": fields[5], "hand": None, "base": None}
            if event == "SPELL_CAST_SUCCESS":
                power = fields[info + 11].split("|")
                cp = int(power[1]) if len(power) > 1 else 0
                casts.append({"t": t, "name": fields[10], "target": fields[5], "setup": setup, "cp": cp})
            elif event in ("SPELL_DAMAGE", "SWING_DAMAGE", "SPELL_PERIODIC_DAMAGE"):
                d = info + 19
                hits.append({
                    "t": t, "setup": setup, "target": fields[5],
                    "name": "melee" if event == "SWING_DAMAGE" else fields[10],
                    "spell_id": None if event == "SWING_DAMAGE" else int(fields[9]),
                    "tick": event == "SPELL_PERIODIC_DAMAGE",
                    "base": int(fields[d + 1]),
                    "crit": fields[d + 7] == "1",
                    "glancing": fields[d + 8] == "1",
                    # On spell damage the advanced block describes the target.
                    "mob_level": int(fields[info + 18]) if event != "SWING_DAMAGE" else None,
                })
                h = hits[-1]
                if not h["tick"]:
                    attacks.append(attack | {"name": h["name"], "base": h["base"],
                                             "result": "crit" if h["crit"] else "glance" if h["glancing"] else "hit"})
            elif event in ("SWING_MISSED", "SPELL_MISSED"):
                swing = event == "SWING_MISSED"
                kind, off_hand = fields[9:11] if swing else fields[12:14]
                attacks.append(attack | {"name": "melee" if swing else fields[10], "result": kind.lower(),
                                         "hand": "off_hand" if off_hand == "1" else "main_hand"})
            elif event == "SPELL_EXTRA_ATTACKS":
                attacks.append(attack | {"name": fields[10], "result": "extra", "count": int(fields[12])})
    for a in attacks:
        a["mob_level"] = mob_levels.get(a["target"])
    # A finisher's damage gets the combo points of its cast: the last cast of the same
    # spell on the same target, within 1 s before a hit or the longest bleed before a tick.
    for h in hits:
        if h["name"] in FINISHERS:
            window = dt.timedelta(seconds=FINISHER_TICK_WINDOW if h["tick"] else 1)
            prior = [c for c in casts if c["name"] == h["name"] and c["target"] == h["target"]
                     and dt.timedelta(0) <= h["t"] - c["t"] <= window]
            h["cp"] = prior[-1]["cp"] if prior else None
    return hits, player_lines, attacks


# --- Setups --------------------------------------------------------------------------

def attack_power(snap):
    return snap["apBase"] + snap["apPos"] - snap["apNeg"]


def snapshot_for_setups(snapshots, player_lines):
    """Maps each logged setup value to the latest snapshot of that setup: one the log's
    next player line follows within a few seconds, so nothing (a buff, a gear swap)
    can have changed in between. CombatRecorder snapshots as each fight starts, so most
    setups get one."""
    found = {}
    times = [lt for lt, _ in player_lines]
    for snap in snapshots:
        if not snap.get("mainHand"):      # early snapshots didn't record gear
            continue
        # `when` is truncated to the second: lines in that second may predate the snapshot.
        t = dt.datetime.strptime(snap["when"], "%Y-%m-%d %H:%M:%S") + dt.timedelta(seconds=1)
        i = bisect.bisect_left(times, t)
        if i < len(times) and times[i] - t <= dt.timedelta(seconds=SNAPSHOT_WINDOW):
            found[player_lines[i][1]] = snap
    return found


def weapon_speeds(snapshots):
    """Each weapon's base speed: the slowest the snapshots recorded it at, since a haste
    buff still running when a snapshot was taken (Slice and Dice) only makes it faster."""
    speeds = {}
    for snap in snapshots:
        for slot in ("mainHand", "offHand"):
            item, speed = snap.get(slot), snap.get("mhSpeed" if slot == "mainHand" else "ohSpeed")
            if item and speed:
                speeds[item] = max(speeds.get(item, 0), speed)
    return speeds


# What a profile needs to know about one setup. gear_agility tops SimC's base agility up to the
# snapshot's; it sets crit, and is 0 until a probe has read the base.
Setup = collections.namedtuple("Setup", "snap race weapons speeds mob_level gear_agility")


def weapon_option(snap, slot, weapons, speeds):
    item = snap["mainHand" if slot == "mh" else "offHand"]
    if not item:
        return None
    spec = weapons.get(str(item))
    if not spec:
        raise SystemExit(f"item {item} isn't in logcheck/weapons.json; add its SimC weapon type (sword, dagger, axe, ...)")
    kind, speed = spec["type"], spec.get("speed") or speeds.get(item)
    if not speed:
        raise SystemExit(f"no snapshot recorded item {item}'s speed; add \"speed\" to its entry in logcheck/weapons.json")
    ap = attack_power(snap)
    lo, hi = snap[slot + "Min"], snap[slot + "Max"]
    if slot == "oh":
        lo, hi = lo / OFF_HAND_SHEET_FACTOR, hi / OFF_HAND_SHEET_FACTOR
    own_lo, own_hi = lo - ap * speed / 14, hi - ap * speed / 14
    return f"{kind}_{speed:.2f}speed_{own_lo:.2f}min_{own_hi:.2f}max"


# --- SimC ----------------------------------------------------------------------------

def profile_text(name, setup, apl, gear_ap=0, player_extra=""):
    snap = setup.snap
    lines = [
        f'rogue="{name}"', f"level={snap['level']}", f"race={setup.race}", "spec=unknown",
        f"talents={snap['talents']}",
        f"main_hand=mh,weapon={weapon_option(snap, 'mh', setup.weapons, setup.speeds)}",
    ]
    oh = weapon_option(snap, "oh", setup.weapons, setup.speeds)
    if oh:
        lines.append(f"off_hand=oh,weapon={oh}")
    lines += [
        f"gear_attack_power={gear_ap}", f"gear_agility={setup.gear_agility}", "position=back",
        f"actions={apl}",
        player_extra,
        # The enemy's own level= is overridden by target_level (default: the player's + 3).
        "enemy=Target", f"target_level={setup.mob_level}",
        "optimal_raid=0", "average_range=0", "deterministic=1",
    ]
    return "\n".join(lines) + "\n"


def run_simc(simc, text, tmp, tag, args, check=True):
    """SimC's JSON report. If SimC fails: exits, or returns None when check is False."""
    prof = pathlib.Path(tmp) / f"{tag}.simc"
    prof.write_text(text)
    out = pathlib.Path(tmp) / f"{tag}.json"
    out.unlink(missing_ok=True)
    run = subprocess.run([simc, str(prof), f"json2={out}", *args], capture_output=True, text=True)
    if run.returncode != 0 or not out.exists():
        if not check:
            return None
        raise SystemExit(f"simc failed for {tag}:\n{run.stdout[-2000:]}{run.stderr[-2000:]}")
    return json.loads(out.read_text())


def probe(simc, setup, tmp):
    """Runs one debug iteration and returns (SimC's attack power before gear_attack_power,
    the fraction of physical damage the target's armor lets through, SimC's base agility,
    the main hand's white crit chance in percent).

    SimC can't give an enemy zero armor (its armor comes from its level), so damage is
    compared before armor by dividing SimC's results by this fraction. Armor is a single
    multiplier on the rounded amount, so that's exact."""
    text = profile_text("Probe", setup, "auto_attack/sinister_strike")
    debug = pathlib.Path(tmp) / "probe.txt"
    run_simc(simc, text, tmp, "probe", ["iterations=1", "threads=1", "debug=1", f"output={debug}"])
    text = debug.read_text()
    ap = re.search(r"weapon damage for Action .*? ap=(\d+(?:\.\d+)?)", text)
    armor = re.search(r"reduced by ([\d.]+)% from armor", text)
    agility = re.search(r"Player 'Probe' generic base stats: .*? Agi=(\d+)", text)
    crit = re.search(r"performs Action 'main_hand'.*\n.*build_table: .* crit=([\d.]+)", text)
    if not ap or not armor or not agility or not crit:
        raise SystemExit(f"couldn't read attack power, armor, agility and crit from SimC's debug output ({debug})")
    return float(ap.group(1)), 1 - float(armor.group(1)) / 100, int(agility.group(1)), 100 * float(crit.group(1))


def rank_for(simc, setup, tmp, action, spell_id):
    """The `rank=` option that makes SimC's action use spell_id, or None. SimC rejects a
    rank past the end of the table or above the player's level, which ends the search. It
    reports an action's spell id only if it ran, so it goes first (an opener needs stealth)."""
    for rank in itertools.count(1):
        text = profile_text("Rank", setup, f"{action},rank={rank}/auto_attack/sinister_strike")
        data = run_simc(simc, text, tmp, "rank", ["iterations=1", "threads=1", "max_time=30"], check=False)
        if not data:
            return None
        found = [st.get("id") for st in data["sim"]["players"][0]["stats"] if st["name"] == action]
        if not found or not found[0]:
            return None
        if found[0] == spell_id:
            return rank
    return None


def sim_results(data, armor_factor):
    """{action name: {result: (min, max, mean, count), "id": spell id}}, before armor.
    Direct results are keyed "hit", "crit", ...; periodic ones "tick_hit", ... (bleeds
    ignore armor, so those are left alone)."""
    out = {}

    def walk(stats):
        for s in stats:
            res = {}
            direct = 1 if s["name"] in NOT_PHYSICAL else armor_factor
            for prefix, results, f in (("", "direct_results", direct), ("tick_", "tick_results", 1)):
                for kind, v in s.get(results, {}).items():
                    a = v.get("actual_amount", {})
                    if a.get("max"):
                        res[prefix + kind] = (a["min"] / f, a["max"] / f, a["mean"] / f, v.get("count", {}).get("sum", 0))
            if res:
                res["id"] = s.get("id")
                out[s["name"]] = res
            walk(s.get("children", []))
    walk(data["sim"]["players"][0]["stats"])
    return out


# --- Comparison ----------------------------------------------------------------------

def compare(values, sim):
    """values: logged damage before armor. sim: (min, max, mean, n) of SimC's non-crit hits."""
    lo, hi, mean, _ = sim
    below = sum(v < math.floor(lo) for v in values)      # both sides round to whole damage
    above = sum(v > math.ceil(hi) for v in values)
    n = len(values)
    log_mean = sum(values) / n
    sd = (hi - lo) / math.sqrt(12) or 1          # a uniform roll's spread
    z = (log_mean - mean) / (sd / math.sqrt(n))
    flags = []
    if below:
        flags.append(f"{below} below")
    if above:
        flags.append(f"{above} above")
    if abs(z) > 3:
        flags.append(f"average off by {z:+.1f} SE")
    return {"n": n, "log": (min(values), max(values), log_mean), "sim": (lo, hi, mean), "flags": flags}


def fmt(row, label):
    lmin, lmax, lmean = row["log"]
    smin, smax, smean = row["sim"]
    verdict = "CHECK" if row["flags"] else "ok   "
    return (f"  {verdict} {label:<22} n={row['n']:<4} log {lmin:>4}-{lmax:<4} avg {lmean:6.1f}   "
            f"sim {smin:>6.1f}-{smax:<6.1f} avg {smean:6.1f}   {', '.join(row['flags'])}")


def white_hand(base, plain):
    """The hand whose SimC range holds a landed white hit's base damage, or None. The log
    doesn't flag off-hand hits, and a glancing or critical hit's base is the plain hit's."""
    for hand in ("main_hand", "off_hand"):
        r = plain.get(hand, {}).get("hit")
        if r and math.floor(r[0]) <= base <= math.ceil(r[1]):
            return hand
    return None


def split_white_hits(setup_hits, plain):
    """Non-glancing white hits by hand: {"main_hand": [...], "off_hand": [...], "neither": [...]}."""
    swings = {"main_hand": [], "off_hand": [], "neither": []}
    for h in setup_hits:
        if h["name"] == "melee" and not h["glancing"]:
            swings[white_hand(h["base"], plain) or "neither"].append(h["base"])
    return swings


# --- Rates ---------------------------------------------------------------------------

RATE_RESULTS = LANDED + ("miss", "dodge", "parry", "block")   # not absorbed, immune or evaded
SIM_RATE_ROWS = {"main_hand": "white main hand", "hack_and_slash": "white main hand",
                 "off_hand": "white off hand", **{SIM_ACTIONS[n]: n for n in RATE_SPECIALS}}


def sim_counts(data):
    """{action name: Counter of its direct results}, summed over all iterations."""
    out = {}

    def walk(stats):
        for s in stats:
            c = collections.Counter({k: v["count"]["sum"] for k, v in s.get("direct_results", {}).items()})
            if c:
                out[s["name"]] = c
            walk(s.get("children", []))
    walk(data["sim"]["players"][0]["stats"])
    return out


def wilson(k, n, z=1.96):
    """95% interval for a rate of k in n."""
    p, zz = k / n, z * z
    centre = (p + zz / (2 * n)) / (1 + zz / n)
    half = z * math.sqrt(p * (1 - p) / n + zz / (4 * n * n)) / (1 + zz / n)
    return centre - half, centre + half


def rate_line(label, outcome, k, n, sim_k, sim_n):
    """Compares a logged rate k/n with SimC's sim_k/sim_n (two-proportion z-test)."""
    lo, hi = (max(0.0, x) for x in wilson(k, n))
    p, sim_p = k / n, sim_k / sim_n
    pooled = (k + sim_k) / (n + sim_n)
    se = math.sqrt(pooled * (1 - pooled) * (1 / n + 1 / sim_n))
    z = (p - sim_p) / se if se else 0
    return (f"  {'CHECK' if abs(z) > 3 else 'ok   '} {label:<16} {outcome:<15} n={n:<5} "
            f"log {100 * p:5.1f}% ({100 * lo:.1f}-{100 * hi:.1f})   sim {100 * sim_p:5.1f}%   {z:+5.1f} SE")


def outcome_lines(label, log, sim):
    """log, sim: Counters of one attack's results. White swings roll one table, so every
    outcome is a share of all swings. A special rolls miss/dodge/parry first and crit only
    if it lands, so its crit rate is a share of landed hits."""
    lines = []
    n, sim_n = sum(log.values()), sum(sim.values())
    white = label.startswith("white")
    for outcome in ("miss", "dodge", "parry", "block", "glance", "crit"):
        k, sim_k = log[outcome], sim[outcome]
        if not k and not sim_k:
            continue
        name, of, sim_of = outcome, n, sim_n
        if outcome == "crit" and not white:
            name, of, sim_of = "crit of landed", log["hit"] + log["crit"], sim["hit"] + sim["crit"]
        if outcome in ("parry", "block") and not sim_k:
            lines.append(f"  ---   {label:<16} {name:<15} n={of:<5} log {100 * k / of:5.1f}%"
                         "   SimC attacks from behind; not compared")
        elif of and sim_of:
            lines.append(rate_line(label, name, k, of, sim_k, sim_of))
    return lines


def log_outcomes(attacks, plain):
    """({(mob level, row): Counter of results}, landed white hits no hand's range holds).
    Rows are "white main hand", "white off hand" and the RATE_SPECIALS."""
    out = collections.defaultdict(collections.Counter)
    unsorted = 0
    for a in attacks:
        if a["result"] not in RATE_RESULTS or not a["mob_level"]:
            continue
        if a["name"] == "melee":
            hand = a["hand"] or white_hand(a["base"], plain)
            if not hand:
                unsorted += 1
                continue
            row = "white " + hand.replace("_", " ")
        elif a["name"] in RATE_SPECIALS:
            row = a["name"]
        else:
            continue
        out[(a["mob_level"], row)][a["result"]] += 1
    return out, unsorted


def proc_lines(setup, attacks, plain, counts):
    """Instant Poison and Hack and Slash procs per landed weapon hit that can proc them."""
    log_landed, sim_landed = collections.Counter(), collections.Counter()
    for a in attacks:
        if a["result"] in LANDED:
            hand = white_hand(a["base"], plain) if a["name"] == "melee" else WEAPON_STRIKES.get(a["name"])
            if hand:
                log_landed[hand] += 1
    for action, hand in SIM_WEAPON_ACTIONS.items():
        sim_landed[hand] += sum(counts.get(action, collections.Counter())[r] for r in LANDED)

    lines = []
    # The profile poisons both hands, so any landed weapon hit can proc it.
    log_procs = sum(a["name"] in POISONS for a in attacks)
    sim_procs = sum(sum(c.values()) for name, c in counts.items() if name.startswith("instant_poison"))
    if log_procs and sim_procs:
        lines.append(rate_line("Instant Poison", "per weapon hit", log_procs, sum(log_landed.values()),
                               sim_procs, sum(sim_landed.values())))
    # Hack and Slash's extra attack comes from sword and axe hits.
    hands = [hand for hand, slot in (("main_hand", "mainHand"), ("off_hand", "offHand"))
             if setup.snap[slot] and setup.weapons.get(str(setup.snap[slot]), {}).get("type") in ("sword", "axe")]
    log_extra = sum(a.get("count", 0) for a in attacks if a["name"] == "Hack and Slash")
    sim_extra = sum(counts.get("hack_and_slash", collections.Counter()).values())
    if hands and (log_extra or sim_extra) and sum(log_landed[h] for h in hands):
        lines.append(rate_line("Hack and Slash", "per sword/axe hit", log_extra, sum(log_landed[h] for h in hands),
                               sim_extra, sum(sim_landed[h] for h in hands) or 1))
    return lines


def check_setup(args, setup, setup_value, setup_hits, setup_attacks, rank_cache, not_simmed, tmp):
    snap = setup.snap
    base_agility = probe(args.simc, setup, tmp)[2]
    setup = setup._replace(gear_agility=snap["agi"] - base_agility)
    base_ap, armor_factor, _, sim_crit = probe(args.simc, setup, tmp)
    gear_ap = attack_power(snap) - base_ap
    print(f"  Crit: character sheet {snap['crit']:.2f}%, SimC's main hand {sim_crit:.2f}%")
    cps = sorted({h["cp"] for h in setup_hits if h["name"] in FINISHERS and h.get("cp")}) or [5]

    # Use the ranks the player used: they may have skipped training some.
    logged = collections.defaultdict(collections.Counter)
    for h in setup_hits:
        if h["name"] in SIM_ACTIONS and h["name"] not in POISONS:
            logged[SIM_ACTIONS[h["name"]]][h["spell_id"]] += 1
    rank = {}
    for action, ids in logged.items():
        key = (action, ids.most_common(1)[0][0])
        if key not in rank_cache:
            r = rank_for(args.simc, setup, tmp, *key)
            if not r:      # may be a rank above this setup's level; try again at the next
                rank[action] = action
                continue
            rank_cache[key] = f"{action},rank={r}"
        rank[action] = rank_cache[key]

    def act(name):
        return rank.get(name, name)

    poison = collections.Counter(POISONS[h["name"]] for h in setup_hits if h["name"] in POISONS)
    poison_opts = ""
    if poison:
        r = poison.most_common(1)[0][0]
        poison_opts = f"rogue.main_hand_poison=instant_poison_{r}\nrogue.off_hand_poison=instant_poison_{r}"
    # One opener per fight: the one this setup used.
    opener = "ambush" if any(h["name"] == "Ambush" for h in setup_hits) else "garrote"
    def simulate(cp, mob_level):
        apl = "/".join([
            act(opener), "auto_attack", act("shank"),
            f"{act('rupture')},if=combo_points={cp}&!dot.rupture.ticking",
            f"{act('eviscerate')},if=combo_points={cp}",
            act("backstab"), act("sinister_strike"),
        ])
        text = profile_text(args.player, setup._replace(mob_level=mob_level), apl, gear_ap, poison_opts)
        return run_simc(args.simc, text, tmp, f"s{setup_value}_{cp}_{mob_level}",
                        [f"iterations={args.iterations}", "max_time=300"])

    datas = {cp: simulate(cp, setup.mob_level) for cp in cps}
    sims = {cp: sim_results(data, armor_factor) for cp, data in datas.items()}

    plain = sims[cps[0]]
    swings = split_white_hits(setup_hits, plain)
    for hand in ("main_hand", "off_hand"):
        if swings[hand] and plain.get(hand, {}).get("hit"):
            print(fmt(compare(swings[hand], plain[hand]["hit"]), f"white {hand.replace('_', ' ')}"))
    if swings["neither"]:
        print(f"  CHECK white hits in neither hand's range: {sorted(swings['neither'])}")

    groups = collections.defaultdict(list)
    no_cp = collections.Counter()      # finisher hits whose cast (and so combo points) the log didn't show
    for h in setup_hits:
        if h["name"] == "melee" or h["glancing"]:
            continue
        if h["name"] not in SIM_ACTIONS:
            not_simmed[h["name"]] += 1
            continue
        if h["name"] in FINISHERS and not h.get("cp"):
            no_cp[h["name"]] += 1
            continue
        key = (h["name"], h["spell_id"], h.get("cp") if h["name"] in FINISHERS else None, h["tick"])
        groups[key].append(h["base"])
    for (name, spell_id, cp, tick), values in sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][2] or 0)):
        action = sims.get(cp or cps[0], {}).get(SIM_ACTIONS[name], {})
        res = action.get("tick_hit" if tick else "hit")
        label = f"{name}" + (" tick" if tick else "") + (f" {cp} CP" if cp else "")
        if not res:
            print(f"  ---   {label:<22} n={len(values):<4} SimC didn't use it in this setup")
        elif action["id"] != spell_id:
            print(f"  ---   {label:<22} n={len(values):<4} log used spell {spell_id}, SimC has no rank of it; not compared")
        else:
            print(fmt(compare(values, res), label))
    for name, n in no_cp.items():
        print(f"  ---   {name:<22} n={n:<4} combo points unknown (no cast line found); not compared")

    # Rates: the hit table depends on the mob's level, so each level with enough attacks
    # gets its own SimC run.
    outcomes, unsorted = log_outcomes(setup_attacks, plain)
    per_level = collections.Counter()
    for (level, _), c in outcomes.items():
        per_level[level] += sum(c.values())
    few = []
    for level, n in sorted(per_level.items()):
        if n < MIN_RATE_ATTACKS:
            few.append(f"{level} ({n})")
            continue
        data = datas[cps[0]] if level == setup.mob_level else simulate(cps[0], level)
        sim = collections.defaultdict(collections.Counter)
        for action, c in sim_counts(data).items():
            if action in SIM_RATE_ROWS:
                sim[SIM_RATE_ROWS[action]].update(c)
        print(f"  Rates against level {level} mobs ({level - snap['level']:+d}), {n} attacks:")
        rows = sorted((row, c) for (lvl, row), c in outcomes.items() if lvl == level)
        for row, c in sorted(rows, key=lambda rc: not rc[0].startswith("white")):
            if sum(c.values()) >= MIN_RATE_ROW:
                print("\n".join(outcome_lines(row, c, sim[row])))
    if few:
        print(f"  Too few attacks to compare rates on mobs of level {', '.join(few)}")
    if unsorted:
        print(f"  {unsorted} landed white hits in neither hand's range are left out of the rates")
    procs = proc_lines(setup, setup_attacks, plain, sim_counts(datas[cps[0]]))
    if procs:
        print("  Procs, all mob levels:\n" + "\n".join(procs))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--log", required=True)
    ap.add_argument("--recorder", required=True, help="CombatRecorder.lua from SavedVariables")
    ap.add_argument("--player", required=True, help="character name, without surname")
    ap.add_argument("--race", default="human")
    ap.add_argument("--simc", default=str(HERE.parent / "build" / "simc"))
    ap.add_argument("--weapons", default=str(HERE / "weapons.json"))
    ap.add_argument("--iterations", type=int, default=200)
    ap.add_argument("--keep", help="write SimC profiles and output here instead of a temp dir")
    args = ap.parse_args()

    snapshots = load_recorder(args.recorder, args.player)
    weapons, speeds = json.loads(pathlib.Path(args.weapons).read_text()), weapon_speeds(snapshots)
    hits, player_lines, attacks = read_log(args.log, args.player)
    setups = snapshot_for_setups(snapshots, player_lines)

    by_setup = collections.defaultdict(list)
    for h in hits:
        by_setup[h["setup"]].append(h)
    attacks_by_setup = collections.defaultdict(list)
    for a in attacks:
        attacks_by_setup[a["setup"]].append(a)

    not_simmed = collections.Counter()
    rank_cache = {}      # (action, spell id) -> APL action with its rank= option; ranks don't depend on the setup
    with tempfile.TemporaryDirectory() as tmp:
        if args.keep:
            tmp = args.keep
            pathlib.Path(tmp).mkdir(parents=True, exist_ok=True)
        for setup_value, setup_hits in sorted(by_setup.items(), key=lambda kv: -len(kv[1])):
            snap = setups.get(setup_value)
            if not snap:
                print(f"\nSetup {setup_value} ({len(setup_hits)} hits): no stat snapshot taken while it was worn; skipped")
                continue
            levels = collections.Counter(h["mob_level"] for h in setup_hits if h["mob_level"])
            mob_level = levels.most_common(1)[0][0] if levels else snap["level"]
            print(f"\nSetup {setup_value}: main hand {snap['mainHand']}, off hand {snap['offHand']}, "
                  f"level {snap['level']}, attack power {attack_power(snap)}, mobs level {mob_level} "
                  f"(snapshot {snap['when']})")
            setup = Setup(snap, args.race, weapons, speeds, mob_level, 0)
            check_setup(args, setup, setup_value, setup_hits, attacks_by_setup[setup_value],
                        rank_cache, not_simmed, tmp)

    if not_simmed:
        print("\nIn the log but not in SimC's rogue module: " +
              ", ".join(f"{n} ({c})" for n, c in not_simmed.most_common()))
    print("\nLogged damage is before armor; crits are compared at their pre-crit value. "
          "'sim' is the range SimC produced, so 'above'/'below' means outside it.\n"
          f"Rates show the log's 95% interval, and how many standard errors apart the log and SimC are; "
          f"kinds of attack with fewer than {MIN_RATE_ROW} at a mob level aren't shown.")

if __name__ == "__main__":
    main()
