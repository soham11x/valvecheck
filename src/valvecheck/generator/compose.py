"""Seeded, tier-aware composition of P&ID motif families."""
from __future__ import annotations

import random

from valvecheck.generator import motifs as m

TIER_BUDGETS = {
    "easy": {"equipment": (5, 7), "crossings": (0, 1)},
    "medium": {"equipment": (8, 11), "crossings": (2, 4)},
    "hard": {"equipment": (12, 15), "crossings": (5, 7)},
}

FAMILIES_BY_TIER = {
    "easy": ["series_bypass"],
    "medium": ["parallel_branches", "parallel_pumps_branches", "multi_source_train"],
    "hard": ["nested_branch", "multi_source_nested"],
}


def _pick_valve_pattern(rng, pattern_name):
    """Return explicit manual valve states for diverse isolation scenarios."""
    patterns = {
        "bypass_closed": {"main": "open", "bypass": "closed", "series": "open", "branch_b": "open"},
        "bypass_active": {"main": "closed", "bypass": "open", "series": "open", "branch_b": "open"},
        "branch_blocked": {"main": "open", "bypass": "closed", "series": "open", "branch_b": "closed"},
        "series_blocked": {"main": "open", "bypass": "closed", "series": "closed", "branch_b": "open"},
    }
    return patterns[pattern_name]


def _build_series_bypass(spec, rng):
    """Easy family: series train with a local exchanger bypass."""
    pattern_name = rng.choice(["bypass_closed", "bypass_active", "series_blocked"])
    st = _pick_valve_pattern(rng, pattern_name)
    tk = m.add_tank_level(spec, rng, col=0.0, lane=0.0, outlet_state=st["series"])
    cl = m.add_control_loop(
        spec, rng, col=2.0, lane=0.0, measurement="flow",
        valve_state="open", controller_lane=-0.85,
    )
    byp = m.add_exchanger_bypass(
        spec, rng, col=4.4, lane=0.0, bypass_lane=-0.9,
        main_state=st["main"], bypass_state=st["bypass"],
    )
    vt = m.add_vessel_transfer(
        spec, rng, col=8.0, lane=0.0, suction_state="open", discharge_state="open"
    )
    spec.series(tk.outlets[0], cl.inlets[0], role="inter_motif")
    spec.series(cl.outlets[0], byp.inlets[0], role="inter_motif")
    spec.series(byp.outlets[0], vt.inlets[0], role="inter_motif")


def _build_parallel_branches(spec, rng):
    """Medium family: two parallel treatment branches feeding a shared downstream train."""
    pattern_name = rng.choice(["branch_blocked", "series_blocked"])
    st = _pick_valve_pattern(rng, pattern_name)

    tk = m.add_tank_level(spec, rng, col=0.0, lane=0.0, outlet_state="open")

    split_inst = spec.add_motif("splitter", role="branch_split", params={"branches": 2})
    split = spec.add_node(split_inst.id, "junction", col=1.9, lane=0.0, role="main_split")
    split_inst.inlets = [split]
    split_inst.outlets = [split, split]

    # Upper branch (lane -1.1): exchanger + temperature control loop
    up_inst = spec.add_motif("exchanger_unit", role="upper_exchanger_branch", parent_id=split_inst.id)
    v_up_in = m.isolation(
        spec, rng, up_inst.id, col=2.8, lane=-1.1, state="open",
        role="upper_branch_inlet_isolation",
    )
    hx_up = spec.add_node(up_inst.id, "exchanger", col=3.9, lane=-1.1, role="upper_exchanger")
    up_inst.inlets = [v_up_in]
    up_inst.outlets = [hx_up]
    cl_up = m.add_control_loop(
        spec, rng, col=5.0, lane=-1.1, measurement="temperature",
        valve_state="open", controller_lane=-2.0,
    )

    # Lower branch (lane +1.2): pump train + exchanger, with cross-lane controller at top (-2.0)
    pt_lo = m.add_pump_train(
        spec, rng, col=2.8, lane=1.2,
        suction_state=st["branch_b"], discharge_state="open",
    )
    lo_hx_inst = spec.add_motif("exchanger_unit", role="lower_exchanger_branch", parent_id=split_inst.id)
    hx_lo = spec.add_node(lo_hx_inst.id, "exchanger", col=6.7, lane=1.2, role="lower_exchanger")
    lo_hx_inst.inlets = [hx_lo]
    lo_hx_inst.outlets = [hx_lo]
    cl_lo = m.add_control_loop_on_unit(
        spec, rng, unit_id=hx_lo, unit_col=6.7, unit_lane=1.2,
        cv_col=7.8, cv_lane=1.2, measurement="flow", valve_state="open",
        tx_lane=2.1, ctrl_lane=-2.0, role="cross_lane_control_loop",
    )
    spec.series(hx_lo, cl_lo.inlets[0])

    merge_inst = spec.add_motif("mixer", role="branch_merge", params={"branches": 2})
    merge = spec.add_node(merge_inst.id, "junction", col=8.8, lane=0.0, role="main_merge")
    merge_inst.inlets = [merge, merge]
    merge_inst.outlets = [merge]

    # Downstream: relief discharge venting to top lane (-2.0) + vessel_transfer
    rel = m.add_relief_discharge(spec, rng, col=9.7, lane=0.0, vent_lane=-2.0)
    vt = m.add_vessel_transfer(
        spec, rng, col=10.5, lane=2.8,
        suction_state=st["series"], discharge_state="open",
    )

    spec.series(tk.outlets[0], split, role="inter_motif")
    spec.add_link(split, v_up_in, "N", "W", role="upper_branch_feed")
    spec.series(v_up_in, hx_up, cl_up.inlets[0])
    spec.add_link(cl_up.outlets[0], merge, "E", "N", role="upper_branch_return")

    spec.add_link(split, pt_lo.inlets[0], "S", "W", role="lower_branch_feed")
    spec.series(pt_lo.outlets[0], hx_lo)
    spec.add_link(cl_lo.outlets[0], merge, "E", "S", role="lower_branch_return")

    spec.series(merge, rel.inlets[0], role="inter_motif")
    spec.add_link(rel.outlets[0], vt.inlets[0], "S", "W", role="inter_motif")


