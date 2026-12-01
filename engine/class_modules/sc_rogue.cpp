// ==========================================================================
// Dedmonwakeen's DPS-DPM Simulator.
// Send questions to natehieter@gmail.com
// ==========================================================================

#include "action/parse_effects.hpp"
#include "class_modules/apl/rogue.hpp"

#include "simulationcraft.hpp"

namespace
{  // UNNAMED NAMESPACE

// ==========================================================================
// Hardcoded constants not found in spell data
// ==========================================================================

// Attack power per tick or per combo point for Eviscerate, Rupture and Garrote. 2026-12-01 --
// fits every logged hit and tick at levels 40-43: Rupture ranks 3-4, Garrote ranks 3-4,
// Eviscerate ranks 4 and 6 at 1-5 points.
static constexpr double FINISHER_AP_COEFF = 0.03;

// Seconds each combo point adds to Rupture and Slice and Dice (the tooltips' tables; the
// spell data has only the base duration, 6 s for both).
static constexpr double RUPTURE_DURATION_PER_CP       = 2.0;
static constexpr double SLICE_AND_DICE_DURATION_PER_CP = 3.0;

// Share of the energy still spent when an ability flagged "Discount Power On Miss" misses,
// is dodged or parried. Betty's logs: missed Sinister Strikes cost 9 ± 1 of 40, missed
// Eviscerates 5 ± 2 of 20. Riposte has no flag, and its misses cost the full 10. Openers
// are untested; see issues/000-unknowns.md.
static constexpr double MISSED_ATTACK_COST = 0.2;

// Instant Poison hits harder than its spell data. 2026-12-01 -- rank 3 (33, 24% spread)
// averages 36.5 after truncation and tops out at 41, over 317 procs at level 42, whatever the
// attack power or mob level. Cause unknown; see issues/000-unknowns.md.
static constexpr double INSTANT_POISON_MULTIPLIER = 1.12;

struct rogue_t;

struct rogue_td_t : public actor_target_data_t
{
  // Combo points belong to the target they were generated on
  int combo_points = 0;

  struct debuffs_t
  {
    stat_buff_t* expose_armor = nullptr;
  } debuffs;

  rogue_td_t( player_t& target, rogue_t& p );
};

struct rogue_t final : public parse_player_effects_t
{
  rogue_t( sim_t* sim, util::string_view name, race_e r = RACE_NONE ) : parse_player_effects_t( sim, ROGUE, name, r )
  {
  }

  resource_e primary_resource() const override
  {
    return RESOURCE_ENERGY;
  }

  void create_options() override;
  void init_base_stats() override;
  void create_buffs() override;
  void init_spells() override;
  void create_actions() override;

  action_t* create_action( util::string_view name, util::string_view options_str ) override;
  void init_action_list() override;

  void parse_action_effects( action_t* );
  void trigger_hack_and_slash( const action_t*, const action_state_t* );
  void trigger_blade_flurry( const action_t*, const action_state_t* );
  void trigger_poison( const action_t*, const action_state_t* );
  action_t* create_poison( util::string_view option, std::string_view name );

  struct options_t
  {
    // Weapon poisons ("rogue.main_hand_poison=instant_poison_3"; without a rank, the highest
    // the level allows).
    std::string main_hand_poison;
    std::string off_hand_poison;
  } options;

  // Background actions procced by other actions.
  struct actives_t
  {
    action_t* main_hand_poison = nullptr;
    action_t* off_hand_poison  = nullptr;
    action_t* hack_and_slash   = nullptr;
    action_t* blade_flurry     = nullptr;
  } active;

  struct cooldowns_t
  {
    cooldown_t* hack_and_slash_icd = nullptr;
  } cooldown;

  struct spells_t
  {
    const spell_data_t* stealth             = spell_data_t::nil();
    const spell_data_t* poised              = spell_data_t::nil();
    const spell_data_t* instant_poison_coat = spell_data_t::nil();  // the weapon coating: proc chance
  } spell;

  std::string default_potion() const override
  {
    return rogue_apl::potion( this );
  }
  std::string default_flask() const override
  {
    return rogue_apl::flask( this );
  }
  std::string default_food() const override
  {
    return rogue_apl::food( this );
  }

  static constexpr int max_combo_points = 5;
  // Target that currently holds the player's combo points
  player_t* combo_target = nullptr;

  int combo_points( player_t* t ) const;
  void gain_combo_points( player_t* t, int amount, gain_t* g );
  void spend_combo_points( player_t* t, gain_t* g );

  target_specific_t<rogue_td_t> target_data;
  rogue_td_t* get_target_data( player_t* target ) const override
  {
    assert( target );
    rogue_td_t*& td = target_data[ target ];
    if ( !td )
      td = new rogue_td_t( *target, const_cast<rogue_t&>( *this ) );

    return td;
  }

  struct talents_t
  {
    // Assassination
    // Row 1
    player_talent_t improved_gouge;
    player_talent_t remorseless_attacks;
    player_talent_t malice;
    // Row 2
    player_talent_t ruthlessness;
    player_talent_t improved_expose_armor;
    player_talent_t improved_slice_and_dice;
    // Row 3
    player_talent_t vigor;
    player_talent_t blood_spatter;
    player_talent_t lethality;
    // Row 4
    player_talent_t vile_poisons;
    player_talent_t cold_blood;
    player_talent_t improved_poisons;
    // Row 5
    player_talent_t relentless_strikes;
    player_talent_t venom;
    player_talent_t improved_kidney_shot;
    // Row 6
    player_talent_t seal_fate;
    // Row 7
    player_talent_t mutilate;

    // Combat
    // Row 1
    player_talent_t coup_de_grace;
    player_talent_t efficient_strikes;
    player_talent_t lightning_reflexes;
    // Row 2
    player_talent_t puncturing_wounds;
    player_talent_t deflection;
    player_talent_t precision;
    player_talent_t improved_sprint;
    // Row 3
    player_talent_t endurance;
    player_talent_t riposte;
    player_talent_t composure;
    // Row 4
    player_talent_t improved_kick;
    player_talent_t flawless_execution;
    player_talent_t weapon_expertise;
    player_talent_t aggression;
    // Row 5
    player_talent_t dual_wield_specialization;
    player_talent_t blade_flurry;
    player_talent_t hack_and_slash;
    // Row 6
    player_talent_t flash_of_steel;
    // Row 7
    player_talent_t adrenaline_rush;

