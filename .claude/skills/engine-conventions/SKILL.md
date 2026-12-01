---
name: engine-conventions
description: SimulationCraft's own coding patterns and style, for this WoW Forever fork. Use when writing, changing or reviewing C++ under engine/ in simc-forever, especially class modules (engine/class_modules/sc_*.cpp, sc_rogue.cpp above all). Covers naming, actions, buffs, spell data and parse_effects, options, target data, procs, hotfixes, comments and formatting, plus where this fork differs from upstream (logcheck evidence, no upstream links or mentions).
---

# SimC style for simc-forever

Write code the way SimC's maintainers write it: values come from spell data, effects go through
`parse_effects`, each module has the same skeleton, and every number not taken from data gets a
comment with its evidence and a date.

## Where to look

The Forever modules are small. Upstream's large retail modules were deleted when the fork was
reset, but git still has them. They are the best examples of how the maintainers write code:

| Alias | Read with |
|---|---|
| retail-rogue | `git show 1ad12e41be^:engine/class_modules/sc_rogue.cpp` |
| retail-druid | `git show fe5438914e^:engine/class_modules/sc_druid.cpp` |
| retail-dh | `git show 8454870f84^:engine/class_modules/sc_demon_hunter.cpp` |
| retail-dk | `git show d028b83194^:engine/class_modules/sc_death_knight.cpp` |
| retail-warrior | `git show eb21a6de95^:engine/class_modules/sc_warrior.cpp` |

Pipe them to `sed -n 'A,Bp'` or `grep -n`. Current-tree line numbers below are from commit
6a889cf859. If a line has moved, grep for the symbol.

Among the Forever modules, `sc_paladin.cpp`, `sc_priest.cpp`, `sc_druid.cpp` and `sc_warrior.cpp`
show the same patterns at Forever's scale, with spell ranks.

Upstream docs (read 2026-12): wiki pages CodingGuidelines, DevelopersDocumentation, SpellData and
Coded_flags. There's no page on parse_effects or class modules. The parse_effects syntax is
documented in `engine/action/parse_effects.hpp:560-583`.

## Formatting

- Follow `.clang-format`: 2-space indent, 120 columns, spaces inside `( )` and `[ ]`, braces on
  their own line, `T* p` pointer alignment, aligned consecutive `=`.
- Format only the lines you touch. A whole-file reformat goes in its own commit, with no other
  changes (CodingGuidelines).
- Write dates as ISO 8601 (`2026-12-01`).

## Module skeleton and naming

- Type names are snake_case with `_t`: `rogue_t final : public parse_player_effects_t`,
  `rogue_td_t : actor_target_data_t`, and a `rogue_action_t<Base>` template with private
  `using ab = parse_action_effects_t<Base>`, public `using base_t`, and `p()` (const and non-const).
  See `sc_priest.cpp:186-210` and `sc_paladin.cpp:327-365`.
- Group player members in named structs and always initialise them:
  - `buff`, `talent`, `spell` (pointers default to `spell_data_t::nil()`), `rank`, `active`,
    `cooldown` and `gain`: `sc_paladin.cpp:149-320`, `sc_priest.cpp:89-143`;
  - `proc`: retail-rogue:1082-1097;
  - `options`: retail-rogue:1117-1128.
  
  Don't leave loose members on the player.
- An action's name string is the spell name tokenized (`"slice_and_dice"`). In `create_action`, write
  one `if ( name == "x" ) return new x_t( this, options_str );` per action, in groups with a short
  comment over each (`sc_paladin.cpp:1100-1141`).
- Child or proc actions are nested structs or background actions, attached with `add_child()`
  (`sc_paladin.cpp:655-701`).
- Each init hook does one job:
  - `init_spells`: spell data;
  - `create_buffs`: buffs and player-level `parse_effects`;
  - `init_gains` and `init_procs`: `get_gain` and `get_proc`;
  - `create_cooldowns` or the constructor: `get_cooldown`;
  - `init_special_effects`: proc callbacks;
  - `create_actions`: background actives.
  
  Call the base class first in each one.

## Spell data, not numbers

- How to look spells up:
  - talents: `find_talent_spell( talent_tree::CLASS, "Name" )`;
  - ranked spells: `spell_ranks_t` and `find_rank()` (`sc_paladin.cpp:1590-1597`);
  - other spells: `spell.x = find_spell( id )` inside `init_spells`, only when a talent needs it
    (`sc_paladin.cpp:1599-1621`).
  
  Never call `find_spell` in a hot path such as `impact` or `trigger_*`.