def _build_parallel_pumps_branches(spec, rng):
    """Medium family: parallel pumps feeding separate treatment branches and a merge."""
    st = _pick_valve_pattern(rng, rng.choice(["branch_blocked", "bypass_active"]))
    tk = m.add_tank_level(spec, rng, col=0.0, lane=0.0, outlet_state="open")
    pp = m.add_parallel_pumps(
        spec, rng, col=1.9, lane=0.0, upper_lane=-1.1, lower_lane=1.1,
        upper_state="open", lower_state=st["branch_b"],
    )

    split_inst = spec.add_motif("splitter", role="post_pump_split", params={"branches": 2})
    split = spec.add_node(split_inst.id, "junction", col=7.5, lane=0.0, role="treatment_split")
    split_inst.inlets = [split]
    split_inst.outlets = [split, split]

    # Upper treatment branch: control loop with PT at -2.0 and PIC at 0.0 (crosses upper branch)
    cl_up = m.add_control_loop(
        spec, rng, col=8.5, lane=-1.1, measurement="pressure",
        valve_state="open", controller_lane=0.0, tx_lane=-2.0,
    )
    # Lower treatment branch: exchanger bypass + relief discharge venting across upper branch
    byp_lo = m.add_exchanger_bypass(
        spec, rng, col=8.4, lane=1.1, bypass_lane=2.0,
        main_state=st["main"], bypass_state=st["bypass"],
    )
    rel = m.add_relief_discharge(spec, rng, col=11.6, lane=1.1, vent_lane=-2.0)

    merge_inst = spec.add_motif("mixer", role="treatment_merge", params={"branches": 2})
    merge = spec.add_node(merge_inst.id, "junction", col=14.0, lane=0.0, role="treatment_merge")
    merge_inst.inlets = [merge, merge]
    merge_inst.outlets = [merge]

    # Downstream in lower band so total width stays <= 16 cols
    vt = m.add_vessel_transfer(
        spec, rng, col=8.5, lane=3.2,
        suction_state=st["series"], discharge_state="open",
    )

    spec.series(tk.outlets[0], pp.inlets[0], role="inter_motif")
    spec.series(pp.outlets[0], split, role="inter_motif")
    spec.add_link(split, cl_up.inlets[0], "N", "W", role="upper_treatment")
    spec.add_link(cl_up.outlets[0], merge, "E", "N", role="upper_treatment")
    spec.add_link(split, byp_lo.inlets[0], "S", "W", role="lower_treatment")
    spec.series(byp_lo.outlets[0], rel.inlets[0], role="lower_treatment")
    spec.add_link(rel.outlets[0], merge, "E", "S", role="lower_treatment")
    spec.add_link(merge, vt.inlets[0], "E", "W", role="inter_motif")