    // Subtlety
    // Row 1
    player_talent_t setup;
    player_talent_t master_of_deception;
    player_talent_t opportunity;
    // Row 2
    player_talent_t dirty_deeds;
    player_talent_t camouflage;
    player_talent_t improved_ambush;
    player_talent_t dirty_tricks;
    // Row 3
    player_talent_t initiative;
    player_talent_t premeditation;
    player_talent_t serrated_blades;
    // Row 4
    player_talent_t elusiveness;
    player_talent_t ghostly_strike;
    player_talent_t quick_getaway;
    // Row 5
    player_talent_t heightened_senses;
    player_talent_t preparation;
    player_talent_t hemorrhage;
    // Row 6
    player_talent_t boot_knife;
    // Row 7
    player_talent_t death_mark;
  } talent;

  struct buffs_t
  {
    buff_t* slice_and_dice  = nullptr;
    buff_t* stealth         = nullptr;
    buff_t* poised          = nullptr;
    buff_t* blade_flurry    = nullptr;
    buff_t* adrenaline_rush = nullptr;
  } buff;

  struct
  {
    spell_ranks_t sinister_strike;
    spell_ranks_t backstab;
    spell_ranks_t eviscerate;
    spell_ranks_t slice_and_dice;
    spell_ranks_t rupture;
    spell_ranks_t garrote;
    spell_ranks_t shank;
    spell_ranks_t instant_poison;
    spell_ranks_t ambush;
    spell_ranks_t expose_armor;
    spell_ranks_t cheap_shot;
    spell_ranks_t vanish;
  } rank;
};

rogue_td_t::rogue_td_t( player_t& target, rogue_t& p ) : actor_target_data_t( &target, &p )
{
  // Every rank lasts 30 s. The armor it takes off is set by each cast.
  debuffs.expose_armor = make_buff<stat_buff_t>( *this, "expose_armor", p.rank.expose_armor.find_rank( 1 )->spell() );
  debuffs.expose_armor->set_stat( STAT_ARMOR, 0 );
}

// The spell for a rank a profile asks for, since players skip ranks they don't use. A rank
// that doesn't exist or is above the player's level is an error, not a quiet fallback.
const spell_data_t* rank_spell( spell_ranks_t& ranks, int rank )
{
  const char* name = ranks.find_rank( 1 )->spell()->name_cstr();
  if ( rank < 1 || static_cast<size_t>( rank ) > ranks.ranks.size() )
    throw std::invalid_argument( fmt::format( "{} has ranks 1 to {}, not {}.", name, ranks.ranks.size(), rank ) );

  const spell_data_t* spell = ranks.find_rank( rank )->spell();
  if ( !spell->ok() )
    throw std::invalid_argument(
        fmt::format( "{} rank {} isn't usable at level {}.", name, rank, ranks.player->true_level ) );
  return spell;
}

// The spell for an action's rank option ("backstab,rank=2"); without one, the highest rank the
// level allows.
const spell_data_t* option_rank_spell( spell_ranks_t& ranks, util::string_view options_str )
{
  for ( auto opt : util::string_split<util::string_view>( options_str, "," ) )
  {
    if ( util::starts_with( opt, "rank=" ) )
      return rank_spell( ranks, util::to_int( opt.substr( 5 ) ) );
  }
  return ranks.find_rank()->spell();
}

template <class Base>
struct rogue_action_t : public parse_action_effects_t<Base>
{
  template <typename... Args>
  rogue_action_t( Args&&... args ) : ab( std::forward<Args>( args )... )
  {
    // Read by option_rank_spell before construction; registered so parse_options accepts it.
    ab::add_option( opt_int( "rank", rank_option ) );
    if ( ab::data().ok() )
      p()->parse_action_effects( this );
  }

  rogue_t* p()
  {
    return debug_cast<rogue_t*>( this->player );
  }

  const rogue_t* p() const
  {
    return debug_cast<const rogue_t*>( this->player );
  }

  double gain_energize_resource( resource_e resource_type, double amount, gain_t* g ) override
  {
    if ( resource_type == RESOURCE_COMBO_POINT )
    {
      this->p()->gain_combo_points( this->target, static_cast<int>( amount ), g );
    }

    return ab::gain_energize_resource( resource_type, amount, g );
  }

  std::unique_ptr<expr_t> create_expression( util::string_view name ) override
  {
    if ( name == "combo_points" )
      return make_fn_expr( name, [ this ]() { return this->p()->combo_points( this->target ); } );

    return ab::create_expression( name );
  }

  // Stealth openers need stealth.
  bool ready() override
  {
    if ( this->data().flags( SX_REQ_STEALTH ) && !p()->buff.stealth->check() )
      return false;

    return ab::ready();
  }

  // Abilities break stealth unless their spell says otherwise, and any ability uses up Poised
  // (even Pick Pocket and Distract in the logs). Some, like Vanish, also stop auto attacks.
  void execute() override
  {
    ab::execute();

    if ( !this->data().flags( SX_NO_STEALTH_BREAK ) )
      p()->buff.stealth->expire();
    if ( !this->background )
      p()->buff.poised->expire();
    if ( this->data().flags( SX_CANCEL_AUTO_ATTACK ) )
      this->player->cancel_auto_attacks();
  }

  // Hack and Slash gives each weapon type its own bonus. Dagger and fist: crit.
  double composite_crit_chance() const override
  {
    double c = ab::composite_crit_chance();
    if ( this->weapon && ( this->weapon->type == WEAPON_DAGGER || this->weapon->type == WEAPON_FIST ) )
      c += p()->talent.hack_and_slash->effectN( 1 ).percent();
    return c;
  }

  // Mace: ignores some of the target's armor.
  double composite_target_armor( const action_state_t* s ) const override
  {
    double armor = ab::composite_target_armor( s );
    if ( this->weapon && this->weapon->type == WEAPON_MACE )
      armor *= 1.0 - p()->talent.hack_and_slash->effectN( 2 ).percent();
    return armor;
  }