- Read values from data. Use `effectN( n ).percent()`, `.base_value()`, `.trigger()`,
  `pp_combo_points()`, `->duration()`, `->internal_cooldown()` and `->proc_chance()`. Damage,
  costs, GCD and school come from the spell when it's passed to the action's constructor.
- Before you hardcode a number, check it isn't already there:
  `grep -n -A30 '(id=1943)' SpellDataDump/allspells.txt`. A hardcoded value also stops talents
  that modify the effect from applying.
- If a number really isn't in the data, make it a named `static constexpr` in a
  "Hardcoded constants not found in spell data" block at the top of the file (retail-druid:27-48).
  Comment each one with its evidence.
- Passives: call `parse_all_class_passives(); parse_all_passive_talents();` in `init_spells`. If you
  apply a talent by hand, call `deregister_passive_spell( talent.x )` and say why
  (`sc_priest.cpp:368-370`). Base stats use `get_passive_player_value( default, "key" )`
  (`sc_warrior.cpp:1240-1243`).
- Read Forever-specific attributes from the spell's flags rather than writing your own rules:
  - `SX_NO_STEALTH_BREAK`: `sc_druid.cpp:473`;
  - `SX_DISCOUNT_ON_MISS`: `sc_druid.cpp:952`;
  - `SX_REQ_STEALTH`, or `stance_mask()`, for stealth openers: retail-rogue:1943-1950.

## parse_effects

- Player-level effects go in `create_buffs`, after the buffs exist:
  - `parse_effects( buff.x )` (`sc_paladin.cpp:1177-1179`);
  - with a condition and `PARSE_PASSIVE`: `sc_warrior.cpp:1288-1294`.
- Action-level effects go in `<class>_t::parse_action_effects( action_t* )`, which calls
  `_a->parse_effects( buff.x[, flags] )` (`sc_priest.cpp:529-535`, retail-druid:14166-14210).
  - The action template calls it when `data().ok()`, from its constructor (`sc_priest.cpp:194-196`)
    or from `init()` (`sc_paladin.cpp:341-352`).
  - Spell-less actions such as auto attacks are skipped, so handle them on purpose.
- Debuffs on the target: a `d_fn` helper (`sc_priest.cpp:55-59`), then
  `parse_target_effects( d_fn( &td_t::debuffs_t::x ), spell )` (`sc_priest.cpp:403`,
  retail-druid:14298-14310).
- Flags:
  - `CONSUME_BUFF`: the action uses the buff up (`sc_priest.cpp:533`);
  - `IGNORE_STACKS`;
  - `USE_CURRENT` and `USE_DEFAULT`: take the buff's value, not the effect's;
  - `effect_mask_t( true ).disable( n )` and `affect_list_t( n ).add_spell( id )`: for scripted
    effects (retail-druid:14183-14210).
- Use parse_effects rather than a `composite_*` or `action_multiplier` override. Override only for
  something it can't express, and say in a comment what that is.

## Buffs

- Use `make_buff( this, "name", spell )` and chain its setters (`sc_paladin.cpp:1163-1171`), or
  `make_buff<absorb_buff_t|stat_buff_t>`.
- Use `make_buff_fallback( condition, ... )` when the spell may not be learned
  (`sc_druid.cpp:1297-1324`).
- Debuffs are created in the td constructor with `make_buff( *this, ... )`
  (`sc_paladin.cpp:1689-1696`, `sc_priest.cpp:158-161`).
- Never create two buffs with the same name on one actor (DevelopersDocumentation).
- For a buff active at the pull, use `register_precombat_begin( buff.x )` or
  `register_combat_begin(...)` (`sc_druid.cpp:1324`, `sc_warrior.cpp:1296`). Don't override
  `combat_begin()`.

## Target data

- Store target data in a `target_specific_t<td_t>`. `get_target_data()` creates an entry and
  `find_target_data()` doesn't (`sc_paladin.cpp:1672-1684`).
- In the td constructor, register dots with `target->get_dot( "name", &p )`
  (`sc_priest.cpp:154-156`, `sc_warrior.cpp:254-255`, retail-rogue:8986-9000).
- Give actions a `td( t )` accessor (retail-druid:1789-1797).

## Options

- Player options:
  - add them in `create_options()` after the base call;
  - store them in `options`;
  - prefix them with the class name, as in `druid.no_cds` (retail-druid:13632-13651) and
    `deathknight.` (retail-dk:13186);
  - when you rename one, keep the old name with `opt_deprecated` (retail-dh:10443-10444);
  - give limits, as in `opt_int( name, v, min, max )` (retail-rogue:11304).
- Action options: call `add_option( opt_... )` in the action constructor, then
  `parse_options( options_str )`. See retail-rogue:3162-3176 (`apply_poison` with `lethal=` and
  `nonlethal=`).
