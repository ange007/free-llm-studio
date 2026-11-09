"""Which future `modelplan` module owns each top-level name of `model-plan` (design 2.1 of docs/research/2026-10-12-model-plan-split-design.md).

One table, used to report what the golden run does not reach per module (tests/golden/coverage_report.py) and checked by
tests/test_model_plan_golden.py: a top-level name that is in no list fails the test, so a new def has to be placed. The split moves each
name to its module; this table is where they are listed *before* anything moves (S3-S10 rewrite it as they go: a name that left the
file is dropped from `model-plan` and is then the module's own).

"""
import ast

MODULES = {
    "settings": """LITELLM_DIR LIB_DIR HERE CATALOG USAGE RELIABILITY TOKENS HEALTH_FILE PROVIDER_STATE_FILE BIG_BENCH PROBE_STORE_FILE ENV_FILE
        STEPPED_OFF QUALITY_INDEX OUTCOMES_FILE ROOM_WINDOW_FILE
        LOCAL_ENV_FILE LOCAL_WINDOW_MODULE LOCAL_WINDOW_CALLBACK STREAM_DEADLINE_MODULE STREAM_DEADLINE_CALLBACK CHAIN_DEADLINE_MODULE
        CHAIN_DEADLINE_CALLBACK LANE_WAIT_MODULE LANE_WAIT_CALLBACK RPM_GATE_CALLBACK QUOTA_GATE_MODULE QUOTA_GATE_CALLBACK
        LAST_CHANCE_GATE_MODULE LEAD_GATE_MODULE LAST_CHANCE_LANE LAST_CHANCE_TIER LAST_CHANCE_PER_PROVIDER LEAD_LANE LEAD_TIER
        LEAD_PER_PROVIDER LEAD_FREE_PER_PROVIDER LEAD_CHAIN_MAX TAIL_PER_LANE ROOM_LANE_MIN_DAILY FLOOR_POOL_MIN OUTCOMES_FRESH_HOURS
        CANVAS_MIN_WINDOW CONDENSE_LANE CONDENSE_HEADROOM HEAD_EVIDENCE_HOURS LANE_FLAGS LANE_BOOKING_SHARE WIDEN_LINKS WIDEN_PROVIDERS
        WIDEN_FLOOR_STEPS AUDITIONS_PER_LANE AUDITIONS_PER_PROVIDER_DAY OBSERVED_CAPACITY_CAP OBSERVED_CAPACITY_HALF_LIFE WIDEN_EVIDENCE_DAYS NO_EVIDENCE HEAD_WEIGHT STANDBY_WEIGHT SERVED_MIN_OK SERVED_SHARE SERVED_MIN_ATTEMPTS SERVED_MIN_ANSWERED HEAD_FAILING_WINDOW_MINUTES HEAD_FAILING_DWELL_MINUTES HEAD_FAILING_MAX_AGE_HOURS SERVED_MIN_RATING DEFAULT_PATIENCE DEFAULT_WEIGHTS BEST_INDEX BEST_SCORE
        RELIABILITY_WINDOW_DAYS RELIABILITY_HALF_LIFE_DAYS RELIABILITY_VOLUME_FLOOR RELIABILITY_PRIOR_WEIGHT RELIABILITY_MIN_EVIDENCE
        HEAD_P95_SECONDS LINK_TIMEOUT_SECONDS LATENCY_MIN_CALLS SLOW_ROUTES_MAX_AGE BIG_TOOL_FIELDS BIG_SIZE_FIELDS POOL_KEYS
        PROBE_TRUST_HOURS WINDOW_ROOM_SHARE TIE_WINDOW INDEX_META INDEX_VENDORS _NOISE_TAIL _SIZE_TAIL _FLAT_SIZE_TAIL _FLAT_QUANT
        FIM_MARK_RE OTHER_MODALITY DEFAULT_TIERS WHY_NONE_CODES local_window
        PERMANENT_PROVIDER PERMANENT_PROBE BILLING_WORDS INCAPACITY_WORDS BUSY_WORDS answer_seen_path plan_membership_path""",
    "state": """_USAGE_CACHE _JSON_CACHE BOOKED LANE_SUMMARY HEAD_COUNT TOOLS_OPTIONAL_TIERS NO_FREE_LANES LEARNED QUOTA_ROWS
        QUOTA_KINDS PROBE_REGIME NO_HEADROOM EVIDENCE DERIVED_FLOOR FLOORS _PREVIOUS POLICY_CACHE REQUEST_CAPPED STEPPED_OFF_WRITE
        WIDEN_NOTES URGENT ADAPT_SLOW AUDITIONED MARKED_MODULES ROUTE_MISSING_SAID""",
    "stores": """_ENV_NAMES key_env prefix_word load_yaml load_policy step_tokens load_usage lane_demand load_module load_prober load_json_cached same_ids
        installed notify_warn env_names env_name_of missing_key_name missing_key_for_provider step_seconds patience_for""",
    "rows": """deployments_missing_serving_headers ensure_callback
        local_context_fallbacks deployments_without_a_key PUBLIC_KEEPS provider_model_rows with_provider_model_rows""",
    "quota": """purse_capacity failing_providers quota_pauses paused_now quota_rows quota_row quota_spec registry_quota
        flat_rate_baskets spent_quotas provider_state_row free_tier_of settled_free free_class free_account paced_names scarce_baskets
        scarce_names scarce_capacity credit_capacity verify_answer tail_verified _counts_requests_now""",
    "answering": """head_failing_rules _number""",
    "evidence": """_reliability_daily _reliability_days _reliability_rate reliability_record reliability_legend reliability_of latency_record
        head_p95_limit slow_tail late_routes _slow_by_p95 latency_text _big_bench confirmed_by_probe big_for tools_evidence big_latency
        big_unusable health_record health_factor resting stored_probe _probe_fresh StoredProbes probe_verdict probe_failure_kind answer_share
        head_evidence_hours answer_evidence answered_now _served_days _spend_log_successes link_evidence observed_capacity
        raise_capacity_by_observation route_measured audition_refused _policy_number learned_row _find_row""",
    "limits": """deny_names route_key entry_request_cap per_minute_limits limit_of rpm_levels effective_rpm model_limit request_cap_of
        request_caps_on_deployments share_account_rates chain_rank deployment_key capacity_for
        request_tokens_for unscoped_deny_spread""",
    "scoring": """_log_scale role is_loop needs_tools paid_tail monthly_cost measured_agentic rating_of _relevant_latency measures
        normalize_pool weighted_score score _flat_name id_stem key_stem near_index_key backfill_ratings published_rating quality_class""",
    "local": """local_base local_entry_of_deployment local_endpoints local_window_fits local_window_rows local_unserved""",
    "report": """write_answer_seen evidence_note
        catalogue_notes""",
    "eligibility": """wrong_modality is_fim_only denied over_request_cap size_evidence_applies
        tools_shown eligible why_not_in_lane absent_providers unfit_reason capability_barred lane_pool""",
    "lane_rules": """default_lanes note_lane_modes clears_strict_floor lane_tier room_lane_min_daily asks_for lane_need head_bar below_head_bar provider_headroom
        quantile outcomes_evidence room_window condense_window is_room_lane resolve_lane_rules window_room_share""",
    "ordering": """fast_second relax_first lane_head_bound over_lane_bound head_blocked head_order measured_p95 p95_rank banded
        below_floor_head slow_over_weak floor_reason single_shot_order busy_fallback volume_reserve previous_position _read_live_lanes
        live_members live_since stable_key lead_penalty lane_booking_share lane_booking head_gaps measured_head_first lead_reasons
        chain_penalty smart_first spread_providers _route_of tail_of""",
    "outcome_rank": """""",
    "lane_order": """quality_order""",
    "candidates": """""",
    "marked": """last_chance last_chance_registry last_chance_baskets last_chance_broken last_chance_tier split_by_last_chance
        plan_last_chance no_free_head last_chance_violations _lead_lane_fits lead lead_tier lead_baskets lead_eligible plan_lead tail_tier""",
    "served": """model_family read_served demote_non_serving_head lane_degraded _dominant_rating served_view write_guard""",
    "stability": """_widen_ok widen_blocker widen_lane widen_report widen_notice settle_ties head_failed clearly_better clearly_faster
        hold_head member_dead hold_members parse_urgent urgent_order may_lead""",
    "start_weights": """weights shares words""",
    "heads": """one_head_per_provider""",
    "chain": """chain_for candidates select tail finish plan_lane PASSES _score_the_top _cut_midchain _reorder _widen _settle _hold _serve _audition _favoured _one_per_model _book""",
    "audition": """measured_candidates audition_candidates add_auditions""",
    "favour": """place _stamp _check""",
    "writer": """stepped_off load_stepped_off step_off_routes write_stepped_off _twin_fits twin_first leading_deployments lead_rank
        paid_fallback_violations _payload_of _put_payload paid_to_the_tail pinned_head resolve_pinned_candidate pin_admitted route_missing
        as_entry add_standbys alias_stale_links""",
    "preview": """dry_run gather build_pool prepare_plan plan_lanes plan_marked lane_report check""",
    "cli": """DESCRIPTION main""",
    "write": """adapt_main callback_rows hook_callbacks why_none plan_membership write_plan_membership assemble commit""",
}