  // A landed weapon hit can proc Hack and Slash and its weapon's poison.
  void impact( action_state_t* s ) override
  {
    ab::impact( s );

    if ( this->weapon && this->result_is_hit( s->result ) && s->result_amount > 0 )
    {
      p()->trigger_hack_and_slash( this, s );
      p()->trigger_poison( this, s );
    }

    if ( s->result_type == result_amount_type::DMG_DIRECT && s->result_amount > 0 &&
         this->get_school() == SCHOOL_PHYSICAL )
      p()->trigger_blade_flurry( this, s );
  }

  // A flagged ability that misses costs only part of its energy.
  bool discounted_miss() const
  {
    return this->data().flags( SX_DISCOUNT_ON_MISS ) && this->result_is_miss( this->execute_state->result );
  }

  void consume_resource() override
  {
    if ( !discounted_miss() )
    {
      ab::consume_resource();
      return;
    }

    resource_e cr            = this->current_resource();
    this->last_resource_cost = this->cost() * MISSED_ATTACK_COST;
    this->player->resource_loss( cr, this->last_resource_cost, nullptr, this );
    this->sim->print_log( "{} consumes {} {} for {} ({})", *this->player, this->last_resource_cost, cr, *this,
                          this->player->resources.current[ cr ] );
    this->stats->consume_resource( cr, this->last_resource_cost );
  }

protected:
  int rank_option = 0;

  /// typedef for rogue_action_t<action_base_t>
  using base_t = rogue_action_t<Base>;

private:
  /// typedef for the templated action type, eg. spell_t, attack_t, heal_t
  using ab = parse_action_effects_t<Base>;
};

using rogue_attack_t = rogue_action_t<melee_attack_t>;
using rogue_spell_t  = rogue_action_t<spell_t>;

// Instant Poison's proc.
struct instant_poison_t : public rogue_spell_t
{
  instant_poison_t( std::string_view name, rogue_t* p, const spell_data_t* s ) : rogue_spell_t( name, p, s )
  {
    background = proc = true;
    may_crit          = true;
    base_multiplier *= INSTANT_POISON_MULTIPLIER;
  }
};

struct rogue_combo_attack_t : public rogue_attack_t
{
  rogue_combo_attack_t( std::string_view n, rogue_t* player, const spell_data_t* s ) : rogue_attack_t( n, player, s )
  {
  }

  bool ready() override
  {
    if ( p()->combo_points( target ) < 1 )
      return false;

    return rogue_attack_t::ready();
  }

  void execute() override
  {
    combo_points = p()->combo_points( target );

    rogue_attack_t::execute();
  }

  void consume_resource() override
  {
    rogue_attack_t::consume_resource();

    if ( !discounted_miss() )
      p()->spend_combo_points( target, gain );
  }

protected:
  int combo_points = 0;
};

// Abilities

// One plain swing of a weapon. Hack and Slash's extra attack is one of these on the main hand,
// which leaves the swing timer alone.
struct rogue_melee_t : public rogue_attack_t
{
  rogue_melee_t( std::string_view name, rogue_t* p, weapon_t& w ) : rogue_attack_t( name, p, spell_data_t::nil() )
  {
    background = may_glance = may_crit = may_miss = may_dodge = may_parry = true;
    special           = false;
    trigger_gcd       = 0_ms;
    school            = SCHOOL_PHYSICAL;
    weapon            = &w;
    weapon_multiplier = 1.0;

    // Dual-wielded white swings miss 19% more often, as in retail's modules. The logs' white
    // swings missed 18-20% in both hands, against 5% base less Precision's 3%.
    if ( p->dual_wield() )
      base_hit -= 0.19;
  }
};

// Auto attack swings (the engine's white_swing_t, as a rogue action so Hack and Slash sees them).
struct rogue_white_swing_t : public rogue_melee_t
{
  rogue_white_swing_t( std::string_view name, weapon_t& w, action_t* parent )
    : rogue_melee_t( name, debug_cast<rogue_t*>( parent->player ), w )
  {
    repeating = allow_class_ability_procs = not_a_proc = true;
    base_execute_time = w.swing_time;

    player->melee_attacks[ w.slot ] = this;
    parent->add_child( this );
  }
};

struct rogue_auto_attack_t : public auto_attack_t
{
  rogue_auto_attack_t( rogue_t* p, util::string_view options_str ) : auto_attack_t( options_str, p )
  {
    parse_options( options_str );

    p->main_hand_attack = new rogue_white_swing_t( "main_hand", p->equipped_weapons[ SLOT_MAIN_HAND ], this );
    if ( p->equipped_weapons[ SLOT_OFF_HAND ].type == WEAPON_NONE )
      p->melee_attacks.erase( SLOT_OFF_HAND );
    else
      p->off_hand_attack = new rogue_white_swing_t( "off_hand", p->equipped_weapons[ SLOT_OFF_HAND ], this );

    if ( p->talent.hack_and_slash.ok() && !p->active.hack_and_slash )
      p->active.hack_and_slash = new rogue_melee_t( "hack_and_slash", p, p->equipped_weapons[ SLOT_MAIN_HAND ] );

    if ( !p->active.main_hand_poison )
      p->active.main_hand_poison = p->create_poison( p->options.main_hand_poison, "instant_poison" );
    if ( !p->active.off_hand_poison && p->off_hand_attack )
      p->active.off_hand_poison = p->create_poison( p->options.off_hand_poison, "instant_poison_off_hand" );
  }

  void execute() override
  {
    auto_attack_t::execute();

    debug_cast<rogue_t*>( player )->buff.stealth->expire();
  }
};

struct sinister_strike_t : public rogue_attack_t
{
  sinister_strike_t( rogue_t* player, util::string_view options_str )
    : rogue_attack_t( "sinister_strike", player, option_rank_spell( player->rank.sinister_strike, options_str ) )
  {
    parse_options( options_str );
  }
};

struct backstab_t : public rogue_attack_t
{
  backstab_t( rogue_t* player, util::string_view options_str )
    : rogue_attack_t( "backstab", player, option_rank_spell( player->rank.backstab, options_str ) )
  {
    parse_options( options_str );
  }