- Don't split option strings by hand.
- Reject bad input with `throw std::invalid_argument( fmt::format( ... ) )`.

## Procs and callbacks

- Data-driven procs:
  1. create a `special_effect_t` driver with `name_str`, `spell_id` and `proc_chance_` or `ppm_`;
  2. add it to `special_effects`;
  3. register a trigger or execute function with `callbacks.register_callback_*_function`;
  4. create `new dbc_proc_callback_t( this, *driver )`.
  
  See `sc_priest.cpp:416-480`, `sc_druid.cpp:1343-1359` (PPM) and `sc_paladin.cpp:1182-1197`
  (`proc_buff`). Proc chance, ICD and PPM come from the driver spell.
- Scripted procs such as poisons or extra attacks can be `trigger_*` helpers called from `impact`,
  as upstream does (retail-rogue:2771 and the poison trigger at 2903-2940).
- Log each attempt: `sim->print_debug( "{} ...", *player, ... )`.
- Count procs with `get_proc` in `init_procs` (retail-druid:12454-12461).
- Use `cooldown_t` for internal cooldowns and start it from `internal_cooldown()`.

## Hotfixes and bugs

- Fix wrong spell data in the module's `register_hotfixes()` (API: `engine/dbc/dbc.hpp:280-282`),
  not by multiplying in a constructor:
  ```cpp
  hotfix::register_effect( "Rogue", "2026-12-01", "What changed and why", effect_id )
      .field( "base_value" )
      .operation( hotfix::HOTFIX_SET )
      .modifier( new_value )
      .verification_value( old_value );
  ```
  Examples: retail-dh:13147-13166 and retail-rogue:11914-11921. `verification_value` warns when the
  data changes under you. Use `register_spell` or `register_power` for spell or power fields.
- An unexplained multiplier, with no wrong data field to point to, is a hardcoded constant with
  evidence, not a hotfix.
- In-game behaviour that is probably a bug goes behind `p()->bugs` (`player/player.hpp:121`), with
  a dated comment (retail-rogue:2908-2933).

## Comments

- Comment mechanics that aren't obvious. For anything measured or bugged, add the date and what was
  observed: `// 2026-03-07 -- Shadow Blades CP multiplier is now done via modifiers`
  (retail-rogue:2138, `sc_paladin.cpp:988`).
- Comment hardcoded numbers with their source and a date (CodingGuidelines).
- Use `// TODO: ...` for unfinished work and `// TOCHECK: ...` for an unverified assumption
  (retail-dh:3454).
- Forever-specific notes use the fork's prefixes:
  - `// TODO Forever: ...` (`engine/action/action.cpp:1412`);
  - `// Forever: ...` (`engine/action/attack.cpp:134`).
- Mark unimplemented talents `// NYI` on their member (retail-druid:898).
- Put a section banner above each ability: `// Fan of Knives =====...` (retail-rogue:4390).

## Anti-patterns

- Hardcoding a value that spell data has, such as a duration, coefficient or proc chance.
- Calling `find_spell( id )` in a per-hit path.
- Hardcoding a number with no comment, or with an evidence comment that has no date.
- Applying an effect in `composite_*` when `parse_effects` would do it, or applying it twice: once
  through the passive parser and once by hand without `deregister_passive_spell`.
- Overriding `combat_begin()` to apply starting buffs.
- Hand-written stealth or stealth-break rules when the spell's attributes already say.
- Unprefixed player options, or options kept as loose members.
- Parsing `options_str` yourself.
- Mixing a reformat with a logic change.
- Copying a whole helper from another module (they say "yoink") without saying so in a comment.

## How this fork differs from upstream

- **Combat logs settle numbers.** `logcheck/` (see `logcheck/README.md`) compares the module's damage
  with a Forever combat log.
  - Check a new or changed ability against a log before you call it done.
  - When Forever disagrees with the spell data, the code says so in a comment, with the evidence:
    rank, level, sample size, and the log's date. Example: the Instant Poison comment in
    `sc_rogue.cpp`.
  - Open questions go in `issues/000-unknowns.md`, which points to the code; don't leave them only
    as TODOs.
- **No links or pings to upstream.** In code, comments, `issues/` and commit messages, never write
  `owner/repo#N`, a bare `#N` that GitHub would autolink, or `@name`. Write it in plain words
  ("upstream issue 46"). See `issues/README.md`.
- This is an unofficial, AI-assisted fork (README). Don't present changes as SimulationCraft's.
- Commit subjects follow the fork's history (`Rogue: add Garrote and a minimal stealth`). Upstream
  uses `[Rogue] add ...`.