def _build_multi_source_train(spec, rng):
    """Medium family: two explicit source branches feeding a mixer and downstream train."""
    st = _pick_valve_pattern(rng, rng.choice(["branch_blocked", "bypass_active", "series_blocked"]))
    # Source 1 (upper lane -1.1)
    tk1 = m.add_tank_level(spec, rng, col=0.0, lane=-1.1, outlet_state="open")
    pt1 = m.add_pump_train(spec, rng, col=2.0, lane=-1.1, suction_state="open", discharge_state="open")
    spec.series(tk1.outlets[0], pt1.inlets[0], role="source_1_train")

    # Source 2 (lower lane +1.1): controller placed at top (-2.0) for cross-lane signal interaction
    tk2 = m.add_tank_level(spec, rng, col=0.0, lane=1.1, outlet_state=st["branch_b"])
    cl2 = m.add_control_loop(
        spec, rng, col=2.1, lane=1.1, measurement="flow",
        valve_state="open", controller_lane=-2.0,
    )
    spec.series(tk2.outlets[0], cl2.inlets[0], role="source_2_train")

    # Mixer
    mix_inst = spec.add_motif("mixer", role="multi_source_mixer", params={"sources": 2})
    mix = spec.add_node(mix_inst.id, "junction", col=5.9, lane=0.0, role="source_mixer")
    mix_inst.inlets = [mix, mix]
    mix_inst.outlets = [mix]
    spec.add_link(pt1.outlets[0], mix, "E", "N", role="source_1_to_mixer")
    spec.add_link(cl2.outlets[0], mix, "E", "S", role="source_2_to_mixer")

    # Downstream train
    byp = m.add_exchanger_bypass(
        spec, rng, col=6.9, lane=0.0, bypass_lane=-1.1,
        main_state=st["main"], bypass_state=st["bypass"],
    )
    rel = m.add_relief_discharge(spec, rng, col=10.5, lane=0.0, vent_lane=-1.9)
    vt = m.add_vessel_transfer(
        spec, rng, col=8.5, lane=2.8,
        suction_state=st["series"], discharge_state="open",
    )

    spec.series(mix, byp.inlets[0], role="inter_motif")
    spec.series(byp.outlets[0], rel.inlets[0], role="inter_motif")
    spec.add_link(rel.outlets[0], vt.inlets[0], "S", "W", role="inter_motif")