def owners():
    """{top-level name: module}."""
    table = {}
    for module, text in MODULES.items():
        for name in text.split():
            assert name not in table, "%s is listed twice (%s, %s)" % (name, table[name], module)
            table[name] = module
    return table


def _names_of(node):
    if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
        return [node.name]
    if isinstance(node, ast.Assign):
        out = []
        for target in node.targets:
            out += [e.id for e in (target.elts if isinstance(target, ast.Tuple) else [target]) if isinstance(e, ast.Name)]
        return out
    if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
        return [node.target.id]
    return []


def assign(source):
    """({line: module} for every line of `source` that belongs to a top-level node, [top-level names that are in no list]).

    Imports, `try` blocks of optional modules and the docstring belong to `settings`/`state`."""
    table = owners()
    lines = source.splitlines()
    out, missing = {}, []
    for node in ast.parse(source).body:
        names = _names_of(node)
        if names:
            owner = {table.get(name) for name in names}
            if None in owner:
                missing += [name for name in names if name not in table]
                continue
            module = sorted(owner)[0]
        elif isinstance(node, ast.If):
            module = "cli"                                   # `if __name__ == "__main__"`
        else:
            module = "settings"
        for number in range(node.lineno, node.end_lineno + 1):
            out[number] = module
    return out, sorted(set(missing))
