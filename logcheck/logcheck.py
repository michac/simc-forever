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
    """Returns (hits, player_lines) for one player.

    player_lines: (time, logged attack power) from lines whose advanced block describes
    the player; the logged value changes with the main-hand weapon and attack power, so
    it identifies the setup in effect.
    """
    casts, hits, player_lines = [], [], []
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
    # A finisher's damage gets the combo points of its cast: the last cast of the same
    # spell on the same target, within 1 s before a hit or the longest bleed before a tick.
    for h in hits:
        if h["name"] in FINISHERS:
            window = dt.timedelta(seconds=FINISHER_TICK_WINDOW if h["tick"] else 1)
            prior = [c for c in casts if c["name"] == h["name"] and c["target"] == h["target"]
                     and dt.timedelta(0) <= h["t"] - c["t"] <= window]
            h["cp"] = prior[-1]["cp"] if prior else None
    return hits, player_lines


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


# What a profile needs to know about one setup.
Setup = collections.namedtuple("Setup", "snap race weapons speeds mob_level")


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
        f"gear_attack_power={gear_ap}", "position=back", f"actions={apl}",
        player_extra,
        "enemy=Target", f"level={setup.mob_level}",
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
    the fraction of physical damage the target's armor lets through).

    SimC can't give an enemy zero armor (its armor comes from its level), so damage is
    compared before armor by dividing SimC's results by this fraction. Armor is a single
    multiplier on the rounded amount, so that's exact."""
    text = profile_text("Probe", setup, "auto_attack/sinister_strike")
    debug = pathlib.Path(tmp) / "probe.txt"
    run_simc(simc, text, tmp, "probe", ["iterations=1", "threads=1", "debug=1", f"output={debug}"])
    text = debug.read_text()
    ap = re.search(r"weapon damage for Action .*? ap=(\d+(?:\.\d+)?)", text)
    armor = re.search(r"reduced by ([\d.]+)% from armor", text)
    if not ap or not armor:
        raise SystemExit(f"couldn't read attack power and armor from SimC's debug output ({debug})")
    return float(ap.group(1)), 1 - float(armor.group(1)) / 100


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


def split_white_hits(setup_hits, plain):
    """The log doesn't flag off-hand swings, so sort non-glancing white hits by SimC's
    ranges: {"main_hand": [...], "off_hand": [...], "neither": [...]}."""
    swings = {"main_hand": [], "off_hand": [], "neither": []}
    for h in setup_hits:
        if h["name"] != "melee" or h["glancing"]:
            continue
        for hand in ("main_hand", "off_hand"):
            r = plain.get(hand, {}).get("hit")
            if r and math.floor(r[0]) <= h["base"] <= math.ceil(r[1]):
                swings[hand].append(h["base"])
                break
        else:
            swings["neither"].append(h["base"])
    return swings


def check_setup(args, setup, setup_value, setup_hits, rank_cache, not_simmed, tmp):
    snap = setup.snap
    base_ap, armor_factor = probe(args.simc, setup, tmp)
    gear_ap = attack_power(snap) - base_ap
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
    sims = {}
    for cp in cps:
        apl = "/".join([
            act(opener), "auto_attack", act("shank"),
            f"{act('rupture')},if=combo_points={cp}&!dot.rupture.ticking",
            f"{act('eviscerate')},if=combo_points={cp}",
            act("backstab"), act("sinister_strike"),
        ])
        text = profile_text(args.player, setup, apl, gear_ap, poison_opts)
        data = run_simc(args.simc, text, tmp, f"s{setup_value}_{cp}", [f"iterations={args.iterations}", "max_time=300"])
        sims[cp] = sim_results(data, armor_factor)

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
    hits, player_lines = read_log(args.log, args.player)
    setups = snapshot_for_setups(snapshots, player_lines)

    by_setup = collections.defaultdict(list)
    for h in hits:
        by_setup[h["setup"]].append(h)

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
            setup = Setup(snap, args.race, weapons, speeds, mob_level)
            check_setup(args, setup, setup_value, setup_hits, rank_cache, not_simmed, tmp)

    if not_simmed:
        print("\nIn the log but not in SimC's rogue module: " +
              ", ".join(f"{n} ({c})" for n, c in not_simmed.most_common()))
    print("\nLogged damage is before armor; crits are compared at their pre-crit value. "
          "'sim' is the range SimC produced, so 'above'/'below' means outside it.")

if __name__ == "__main__":
    main()