def _build_nested_branch(spec, rng):
    """Hard family: outer parallel branches with nested bypass & parallel pumps, plus lower-band downstream."""
    st = _pick_valve_pattern(rng, rng.choice(["bypass_active", "branch_blocked"]))
    tk = m.add_tank_level(spec, rng, col=0.0, lane=0.0, outlet_state="open")

    outer_split_inst = spec.add_motif("splitter", role="outer_split", params={"branches": 2})
    outer_split = spec.add_node(outer_split_inst.id, "junction", col=1.9, lane=0.0, role="outer_split")
    outer_split_inst.inlets = [outer_split]
    outer_split_inst.outlets = [outer_split, outer_split]

    # Upper outer branch (lane -1.3) contains a nested exchanger_bypass (sub-lane -2.2) + control_loop
    byp_nested = m.add_exchanger_bypass(
        spec, rng, col=3.0, lane=-1.3, bypass_lane=-2.2,
        main_state=st["main"], bypass_state=st["bypass"],
        parent_id=outer_split_inst.id, role="nested_exchanger_bypass",
    )
    cl_up = m.add_control_loop(
        spec, rng, col=6.6, lane=-1.3, measurement="temperature",
        valve_state="open", controller_lane=-0.1, tx_lane=-2.2,
        parent_id=outer_split_inst.id, role="upper_temp_control",
    )
    spec.series(byp_nested.outlets[0], cl_up.inlets[0])

    # Lower outer branch (lane +1.4) contains parallel_pumps (sub-lanes +0.7, +2.1) + flow control
    pp = m.add_parallel_pumps(
        spec, rng, col=2.9, lane=1.4, upper_lane=0.7, lower_lane=2.1,
        upper_state="open", lower_state=st["branch_b"],
        parent_id=outer_split_inst.id, role="nested_parallel_pumps",
    )
    cl_lo = m.add_control_loop(
        spec, rng, col=9.2, lane=1.4, measurement="flow",
        valve_state="open", controller_lane=-2.3,
        parent_id=outer_split_inst.id, role="lower_flow_control",
    )
    spec.series(pp.outlets[0], cl_lo.inlets[0])

    outer_merge_inst = spec.add_motif("mixer", role="outer_merge", params={"branches": 2})
    outer_merge = spec.add_node(outer_merge_inst.id, "junction", col=11.4, lane=0.0, role="outer_merge")
    outer_merge_inst.inlets = [outer_merge, outer_merge]
    outer_merge_inst.outlets = [outer_merge]

    # Band 2 (lower rows, lane +3.6): relief discharge -> exchanger_train (with TT) -> pressure control -> vessel_transfer
    rel = m.add_relief_discharge(spec, rng, col=12.4, lane=0.0, vent_lane=-2.1)
    hx_tr = m.add_exchanger_train(
        spec, rng, col=1.0, lane=3.6, inlet_state="open",
        outlet_state="open", with_temp_tx=True, tx_side="S",
    )
    cl_ds = m.add_control_loop(
        spec, rng, col=5.0, lane=3.6, measurement="pressure",
        valve_state="open", controller_lane=2.7,
    )
    vt = m.add_vessel_transfer(
        spec, rng, col=7.4, lane=3.6, suction_state="open",
        discharge_state=rng.choice(["open", "closed"]),
    )

    spec.series(tk.outlets[0], outer_split, role="inter_motif")
    spec.add_link(outer_split, byp_nested.inlets[0], "N", "W", role="outer_upper_feed")
    spec.add_link(cl_up.outlets[0], outer_merge, "E", "N", role="outer_upper_return")
    spec.add_link(outer_split, pp.inlets[0], "S", "W", role="outer_lower_feed")
    spec.add_link(cl_lo.outlets[0], outer_merge, "E", "S", role="outer_lower_return")

    spec.series(outer_merge, rel.inlets[0], role="inter_motif")
    spec.add_link(rel.outlets[0], hx_tr.inlets[0], "S", "W", role="band_transfer")
    spec.series(hx_tr.outlets[0], cl_ds.inlets[0], role="inter_motif")
    spec.series(cl_ds.outlets[0], vt.inlets[0], role="inter_motif")