  bool ready() override
  {
    return base_t::ready() && player->position() == POSITION_BACK;
  }
};

// Opener: stealthed, behind, dagger in the main hand. 250% of (normalized weapon damage +
// a flat bonus); the tooltip's "plus 125" for rank 3 is its 50 × 250%.
struct ambush_t : public rogue_attack_t
{
  ambush_t( rogue_t* player, util::string_view options_str )
    : rogue_attack_t( "ambush", player, option_rank_spell( player->rank.ambush, options_str ) )
  {
    parse_options( options_str );
  }

  bool ready() override
  {
    return player->position() == POSITION_BACK && rogue_attack_t::ready();
  }
};

struct eviscerate_t : public rogue_combo_attack_t
{
  eviscerate_t( rogue_t* player, util::string_view options_str )
    : rogue_combo_attack_t( "eviscerate", player, option_rank_spell( player->rank.eviscerate, options_str ) )
  {
    parse_options( options_str );

    amount_delta           = 0.0;  // combo point damage is flat so we handle spread in base_da_min/max
    spell_power_mod.direct = 0.0;  // nullify the 1 from spell data
  }

  double cp_bonus() const
  {
    return combo_points * data().effectN( 1 ).pp_combo_points();
  }

  double attack_direct_power_coefficient( const action_state_t* ) const override
  {
    return FINISHER_AP_COEFF * combo_points;
  }

  // Eviscerate doesn't apply the base damage spread to the extra damage from combo points

  double base_da_min( const action_state_t* ) const override
  {
    const auto& e = data().effectN( 1 );
    return e.base_value() * ( 1 - e.m_delta() / 2 ) + cp_bonus();
  }

  double base_da_max( const action_state_t* ) const override
  {
    const auto& e = data().effectN( 1 );
    return e.base_value() * ( 1 + e.m_delta() / 2 ) + cp_bonus();
  }
};

// Forever: ticks every 2 s for 6 s + 2 s per combo point. Each tick is base + per point x
// points + 3% of attack power. Bleed: no armor. Measured on rank 2 at levels 40-42.
struct rupture_t : public rogue_combo_attack_t
{
  rupture_t( rogue_t* player, util::string_view options_str )
    : rogue_combo_attack_t( "rupture", player, option_rank_spell( player->rank.rupture, options_str ) )
  {
    parse_options( options_str );
    dot_behavior = DOT_CLIP;  // recasting restarts the bleed, as the druid and warrior modules model Rip and Rend

    spell_power_mod.tick = 0.0;
  }

  double base_ta( const action_state_t* s ) const override
  {
    return rogue_combo_attack_t::base_ta( s ) + combo_points * data().effectN( 1 ).pp_combo_points();
  }

  double attack_tick_power_coefficient( const action_state_t* ) const override
  {
    return FINISHER_AP_COEFF;
  }

  // The spell's duration, with any talent modifiers, is the base before combo points.
  timespan_t composite_dot_duration( const action_state_t* s ) const override
  {
    return rogue_combo_attack_t::composite_dot_duration( s ) +
           timespan_t::from_seconds( RUPTURE_DURATION_PER_CP * combo_points );
  }
};

// Opener: needs stealth and to be behind. Ticks every 3 s for 18 s, each tick base + 3% of
// attack power. Bleed: no armor. Measured on ranks 3 and 4 at levels 40-43.
struct garrote_t : public rogue_attack_t
{
  garrote_t( rogue_t* player, util::string_view options_str )
    : rogue_attack_t( "garrote", player, option_rank_spell( player->rank.garrote, options_str ) )
  {
    parse_options( options_str );
    dot_behavior = DOT_CLIP;  // recasting restarts the bleed, as the druid and warrior modules model Rip and Rend

    spell_power_mod.tick = 0.0;
  }

  double attack_tick_power_coefficient( const action_state_t* ) const override
  {
    return FINISHER_AP_COEFF;
  }

  bool ready() override
  {
    return player->position() == POSITION_BACK && rogue_attack_t::ready();
  }
};

// Opener: needs stealth, not position. No damage: a 4 s stun and 2 combo points, from the spell
// data. It can't be dodged or parried (No Active Defense). 2026-12-01 -- 172 casts in Betty's
// logs, none missed outright (one evade, two immune), and it cost 40 with Poised.
struct cheap_shot_t : public rogue_attack_t
{
  cheap_shot_t( rogue_t* player, util::string_view options_str )
    : rogue_attack_t( "cheap_shot", player, option_rank_spell( player->rank.cheap_shot, options_str ) )
  {
    parse_options( options_str );
  }
};

// Forever: an off-hand strike that gives energy back (more with Flash of Steel).
struct shank_t : public rogue_attack_t
{
  shank_t( rogue_t* player, util::string_view options_str )
    : rogue_attack_t( "shank", player, option_rank_spell( player->rank.shank, options_str ) )
  {
    parse_options( options_str );

    weapon = &( player->equipped_weapons[ SLOT_OFF_HAND ] );
  }
};

// Blade Flurry ============================================================

// 15 s of faster melee swings (the buff's aura), and each landed hit also strikes a second
// target; see trigger_blade_flurry.
struct blade_flurry_t : public rogue_spell_t
{
  blade_flurry_t( rogue_t* player, util::string_view options_str )
    : rogue_spell_t( "blade_flurry", player, player->talent.blade_flurry )
  {
    parse_options( options_str );
    harmful = false;
  }

  void execute() override
  {
    rogue_spell_t::execute();

    p()->buff.blade_flurry->trigger();
  }
};

// The copy on the second target: the hit's final damage again, with no roll, multiplier or
// armor of its own. 2026-12-01 -- 655 copies (spell 1230700, not in SimC's data) in Betty's
// logs, always on another mob: copy over original has median 1.00, quartiles 0.98-1.01. Her
// mobs had similar armor, so whether the second target's armor applies is untested.
struct blade_flurry_attack_t : public rogue_attack_t
{
  blade_flurry_attack_t( rogue_t* player ) : rogue_attack_t( "blade_flurry_attack", player, spell_data_t::nil() )
  {
    background    = true;
    callbacks     = false;
    ignores_armor = true;
    school        = SCHOOL_PHYSICAL;
    trigger_gcd   = 0_ms;

    may_miss = may_dodge = may_parry = may_block = may_glance = may_crit = false;
  }