def _build_multi_source_nested(spec, rng):
    """Hard family: two sources feeding a mixer, then outer split with nested bypass & parallel pumps."""
    st = _pick_valve_pattern(rng, rng.choice(["bypass_active", "branch_blocked"]))
    # Source 1 (lane -1.0)
    tk1 = m.add_tank_level(spec, rng, col=0.0, lane=-1.0, outlet_state="open")
    pt1 = m.add_pump_train(spec, rng, col=2.0, lane=-1.0, suction_state="open", discharge_state="open")
    spec.series(tk1.outlets[0], pt1.inlets[0])

    # Source 2 (lane +1.0): controller at top (-2.1) for cross-lane signal interaction
    tk2 = m.add_tank_level(spec, rng, col=0.0, lane=1.0, outlet_state="open")
    cl2 = m.add_control_loop(
        spec, rng, col=2.1, lane=1.0, measurement="flow",
        valve_state="open", controller_lane=-2.1,
    )
    spec.series(tk2.outlets[0], cl2.inlets[0])

    mix1 = spec.add_motif("mixer", role="source_mixer", params={"sources": 2})
    j_mix1 = spec.add_node(mix1.id, "junction", col=5.9, lane=0.0, role="source_mixer")
    mix1.inlets = [j_mix1, j_mix1]
    mix1.outlets = [j_mix1]
    spec.add_link(pt1.outlets[0], j_mix1, "E", "N", role="source_1_merge")
    spec.add_link(cl2.outlets[0], j_mix1, "E", "S", role="source_2_merge")

    split2 = spec.add_motif("splitter", role="nested_split", params={"branches": 2})
    j_split2 = spec.add_node(split2.id, "junction", col=7.0, lane=0.0, role="process_split")
    split2.inlets = [j_split2]
    split2.outlets = [j_split2, j_split2]
    spec.series(j_mix1, j_split2)

    # Upper: nested exchanger bypass + temp control
    byp = m.add_exchanger_bypass(
        spec, rng, col=8.1, lane=-1.2, bypass_lane=-2.1,
        main_state=st["main"], bypass_state=st["bypass"],
        parent_id=split2.id,
    )
    cl_up = m.add_control_loop(
        spec, rng, col=11.7, lane=-1.2, measurement="temperature",
        valve_state="open", controller_lane=-2.1, parent_id=split2.id,
    )
    spec.series(byp.outlets[0], cl_up.inlets[0])

    # Lower: parallel pumps + exchanger + pressure control (controller at -2.2 for cross-lane signal)
    pp = m.add_parallel_pumps(
        spec, rng, col=8.0, lane=1.3, upper_lane=0.6, lower_lane=2.0,
        upper_state="open", lower_state=st["branch_b"], parent_id=split2.id,
    )
    lo_hx_inst = spec.add_motif("exchanger_unit", role="lower_exchanger_branch", parent_id=split2.id)
    hx_lo = spec.add_node(lo_hx_inst.id, "exchanger", col=13.5, lane=1.3, role="lower_exchanger")
    lo_hx_inst.inlets = [hx_lo]
    lo_hx_inst.outlets = [hx_lo]
    cl_lo = m.add_control_loop_on_unit(
        spec, rng, unit_id=hx_lo, unit_col=13.5, unit_lane=1.3,
        cv_col=14.6, cv_lane=1.3, measurement="pressure", valve_state="open",
        tx_lane=2.2, ctrl_lane=-2.2, parent_id=split2.id, role="lower_pressure_control",
    )
    spec.series(pp.outlets[0], hx_lo, cl_lo.inlets[0])

    mix2 = spec.add_motif("mixer", role="final_merge", params={"branches": 2})
    j_mix2 = spec.add_node(mix2.id, "junction", col=15.6, lane=0.0, role="final_merge")
    mix2.inlets = [j_mix2, j_mix2]
    mix2.outlets = [j_mix2]
    spec.add_link(j_split2, byp.inlets[0], "N", "W", role="upper_split")
    spec.add_link(j_split2, pp.inlets[0], "S", "W", role="lower_split")
    spec.add_link(cl_up.outlets[0], j_mix2, "E", "N", role="upper_merge")
    spec.add_link(cl_lo.outlets[0], j_mix2, "E", "S", role="lower_merge")

    # Band 2 (lower rows, lane +3.6): relief (vent below at 4.5) + vessel_transfer
    rel = m.add_relief_discharge(spec, rng, col=6.0, lane=3.6, vent_lane=4.5)
    vt = m.add_vessel_transfer(
        spec, rng, col=8.5, lane=3.6, suction_state="open",
        discharge_state=rng.choice(["open", "closed"]),
    )
    spec.add_link(j_mix2, rel.inlets[0], "E", "W", role="band_transfer")
    spec.series(rel.outlets[0], vt.inlets[0])


BUILDERS = {
    "series_bypass": _build_series_bypass,
    "parallel_branches": _build_parallel_branches,
    "parallel_pumps_branches": _build_parallel_pumps_branches,
    "multi_source_train": _build_multi_source_train,
    "nested_branch": _build_nested_branch,
    "multi_source_nested": _build_multi_source_nested,
}


def _nesting_depth(motifs):
    by_id = {inst.id: inst for inst in motifs}
    best = 1
    for inst in motifs:
        depth = 1
        cur = inst
        while cur.parent_id is not None:
            depth += 1
            cur = by_id[cur.parent_id]
        best = max(best, depth)
    return best


def compose(tier: str, seed: int, family: str | None = None) -> m.CompositionSpec:
    tier_norm = tier.lower()
    if tier_norm not in FAMILIES_BY_TIER:
        raise ValueError(f"Unknown tier '{tier}'. Supported: {sorted(FAMILIES_BY_TIER)}")
    families = FAMILIES_BY_TIER[tier_norm]
    if family is not None:
        if family not in BUILDERS:
            raise ValueError(f"Unknown family '{family}'. Supported: {sorted(BUILDERS)}")
        if family not in families:
            raise ValueError(
                f"Family '{family}' is incompatible with tier '{tier_norm}'. "
                f"Allowed for {tier_norm}: {families}"
            )
        chosen = family
    else:
        rng_sel = random.Random(f"{seed}/{tier_norm}/composition")
        chosen = rng_sel.choice(families)
    rng = random.Random(f"{seed}/{tier_norm}/composition")
    spec = m.CompositionSpec(
        family=chosen,
        tier=tier_norm,
        seed=seed,
        branch_nesting_depth=1,
        requested_knobs=TIER_BUDGETS[tier_norm],
    )
    BUILDERS[chosen](spec, rng)
    spec.branch_nesting_depth = _nesting_depth(spec.motifs)
    return spec