  double composite_da_multiplier( const action_state_t* ) const override
  {
    return 1.0;
  }

  double composite_target_multiplier( player_t* ) const override
  {
    return 1.0;
  }
};

// Vanish ==================================================================

// Back into stealth mid-fight, so a long fight can open a second time. The rotation's
// auto_attack line restarts the swings, breaking stealth, so list the opener before it. Poised
// comes back too when energy is full. 2026-12-01 -- Betty vanished at 100/100 energy, got Poised
// 0.5 s later, and the Garrote after it cost 30. Whether Poised also comes when energy fills up
// later, while still stealthed, is untested.
struct vanish_t : public rogue_spell_t
{
  vanish_t( rogue_t* player, util::string_view options_str )
    : rogue_spell_t( "vanish", player, option_rank_spell( player->rank.vanish, options_str ) )
  {
    parse_options( options_str );
    harmful = false;
  }

  void execute() override
  {
    rogue_spell_t::execute();

    p()->buff.stealth->trigger();
    if ( player->resources.current[ RESOURCE_ENERGY ] >= player->resources.max[ RESOURCE_ENERGY ] )
      p()->buff.poised->trigger();
  }
};

// Adrenaline Rush =========================================================

// 15 s of doubled energy regeneration (the buff's aura).
struct adrenaline_rush_t : public rogue_spell_t
{
  adrenaline_rush_t( rogue_t* player, util::string_view options_str )
    : rogue_spell_t( "adrenaline_rush", player, player->talent.adrenaline_rush )
  {
    parse_options( options_str );
    harmful = false;
  }

  void execute() override
  {
    rogue_spell_t::execute();

    p()->buff.adrenaline_rush->trigger();
  }
};

// The armor the strongest Sunder Armor on the target (the raid debuff or a warrior's) takes off now.
double sunder_armor_reduction( const player_t* target )
{
  double reduction = 0;
  for ( const buff_t* b : target->buff_list )
  {
    auto sunder = dynamic_cast<const stat_buff_t*>( b );
    if ( !sunder || sunder->name_str != "sunder_armor" || !sunder->check() )
      continue;
    for ( const auto& stat : sunder->stats )
      if ( stat.stat == STAT_ARMOR )
        reduction = std::max( reduction, -stat.current_value );
  }
  return reduction;
}

// Finisher: takes the rank's armor per combo point off the target for 30 s. 2026-12-01 -- the
// combat log's target armor fell by exactly 5 x 90 (rank 1) and 5 x 180 (rank 2) at 5 points,
// and came back when it ended.
//
// Assumed, not measured: it doesn't stack with Sunder Armor, like other debuffs of one kind. The
// stronger counts: a cast that wouldn't beat the Sunder on the target fails, and one that does
// adds only the difference. Checked at each cast, not when a Sunder changes later.
struct expose_armor_t : public rogue_combo_attack_t
{
  expose_armor_t( rogue_t* player, util::string_view options_str )
    : rogue_combo_attack_t( "expose_armor", player, option_rank_spell( player->rank.expose_armor, options_str ) )
  {
    parse_options( options_str );
  }

  double armor_reduction( int points ) const
  {
    return -data().effectN( 1 ).pp_combo_points() * points;
  }

  bool ready() override
  {
    if ( armor_reduction( p()->combo_points( target ) ) <= sunder_armor_reduction( target ) )
      return false;
    return rogue_combo_attack_t::ready();
  }

  void impact( action_state_t* s ) override
  {
    rogue_combo_attack_t::impact( s );

    if ( !result_is_hit( s->result ) )
      return;

    // A new cast replaces the old one, whatever its points.
    auto debuff = p()->get_target_data( s->target )->debuffs.expose_armor;
    debuff->expire();
    double extra = armor_reduction( combo_points ) - sunder_armor_reduction( s->target );
    if ( extra <= 0 )
      return;
    debuff->stats.front().amount = -extra;
    debuff->trigger();
  }

  // Improved Expose Armor (Forever): a cast at 5 points refunds 1 or 2 of them. From the spell
  // data; not seen in a log yet.
  void consume_resource() override
  {
    rogue_combo_attack_t::consume_resource();

    const auto& talent = p()->talent.improved_expose_armor;
    if ( talent.ok() && !discounted_miss() && combo_points == talent->effectN( 3 ).base_value() )
      p()->gain_combo_points( target, as<int>( talent->effectN( 2 ).base_value() ), nullptr );
  }
};

struct slice_and_dice_t : public rogue_combo_attack_t
{
  slice_and_dice_t( rogue_t* player, util::string_view options_str )
    : rogue_combo_attack_t( "slice_and_dice", player, option_rank_spell( player->rank.slice_and_dice, options_str ) )
  {
    parse_options( options_str );
    harmful = false;
  }

  timespan_t get_triggered_duration( const int cp )
  {
    return ( timespan_t::from_seconds( SLICE_AND_DICE_DURATION_PER_CP * cp ) +
             p()->buff.slice_and_dice->data().duration() ) *
           ( 1.0 + p()->talent.improved_slice_and_dice->effectN( 1 ).percent() );
  }

  void execute() override
  {
    rogue_combo_attack_t::execute();

    p()->buff.slice_and_dice->trigger( get_triggered_duration( combo_points ) );
  }
};

void rogue_t::create_options()
{
  parse_player_effects_t::create_options();

  add_option( opt_string( "rogue.main_hand_poison", options.main_hand_poison ) );
  add_option( opt_string( "rogue.off_hand_poison", options.off_hand_poison ) );
}

void rogue_t::init_base_stats()
{
  base.attack_power_per_strength = 1.0;
  base.attack_power_per_agility  = 1.0;

  parse_player_effects_t::init_base_stats();

  // TODO - can this base stuff be moved into core?

  base.all_crit          = 0.0;
  base.spell_crit_chance = 0.0;

  base.dodge_per_agility = 2.0 * base.attack_crit_per_agility;
  auto base_dodge =
      ( dbc->race_base( race ).agility + dbc->attribute_base( type, level() ).agility ) * base.dodge_per_agility;

  base.attack_crit_chance = get_passive_player_value( 0.0, "attack_crit" );
  base.parry              = get_passive_player_value( 0.0, "parry" );
  base.dodge              = get_passive_player_value( base_dodge, "dodge" );

  base.stats.attack_power = 2.0 * level() - 20.0;
}

void rogue_t::create_buffs()
{
  buff.slice_and_dice = make_buff( this, "slice_and_dice", rank.slice_and_dice.find_rank()->spell() )
                            ->set_constant_behavior( buff_constant_behavior::NEVER_CONSTANT );

  parse_effects( buff.slice_and_dice );

  // Every fight starts in stealth; most abilities break it. Vanish brings it back, so the buff
  // mustn't copy the Stealth ability's cooldown.
  buff.stealth = make_buff( this, "stealth", spell.stealth )->set_cooldown( 0_ms );
  register_precombat_begin( buff.stealth );

  // Out of combat at full energy, so every fight starts with it.
  buff.poised = make_buff( this, "poised", spell.poised );
  register_precombat_begin( buff.poised );

  // Their actions own the cooldowns; the buffs would otherwise copy them from the spell.
  buff.blade_flurry = make_buff( this, "blade_flurry", talent.blade_flurry )->set_cooldown( 0_ms );
  parse_effects( buff.blade_flurry );

  buff.adrenaline_rush = make_buff( this, "adrenaline_rush", talent.adrenaline_rush )->set_cooldown( 0_ms );
  parse_effects( buff.adrenaline_rush );

  cooldown.hack_and_slash_icd = get_cooldown( "hack_and_slash_icd" );

  parse_player_effects_t::create_buffs();
}

void rogue_t::init_spells()
{
  parse_player_effects_t::init_spells();

  spell.stealth             = find_spell( 1784 );
  spell.poised              = find_spell( 1328826 );
  spell.instant_poison_coat = find_spell( 8679 );

  rank.sinister_strike = {
      this,
      spell_container_t().set_spell( 1752 ),
      spell_container_t().set_spell( 1757 ),
      spell_container_t().set_spell( 1758 ),
      spell_container_t().set_spell( 1759 ),
      spell_container_t().set_spell( 1760 ),
      spell_container_t().set_spell( 8621 ),
      spell_container_t().set_spell( 11293 ),
      spell_container_t().set_spell( 11294 ),
  };

  rank.eviscerate = {
      this,
      spell_container_t().set_spell( 2098 ),
      spell_container_t().set_spell( 6760 ),
      spell_container_t().set_spell( 6761 ),
      spell_container_t().set_spell( 6762 ),
      spell_container_t().set_spell( 8623 ),
      spell_container_t().set_spell( 8624 ),
      spell_container_t().set_spell( 11299 ),
      spell_container_t().set_spell( 11300 ),
      spell_container_t().set_spell( 31016 ),
  };

  rank.backstab = {
      this,
      spell_container_t().set_spell( 53 ),
      spell_container_t().set_spell( 2589 ),
      spell_container_t().set_spell( 2590 ),
      spell_container_t().set_spell( 2591 ),
      spell_container_t().set_spell( 8721 ),
      spell_container_t().set_spell( 11279 ),
      spell_container_t().set_spell( 11280 ),
      spell_container_t().set_spell( 11281 ),
      spell_container_t().set_spell( 25300 ),
  };

  rank.slice_and_dice = { this, spell_container_t().set_spell( 5171 ), spell_container_t().set_spell( 6774 ) };

  rank.rupture = {
      this,
      spell_container_t().set_spell( 1943 ),
      spell_container_t().set_spell( 8639 ),
      spell_container_t().set_spell( 8640 ),
      spell_container_t().set_spell( 11273 ),
      spell_container_t().set_spell( 11274 ),
      spell_container_t().set_spell( 11275 ),
  };

  rank.garrote = {
      this,
      spell_container_t().set_spell( 703 ),
      spell_container_t().set_spell( 8631 ),
      spell_container_t().set_spell( 8632 ),
      spell_container_t().set_spell( 8633 ),
      spell_container_t().set_spell( 11289 ),
      spell_container_t().set_spell( 11290 ),
  };

  rank.expose_armor = {
      this,
      spell_container_t().set_spell( 8647 ),
      spell_container_t().set_spell( 8649 ),
      spell_container_t().set_spell( 8650 ),
      spell_container_t().set_spell( 11197 ),
      spell_container_t().set_spell( 11198 ),
  };

  rank.ambush = {
      this,
      spell_container_t().set_spell( 8676 ),
      spell_container_t().set_spell( 8724 ),
      spell_container_t().set_spell( 8725 ),
      spell_container_t().set_spell( 11267 ),
      spell_container_t().set_spell( 11268 ),
      spell_container_t().set_spell( 11269 ),
  };

  rank.cheap_shot = { this, spell_container_t().set_spell( 1833 ) };

  rank.vanish = { this, spell_container_t().set_spell( 1856 ), spell_container_t().set_spell( 1857 ) };

  rank.shank = { this, spell_container_t().set_spell( 1329283 ), spell_container_t().set_spell( 1329549 ) };

  rank.instant_poison = {
      this,
      spell_container_t().set_spell( 8680 ),
      spell_container_t().set_spell( 8685 ),
      spell_container_t().set_spell( 8689 ),
      spell_container_t().set_spell( 11335 ),
      spell_container_t().set_spell( 11336 ),
      spell_container_t().set_spell( 11337 ),
  };

  parse_all_class_passives();
  parse_all_passive_talents();

  // Assassination
  talent.improved_gouge          = find_talent_spell( talent_tree::CLASS, "Improved Gouge" );
  talent.remorseless_attacks     = find_talent_spell( talent_tree::CLASS, "Remorseless Attacks" );
  talent.malice                  = find_talent_spell( talent_tree::CLASS, "Malice" );
  talent.ruthlessness            = find_talent_spell( talent_tree::CLASS, "Ruthlessness" );
  talent.improved_expose_armor   = find_talent_spell( talent_tree::CLASS, "Improved Expose Armor" );
  talent.improved_slice_and_dice = find_talent_spell( talent_tree::CLASS, "Improved Slice and Dice" );
  talent.vigor                   = find_talent_spell( talent_tree::CLASS, "Vigor" );
  talent.blood_spatter           = find_talent_spell( talent_tree::CLASS, "Blood Spatter" );
  talent.lethality               = find_talent_spell( talent_tree::CLASS, "Lethality" );
  talent.vile_poisons            = find_talent_spell( talent_tree::CLASS, "Vile Poisons" );
  talent.cold_blood              = find_talent_spell( talent_tree::CLASS, "Cold Blood" );
  talent.improved_poisons        = find_talent_spell( talent_tree::CLASS, "Improved Poisons" );
  talent.relentless_strikes      = find_talent_spell( talent_tree::CLASS, "Relentless Strikes" );
  talent.venom                   = find_talent_spell( talent_tree::CLASS, "Venom" );
  talent.improved_kidney_shot    = find_talent_spell( talent_tree::CLASS, "Improved Kidney Shot" );
  talent.seal_fate               = find_talent_spell( talent_tree::CLASS, "Seal Fate" );
  talent.mutilate                = find_talent_spell( talent_tree::CLASS, "Mutilate" );

  // Combat
  talent.coup_de_grace             = find_talent_spell( talent_tree::CLASS, "Coup de Grace" );
  talent.efficient_strikes         = find_talent_spell( talent_tree::CLASS, "Efficient Strikes" );
  talent.lightning_reflexes        = find_talent_spell( talent_tree::CLASS, "Lightning Reflexes" );
  talent.puncturing_wounds         = find_talent_spell( talent_tree::CLASS, "Puncturing Wounds" );
  talent.deflection                = find_talent_spell( talent_tree::CLASS, "Deflection" );
  talent.precision                 = find_talent_spell( talent_tree::CLASS, "Precision" );
  talent.improved_sprint           = find_talent_spell( talent_tree::CLASS, "Improved Sprint" );
  talent.endurance                 = find_talent_spell( talent_tree::CLASS, "Endurance" );
  talent.riposte                   = find_talent_spell( talent_tree::CLASS, "Riposte" );
  talent.composure                 = find_talent_spell( talent_tree::CLASS, "Composure" );
  talent.improved_kick             = find_talent_spell( talent_tree::CLASS, "Improved Kick" );
  talent.flawless_execution        = find_talent_spell( talent_tree::CLASS, "Flawless Execution" );
  talent.weapon_expertise          = find_talent_spell( talent_tree::CLASS, "Weapon Expertise" );
  talent.aggression                = find_talent_spell( talent_tree::CLASS, "Aggression" );
  talent.dual_wield_specialization = find_talent_spell( talent_tree::CLASS, "Dual Wield Specialization" );
  talent.blade_flurry              = find_talent_spell( talent_tree::CLASS, "Blade Flurry" );
  talent.hack_and_slash            = find_talent_spell( talent_tree::CLASS, "Hack and Slash" );
  talent.flash_of_steel            = find_talent_spell( talent_tree::CLASS, "Flash of Steel" );
  talent.adrenaline_rush           = find_talent_spell( talent_tree::CLASS, "Adrenaline Rush" );

  // Subtlety
  talent.setup               = find_talent_spell( talent_tree::CLASS, "Setup" );
  talent.master_of_deception = find_talent_spell( talent_tree::CLASS, "Master of Deception" );
  talent.opportunity         = find_talent_spell( talent_tree::CLASS, "Opportunity" );
  talent.dirty_deeds         = find_talent_spell( talent_tree::CLASS, "Dirty Deeds" );
  talent.camouflage          = find_talent_spell( talent_tree::CLASS, "Camouflage" );
  talent.improved_ambush     = find_talent_spell( talent_tree::CLASS, "Improved Ambush" );
  talent.dirty_tricks        = find_talent_spell( talent_tree::CLASS, "Dirty Tricks" );
  talent.initiative          = find_talent_spell( talent_tree::CLASS, "Initiative" );
  talent.premeditation       = find_talent_spell( talent_tree::CLASS, "Premeditation" );
  talent.serrated_blades     = find_talent_spell( talent_tree::CLASS, "Serrated Blades" );
  talent.elusiveness         = find_talent_spell( talent_tree::CLASS, "Elusiveness" );
  talent.ghostly_strike      = find_talent_spell( talent_tree::CLASS, "Ghostly Strike" );
  talent.quick_getaway       = find_talent_spell( talent_tree::CLASS, "Quick Getaway" );
  talent.heightened_senses   = find_talent_spell( talent_tree::CLASS, "Heightened Senses" );
  talent.preparation         = find_talent_spell( talent_tree::CLASS, "Preparation" );
  talent.hemorrhage          = find_talent_spell( talent_tree::CLASS, "Hemorrhage" );
  talent.boot_knife          = find_talent_spell( talent_tree::CLASS, "Boot Knife" );
  talent.death_mark          = find_talent_spell( talent_tree::CLASS, "Death Mark" );

  // Improved Slice and Dice applies to the total duration, not the base duration
  deregister_passive_spell( talent.improved_slice_and_dice );
}

action_t* rogue_t::create_action( util::string_view name, util::string_view options_str )
{
  if ( name == "auto_attack" )
    return new rogue_auto_attack_t( this, options_str );

  // builders
  if ( name == "sinister_strike" )
    return new sinister_strike_t( this, options_str );
  if ( name == "backstab" )
    return new backstab_t( this, options_str );

  // finishers
  if ( name == "eviscerate" )
    return new eviscerate_t( this, options_str );
  if ( name == "slice_and_dice" )
    return new slice_and_dice_t( this, options_str );
  if ( name == "rupture" )
    return new rupture_t( this, options_str );
  if ( name == "garrote" )
    return new garrote_t( this, options_str );
  if ( name == "ambush" )
    return new ambush_t( this, options_str );
  if ( name == "cheap_shot" )
    return new cheap_shot_t( this, options_str );
  if ( name == "shank" )
    return new shank_t( this, options_str );
  if ( name == "expose_armor" )
    return new expose_armor_t( this, options_str );

  // cooldowns
  if ( name == "blade_flurry" )
    return new blade_flurry_t( this, options_str );
  if ( name == "adrenaline_rush" )
    return new adrenaline_rush_t( this, options_str );
  if ( name == "vanish" )
    return new vanish_t( this, options_str );

  return parse_player_effects_t::create_action( name, options_str );
}

void rogue_t::create_actions()
{
  parse_player_effects_t::create_actions();

  if ( talent.blade_flurry.ok() )
    active.blade_flurry = new blade_flurry_attack_t( this );
}

void rogue_t::init_action_list()
{
  if ( !action_list_str.empty() )
  {
    parse_player_effects_t::init_action_list();
    return;
  }

  clear_action_priority_lists();
  rogue_apl::rogue( this );
  use_default_action_list = true;
  parse_player_effects_t::init_action_list();
}

void rogue_t::parse_action_effects( action_t* action )
{
  auto _a = dynamic_cast<parse_action_base_t*>( action );
  assert( _a );

  // Opener discount: 10 energy, 20 with Composure 2/2 (Garrote 30, Cheap Shot 40 in the logs).
  _a->parse_effects( buff.poised );
}

void rogue_t::trigger_hack_and_slash( const action_t* a, const action_state_t* s )
{
  if ( !active.hack_and_slash || ( a->weapon->type != WEAPON_SWORD && a->weapon->type != WEAPON_AXE ) )
    return;
  if ( cooldown.hack_and_slash_icd->down() || !rng().roll( talent.hack_and_slash->effectN( 3 ).percent() ) )
    return;

  cooldown.hack_and_slash_icd->start( talent.hack_and_slash->internal_cooldown() );
  active.hack_and_slash->execute_on_target( s->target );
}

// Blade Flurry copies each landed physical hit (white swings, Hack and Slash and abilities,
// Eviscerate included) onto one other target. Not bleeds, poisons or weapon procs: none of
// those had a copy in the logs.
void rogue_t::trigger_blade_flurry( const action_t* a, const action_state_t* s )
{
  if ( !active.blade_flurry || a == active.blade_flurry || !buff.blade_flurry->check() )
    return;

  for ( player_t* t : sim->target_non_sleeping_list )
  {
    if ( t == s->target )
      continue;
    active.blade_flurry->base_dd_min = active.blade_flurry->base_dd_max = s->result_amount;
    active.blade_flurry->execute_on_target( t );
    return;
  }
}

// Each landed hit has a 20% chance to proc its weapon's poison (19.6% and 20.2% of
// white and special hits in the logs), plus 2% per point of Improved Poisons.
void rogue_t::trigger_poison( const action_t* a, const action_state_t* s )
{
  action_t* poison = a->weapon->slot == SLOT_OFF_HAND ? active.off_hand_poison : active.main_hand_poison;
  if ( poison &&
       rng().roll( spell.instant_poison_coat->proc_chance() + talent.improved_poisons->effectN( 1 ).percent() ) )
    poison->execute_on_target( s->target );
}

// A poison option: "instant_poison" for the highest rank the level allows, "instant_poison_3"
// for rank 3. Both hands share one action when they use the same rank; otherwise the off hand's
// is reported under its own name.
action_t* rogue_t::create_poison( util::string_view option, std::string_view name )
{
  if ( option.empty() || option == "none" )
    return nullptr;

  auto poison = option;
  auto sep    = option.rfind( '_' );
  bool ranked = sep != util::string_view::npos && sep + 1 < option.size() &&
                std::isdigit( static_cast<unsigned char>( option[ sep + 1 ] ) );
  if ( ranked )
    poison = option.substr( 0, sep );

  if ( poison != "instant_poison" )
    throw std::invalid_argument( fmt::format( "Unknown poison '{}'.", option ) );

  const spell_data_t* spell = ranked ? rank_spell( rank.instant_poison, util::to_int( option.substr( sep + 1 ) ) )
                                     : rank.instant_poison.find_rank()->spell();
  for ( auto a : action_list )
    if ( dynamic_cast<instant_poison_t*>( a ) && &a->data() == spell )
      return a;
  return new instant_poison_t( name, this, spell );
}

int rogue_t::combo_points( player_t* t ) const
{
  return t ? get_target_data( t )->combo_points : 0;
}

void rogue_t::gain_combo_points( player_t* t, int amount, gain_t* )
{
  if ( combo_target && combo_target != t )
  {
    auto old_td = get_target_data( combo_target );
    sim->print_log( "{} loses {} combo_points on {}", *this, old_td->combo_points, *combo_target );
    resource_loss( RESOURCE_COMBO_POINT, old_td->combo_points, get_gain( "combo_points_lost" ) );
    old_td->combo_points = 0;
  }

  combo_target = t;

  auto td          = get_target_data( t );
  td->combo_points = std::min( td->combo_points + amount, max_combo_points );
}

void rogue_t::spend_combo_points( player_t* t, gain_t* g )
{
  auto td = get_target_data( t );

  sim->print_log( "{} spends {} combo_points on {}", *this, td->combo_points, *t );

  resource_loss( RESOURCE_COMBO_POINT, td->combo_points, g );
  td->combo_points = 0;
}

// ROGUE MODULE INTERFACE ===================================================

class rogue_module_t : public module_t
{
public:
  rogue_module_t() : module_t( ROGUE )
  {
  }

  player_t* create_player( sim_t* sim, util::string_view name, race_e r = RACE_NONE ) const override
  {
    return new rogue_t( sim, name, r );
  }

  bool valid() const override
  {
    return true;
  }

  void register_hotfixes() const override
  {
  }

  void register_actor_initializers( sim_t* ) const override
  {
  }
};

}  // UNNAMED NAMESPACE

const module_t* module_t::rogue()
{
  static rogue_module_t m;
  return &m;
}
