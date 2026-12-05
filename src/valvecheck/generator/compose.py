"""Seeded, tier-aware composition of P&ID motif families with parametric layout variation."""
from __future__ import annotations

import random

from valvecheck.generator import motifs as m

TIER_BUDGETS = {
    "easy": {"equipment": (5, 7), "crossings": (0, 1)},
    "medium": {"equipment": (8, 11), "crossings": (2, 4)},
    "hard": {"equipment": (12, 15), "crossings": (5, 7)},
}

FAMILIES_BY_TIER = {
    "easy": ["series_bypass", "series_relief_train", "split_bypass_pump"],
    "medium": ["parallel_branches", "parallel_pumps_branches", "multi_source_train"],
    "hard": ["nested_branch", "multi_source_nested", "dual_stage_nested"],
}

MEASUREMENTS = ("flow", "temperature", "pressure")


def _pick_valve_pattern(rng, pattern_name):
    """Return explicit manual valve states for diverse isolation scenarios."""
    patterns = {
        "bypass_closed": {"main": "open", "bypass": "closed", "series": "open", "branch_b": "open"},
        "bypass_active": {"main": "closed", "bypass": "open", "series": "open", "branch_b": "open"},
        "branch_blocked": {"main": "open", "bypass": "closed", "series": "open", "branch_b": "closed"},
        "series_blocked": {"main": "open", "bypass": "closed", "series": "closed", "branch_b": "open"},
    }
    return patterns[pattern_name]


# ---------------------------------------------------------------------------
# EASY families (5-7 equipment, 0-1 crossings)
# ---------------------------------------------------------------------------


def _build_series_bypass(spec, rng):
    """Easy family: series train with a local exchanger bypass and varied stage/side layout."""
    pattern_name = rng.choice(["bypass_closed", "bypass_active", "series_blocked"])
    st = _pick_valve_pattern(rng, pattern_name)
    measurement = rng.choice(MEASUREMENTS)
    swap_stage_order = rng.choice([False, True])
    bypass_side = rng.choice(["above", "below"])
    ctrl_side = rng.choice(["above", "below"])

    bypass_lane = -0.9 if bypass_side == "above" else 0.9
    ctrl_lane = -0.85 if ctrl_side == "above" else 0.85

    spec.variants = {
        "pattern": pattern_name,
        "measurement": measurement,
        "stage_order": "bypass_first" if swap_stage_order else "control_first",
        "bypass_side": bypass_side,
        "controller_side": ctrl_side,
    }

    tk = m.add_tank_level(spec, rng, col=0.0, lane=0.0, outlet_state=st["series"])
    if not swap_stage_order:
        cl = m.add_control_loop(
            spec, rng, col=2.0, lane=0.0, measurement=measurement,
            valve_state="open", controller_lane=ctrl_lane,
        )
        byp = m.add_exchanger_bypass(
            spec, rng, col=4.4, lane=0.0, bypass_lane=bypass_lane,
            main_state=st["main"], bypass_state=st["bypass"],
        )
        vt = m.add_vessel_transfer(
            spec, rng, col=8.2, lane=0.0, suction_state="open", discharge_state="open",
        )
        spec.series(tk.outlets[0], cl.inlets[0], role="inter_motif")
        spec.series(cl.outlets[0], byp.inlets[0], role="inter_motif")
        spec.series(byp.outlets[0], vt.inlets[0], role="inter_motif")
    else:
        byp = m.add_exchanger_bypass(
            spec, rng, col=2.0, lane=0.0, bypass_lane=bypass_lane,
            main_state=st["main"], bypass_state=st["bypass"],
        )
        cl = m.add_control_loop(
            spec, rng, col=5.8, lane=0.0, measurement=measurement,
            valve_state="open", controller_lane=ctrl_lane,
        )
        vt = m.add_vessel_transfer(
            spec, rng, col=8.2, lane=0.0, suction_state="open", discharge_state="open",
        )
        spec.series(tk.outlets[0], byp.inlets[0], role="inter_motif")
        spec.series(byp.outlets[0], cl.inlets[0], role="inter_motif")
        spec.series(cl.outlets[0], vt.inlets[0], role="inter_motif")


def _build_series_relief_train(spec, rng):
    """Easy family: series train with control loop, pressure-relief vent, and vessel transfer."""
    pattern_name = rng.choice(["bypass_closed", "series_blocked"])
    st = _pick_valve_pattern(rng, pattern_name)
    measurement = rng.choice(MEASUREMENTS)
    swap_stage_order = rng.choice([False, True])
    vent_side = rng.choice(["above", "below"])
    ctrl_side = rng.choice(["above", "below"])
    vt_discharge = "open" if pattern_name == "series_blocked" else rng.choice(["open", "closed"])

    vent_lane = -0.95 if vent_side == "above" else 0.95
    ctrl_lane = -0.85 if ctrl_side == "above" else 0.85

    spec.variants = {
        "pattern": pattern_name,
        "measurement": measurement,
        "stage_order": "relief_first" if swap_stage_order else "control_first",
        "vent_side": vent_side,
        "controller_side": ctrl_side,
        "vt_discharge": vt_discharge,
    }

    tk = m.add_tank_level(spec, rng, col=0.0, lane=0.0, outlet_state=st["series"])
    if not swap_stage_order:
        cl = m.add_control_loop(
            spec, rng, col=2.0, lane=0.0, measurement=measurement,
            valve_state="open", controller_lane=ctrl_lane,
        )
        rel = m.add_relief_discharge(spec, rng, col=4.6, lane=0.0, vent_lane=vent_lane)
        vt = m.add_vessel_transfer(
            spec, rng, col=7.4, lane=0.0, suction_state="open", discharge_state=vt_discharge,
        )
        spec.series(tk.outlets[0], cl.inlets[0], role="inter_motif")
        spec.series(cl.outlets[0], rel.inlets[0], role="inter_motif")
        spec.series(rel.outlets[0], vt.inlets[0], role="inter_motif")
    else:
        rel = m.add_relief_discharge(spec, rng, col=2.0, lane=0.0, vent_lane=vent_lane)
        cl = m.add_control_loop(
            spec, rng, col=5.4, lane=0.0, measurement=measurement,
            valve_state="open", controller_lane=ctrl_lane,
        )
        vt = m.add_vessel_transfer(
            spec, rng, col=8.0, lane=0.0, suction_state="open", discharge_state=vt_discharge,
        )
        spec.series(tk.outlets[0], rel.inlets[0], role="inter_motif")
        spec.series(rel.outlets[0], cl.inlets[0], role="inter_motif")
        spec.series(cl.outlets[0], vt.inlets[0], role="inter_motif")


def _build_split_bypass_pump(spec, rng):
    """Easy family: parallel pump pair in series with a control loop and receiving transfer."""
    pattern_name = rng.choice(["branch_blocked", "series_blocked"])
    st = _pick_valve_pattern(rng, pattern_name)
    measurement = rng.choice(MEASUREMENTS)
    swap_stage_order = rng.choice([False, True])
    flip_pump_block = rng.choice([False, True])
    ctrl_side = rng.choice(["above", "below"])

    ctrl_lane = -0.85 if ctrl_side == "above" else 0.85
    upper_pump_state = st["branch_b"] if flip_pump_block else "open"
    lower_pump_state = "open" if flip_pump_block else st["branch_b"]

    spec.variants = {
        "pattern": pattern_name,
        "measurement": measurement,
        "stage_order": "control_first" if swap_stage_order else "pumps_first",
        "pump_block_branch": "upper" if flip_pump_block else "lower",
        "controller_side": ctrl_side,
    }

    tk = m.add_tank_level(spec, rng, col=0.0, lane=0.0, outlet_state=st["series"])
    if not swap_stage_order:
        pp = m.add_parallel_pumps(
            spec, rng, col=2.0, lane=0.0, upper_lane=-1.0, lower_lane=1.0,
            upper_state=upper_pump_state, lower_state=lower_pump_state,
        )
        cl = m.add_control_loop(
            spec, rng, col=7.8, lane=0.0, measurement=measurement,
            valve_state="open", controller_lane=ctrl_lane,
        )
        vt = m.add_vessel_transfer(
            spec, rng, col=10.2, lane=0.0, suction_state="open", discharge_state="open",
        )
        spec.series(tk.outlets[0], pp.inlets[0], role="inter_motif")
        spec.series(pp.outlets[0], cl.inlets[0], role="inter_motif")
        spec.series(cl.outlets[0], vt.inlets[0], role="inter_motif")
    else:
        cl = m.add_control_loop(
            spec, rng, col=2.0, lane=0.0, measurement=measurement,
            valve_state="open", controller_lane=ctrl_lane,
        )
        pp = m.add_parallel_pumps(
            spec, rng, col=4.4, lane=0.0, upper_lane=-1.0, lower_lane=1.0,
            upper_state=upper_pump_state, lower_state=lower_pump_state,
        )
        vt = m.add_vessel_transfer(
            spec, rng, col=10.2, lane=0.0, suction_state="open", discharge_state="open",
        )
        spec.series(tk.outlets[0], cl.inlets[0], role="inter_motif")
        spec.series(cl.outlets[0], pp.inlets[0], role="inter_motif")
        spec.series(pp.outlets[0], vt.inlets[0], role="inter_motif")


# ---------------------------------------------------------------------------
# MEDIUM families (8-11 equipment, 2-4 crossings)
# ---------------------------------------------------------------------------


def _build_parallel_branches(spec, rng):
    """Medium family: two parallel treatment branches feeding a shared downstream train."""
    pattern_name = rng.choice(["branch_blocked", "series_blocked"])
    st = _pick_valve_pattern(rng, pattern_name)
    flip_branches = rng.choice([False, True])
    meas_hx, meas_pump = rng.sample(MEASUREMENTS, 2)

    spec.variants = {
        "pattern": pattern_name,
        "branches_flipped": flip_branches,
        "measurements": {"exchanger_branch": meas_hx, "pump_branch": meas_pump},
    }

    tk = m.add_tank_level(spec, rng, col=0.0, lane=0.0, outlet_state="open")

    split_inst = spec.add_motif("splitter", role="branch_split", params={"branches": 2})
    split = spec.add_node(split_inst.id, "junction", col=1.9, lane=0.0, role="main_split")
    split_inst.inlets = [split]
    split_inst.outlets = [split, split]

    hx_lane = 1.1 if flip_branches else -1.1
    hx_ctrl_lane = 2.0 if flip_branches else -2.0
    pump_lane = -1.2 if flip_branches else 1.2
    pump_tx_lane = -2.1 if flip_branches else 2.1
    pump_ctrl_lane = 2.0 if flip_branches else -2.0

    # Exchanger + control loop branch
    hx_inst = spec.add_motif("exchanger_unit", role="exchanger_branch", parent_id=split_inst.id)
    v_hx_in = m.isolation(
        spec, rng, hx_inst.id, col=2.8, lane=hx_lane, state="open",
        role="exchanger_branch_inlet_isolation",
    )
    hx_unit = spec.add_node(hx_inst.id, "exchanger", col=3.9, lane=hx_lane, role="branch_exchanger")
    hx_inst.inlets = [v_hx_in]
    hx_inst.outlets = [hx_unit]
    cl_hx = m.add_control_loop(
        spec, rng, col=5.0, lane=hx_lane, measurement=meas_hx,
        valve_state="open", controller_lane=hx_ctrl_lane,
    )

    # Pump train + exchanger + cross-lane control loop branch
    pt = m.add_pump_train(
        spec, rng, col=2.8, lane=pump_lane,
        suction_state=st["branch_b"], discharge_state="open",
    )
    p_hx_inst = spec.add_motif("exchanger_unit", role="pump_exchanger_branch", parent_id=split_inst.id)
    hx_p = spec.add_node(p_hx_inst.id, "exchanger", col=6.7, lane=pump_lane, role="pump_branch_exchanger")
    p_hx_inst.inlets = [hx_p]
    p_hx_inst.outlets = [hx_p]
    cl_p = m.add_control_loop_on_unit(
        spec, rng, unit_id=hx_p, unit_col=6.7, unit_lane=pump_lane,
        cv_col=7.8, cv_lane=pump_lane, measurement=meas_pump, valve_state="open",
        tx_lane=pump_tx_lane, ctrl_lane=pump_ctrl_lane, role="cross_lane_control_loop",
    )
    spec.series(hx_p, cl_p.inlets[0])

    merge_inst = spec.add_motif("mixer", role="branch_merge", params={"branches": 2})
    merge = spec.add_node(merge_inst.id, "junction", col=8.8, lane=0.0, role="main_merge")
    merge_inst.inlets = [merge, merge]
    merge_inst.outlets = [merge]

    rel = m.add_relief_discharge(spec, rng, col=9.7, lane=0.0, vent_lane=-2.0)
    vt_lane = 3.1 if flip_branches else 2.8
    vt = m.add_vessel_transfer(
        spec, rng, col=10.5, lane=vt_lane,
        suction_state=st["series"], discharge_state="open",
    )

    spec.series(tk.outlets[0], split, role="inter_motif")
    hx_port = "S" if flip_branches else "N"
    pump_port = "N" if flip_branches else "S"
    spec.add_link(split, v_hx_in, hx_port, "W", role="exchanger_branch_feed")
    spec.series(v_hx_in, hx_unit, cl_hx.inlets[0])
    spec.add_link(cl_hx.outlets[0], merge, "E", hx_port, role="exchanger_branch_return")

    spec.add_link(split, pt.inlets[0], pump_port, "W", role="pump_branch_feed")
    spec.series(pt.outlets[0], hx_p)
    spec.add_link(cl_p.outlets[0], merge, "E", pump_port, role="pump_branch_return")

    spec.series(merge, rel.inlets[0], role="inter_motif")
    spec.add_link(rel.outlets[0], vt.inlets[0], "S", "W", role="inter_motif")


def _build_parallel_pumps_branches(spec, rng):
    """Medium family: parallel pumps feeding separate treatment branches and a merge."""
    pattern_name = rng.choice(["branch_blocked", "bypass_active"])
    st = _pick_valve_pattern(rng, pattern_name)
    flip_branches = rng.choice([False, True])
    flip_pump_block = rng.choice([False, True])
    measurement = rng.choice(MEASUREMENTS)

    upper_pump_state = st["branch_b"] if flip_pump_block else "open"
    lower_pump_state = "open" if flip_pump_block else st["branch_b"]

    spec.variants = {
        "pattern": pattern_name,
        "branches_flipped": flip_branches,
        "pump_block_branch": "upper" if flip_pump_block else "lower",
        "measurement": measurement,
    }

    tk = m.add_tank_level(spec, rng, col=0.0, lane=0.0, outlet_state="open")
    pp = m.add_parallel_pumps(
        spec, rng, col=1.9, lane=0.0, upper_lane=-1.1, lower_lane=1.1,
        upper_state=upper_pump_state, lower_state=lower_pump_state,
    )

    split_inst = spec.add_motif("splitter", role="post_pump_split", params={"branches": 2})
    split = spec.add_node(split_inst.id, "junction", col=7.5, lane=0.0, role="treatment_split")
    split_inst.inlets = [split]
    split_inst.outlets = [split, split]

    cl_lane = 1.1 if flip_branches else -1.1
    cl_tx_lane = 2.0 if flip_branches else -2.0
    byp_lane = -1.1 if flip_branches else 1.1
    byp_sub_lane = -2.0 if flip_branches else 2.0
    rel_vent_lane = 2.1 if flip_branches else -2.0

    # Control loop branch (tx outside, controller at 0.0 crossing branch)
    cl_branch = m.add_control_loop(
        spec, rng, col=8.5, lane=cl_lane, measurement=measurement,
        valve_state="open", controller_lane=0.0, tx_lane=cl_tx_lane,
    )
    # Exchanger bypass + relief discharge venting across the opposite branch
    byp_branch = m.add_exchanger_bypass(
        spec, rng, col=8.4, lane=byp_lane, bypass_lane=byp_sub_lane,
        main_state=st["main"], bypass_state=st["bypass"],
    )
    rel = m.add_relief_discharge(spec, rng, col=11.6, lane=byp_lane, vent_lane=rel_vent_lane)

    merge_inst = spec.add_motif("mixer", role="treatment_merge", params={"branches": 2})
    merge_col = 15.0 if flip_branches else 14.0
    merge = spec.add_node(merge_inst.id, "junction", col=merge_col, lane=0.0, role="treatment_merge")
    merge_inst.inlets = [merge, merge]
    merge_inst.outlets = [merge]

    vt_lane = 3.5 if flip_branches else 3.2
    vt = m.add_vessel_transfer(
        spec, rng, col=8.5, lane=vt_lane,
        suction_state=st["series"], discharge_state="open",
    )

    spec.series(tk.outlets[0], pp.inlets[0], role="inter_motif")
    spec.series(pp.outlets[0], split, role="inter_motif")
    cl_port = "S" if flip_branches else "N"
    byp_port = "N" if flip_branches else "S"
    spec.add_link(split, cl_branch.inlets[0], cl_port, "W", role="control_treatment")
    spec.add_link(cl_branch.outlets[0], merge, "E", cl_port, role="control_treatment")
    spec.add_link(split, byp_branch.inlets[0], byp_port, "W", role="bypass_treatment")
    spec.series(byp_branch.outlets[0], rel.inlets[0], role="bypass_treatment")
    spec.add_link(rel.outlets[0], merge, "E", byp_port, role="bypass_treatment")
    spec.add_link(merge, vt.inlets[0], "E", "W", role="inter_motif")


def _build_multi_source_train(spec, rng):
    """Medium family: two explicit source branches feeding a mixer and downstream train."""
    pattern_name = rng.choice(["branch_blocked", "bypass_active", "series_blocked"])
    st = _pick_valve_pattern(rng, pattern_name)
    flip_sources = rng.choice([False, True])
    swap_downstream = rng.choice([False, True])
    bypass_side = rng.choice(["above", "below"])
    measurement = rng.choice(MEASUREMENTS)

    spec.variants = {
        "pattern": pattern_name,
        "sources_flipped": flip_sources,
        "downstream_order": "relief_first" if swap_downstream else "bypass_first",
        "bypass_side": bypass_side,
        "measurement": measurement,
    }

    pt_lane = 1.1 if flip_sources else -1.1
    cl_lane = -1.1 if flip_sources else 1.1
    cl_ctrl_lane = 2.0 if flip_sources else -2.0

    tk_pt = m.add_tank_level(spec, rng, col=0.0, lane=pt_lane, outlet_state="open")
    pt = m.add_pump_train(spec, rng, col=2.0, lane=pt_lane, suction_state="open", discharge_state="open")
    spec.series(tk_pt.outlets[0], pt.inlets[0], role="pump_source_train")

    tk_cl = m.add_tank_level(spec, rng, col=0.0, lane=cl_lane, outlet_state=st["branch_b"])
    cl = m.add_control_loop(
        spec, rng, col=2.1, lane=cl_lane, measurement=measurement,
        valve_state="open", controller_lane=cl_ctrl_lane,
    )
    spec.series(tk_cl.outlets[0], cl.inlets[0], role="control_source_train")

    mix_inst = spec.add_motif("mixer", role="multi_source_mixer", params={"sources": 2})
    mix = spec.add_node(mix_inst.id, "junction", col=5.9, lane=0.0, role="source_mixer")
    mix_inst.inlets = [mix, mix]
    mix_inst.outlets = [mix]
    pt_port = "S" if flip_sources else "N"
    cl_port = "N" if flip_sources else "S"
    spec.add_link(pt.outlets[0], mix, "E", pt_port, role="pump_source_to_mixer")
    spec.add_link(cl.outlets[0], mix, "E", cl_port, role="control_source_to_mixer")

    bypass_lane = -1.1 if bypass_side == "above" else 1.1
    vt_lane = 2.9 if flip_sources else 2.8

    if not swap_downstream:
        byp = m.add_exchanger_bypass(
            spec, rng, col=6.9, lane=0.0, bypass_lane=bypass_lane,
            main_state=st["main"], bypass_state=st["bypass"],
        )
        rel = m.add_relief_discharge(spec, rng, col=10.5, lane=0.0, vent_lane=-1.9)
        vt = m.add_vessel_transfer(
            spec, rng, col=8.5, lane=vt_lane,
            suction_state=st["series"], discharge_state="open",
        )
        spec.series(mix, byp.inlets[0], role="inter_motif")
        spec.series(byp.outlets[0], rel.inlets[0], role="inter_motif")
        spec.add_link(rel.outlets[0], vt.inlets[0], "S", "W", role="inter_motif")
    else:
        rel = m.add_relief_discharge(spec, rng, col=6.9, lane=0.0, vent_lane=-1.9)
        byp = m.add_exchanger_bypass(
            spec, rng, col=9.4, lane=0.0, bypass_lane=bypass_lane,
            main_state=st["main"], bypass_state=st["bypass"],
        )
        vt = m.add_vessel_transfer(
            spec, rng, col=8.5, lane=vt_lane,
            suction_state=st["series"], discharge_state="open",
        )
        spec.series(mix, rel.inlets[0], role="inter_motif")
        spec.series(rel.outlets[0], byp.inlets[0], role="inter_motif")
        spec.add_link(byp.outlets[0], vt.inlets[0], "E", "W", role="inter_motif")


# ---------------------------------------------------------------------------
# HARD families (12-15 equipment, 5-7 crossings)
# ---------------------------------------------------------------------------


def _build_nested_branch(spec, rng):
    """Hard family: outer parallel branches with nested bypass & parallel pumps, plus lower-band downstream."""
    pattern_name = rng.choice(["bypass_active", "branch_blocked"])
    st = _pick_valve_pattern(rng, pattern_name)
    flip_branches = rng.choice([False, True])
    flip_pump_block = rng.choice([False, True])
    swap_band2 = rng.choice([False, True])
    meas_byp, meas_pp, meas_ds = rng.sample(MEASUREMENTS, 3)
    vt_discharge = rng.choice(["open", "closed"])

    upper_pump_state = st["branch_b"] if flip_pump_block else "open"
    lower_pump_state = "open" if flip_pump_block else st["branch_b"]

    spec.variants = {
        "pattern": pattern_name,
        "branches_flipped": flip_branches,
        "pump_block_branch": "upper" if flip_pump_block else "lower",
        "band2_order": "control_first" if swap_band2 else "exchanger_first",
        "measurements": {"bypass_branch": meas_byp, "pump_branch": meas_pp, "downstream": meas_ds},
        "vt_discharge": vt_discharge,
    }

    tk = m.add_tank_level(spec, rng, col=0.0, lane=0.0, outlet_state="open")

    outer_split_inst = spec.add_motif("splitter", role="outer_split", params={"branches": 2})
    outer_split = spec.add_node(outer_split_inst.id, "junction", col=1.9, lane=0.0, role="outer_split")
    outer_split_inst.inlets = [outer_split]
    outer_split_inst.outlets = [outer_split, outer_split]

    if not flip_branches:
        byp_lane, byp_sub, byp_ctrl, byp_tx = -1.3, -2.2, -0.1, -2.2
        pp_lane, pp_up, pp_lo, pp_ctrl = 1.4, 0.7, 2.1, -2.3
        byp_port, pp_port = "N", "S"
    else:
        byp_lane, byp_sub, byp_ctrl, byp_tx = 1.3, 2.2, 0.1, 2.2
        pp_lane, pp_up, pp_lo, pp_ctrl = -1.4, -2.1, -0.7, 2.3
        byp_port, pp_port = "S", "N"

    byp_nested = m.add_exchanger_bypass(
        spec, rng, col=3.0, lane=byp_lane, bypass_lane=byp_sub,
        main_state=st["main"], bypass_state=st["bypass"],
        parent_id=outer_split_inst.id, role="nested_exchanger_bypass",
    )
    cl_byp = m.add_control_loop(
        spec, rng, col=6.6, lane=byp_lane, measurement=meas_byp,
        valve_state="open", controller_lane=byp_ctrl, tx_lane=byp_tx,
        parent_id=outer_split_inst.id, role="bypass_branch_control",
    )
    spec.series(byp_nested.outlets[0], cl_byp.inlets[0])

    pp = m.add_parallel_pumps(
        spec, rng, col=2.9, lane=pp_lane, upper_lane=pp_up, lower_lane=pp_lo,
        upper_state=upper_pump_state, lower_state=lower_pump_state,
        parent_id=outer_split_inst.id, role="nested_parallel_pumps",
    )
    cl_pp = m.add_control_loop(
        spec, rng, col=9.2, lane=pp_lane, measurement=meas_pp,
        valve_state="open", controller_lane=pp_ctrl,
        parent_id=outer_split_inst.id, role="pump_branch_control",
    )
    spec.series(pp.outlets[0], cl_pp.inlets[0])

    outer_merge_inst = spec.add_motif("mixer", role="outer_merge", params={"branches": 2})
    outer_merge = spec.add_node(outer_merge_inst.id, "junction", col=11.4, lane=0.0, role="outer_merge")
    outer_merge_inst.inlets = [outer_merge, outer_merge]
    outer_merge_inst.outlets = [outer_merge]

    rel = m.add_relief_discharge(spec, rng, col=12.4, lane=0.0, vent_lane=-2.1)
    band2_lane = 3.8 if flip_branches else 3.6

    if not swap_band2:
        hx_tr = m.add_exchanger_train(
            spec, rng, col=1.0, lane=band2_lane, inlet_state="open",
            outlet_state="open", with_temp_tx=True, tx_side="S",
        )
        cl_ds = m.add_control_loop(
            spec, rng, col=5.0, lane=band2_lane, measurement=meas_ds,
            valve_state="open", controller_lane=band2_lane - 0.9,
        )
        vt = m.add_vessel_transfer(
            spec, rng, col=7.4, lane=band2_lane, suction_state="open",
            discharge_state=vt_discharge,
        )
        band2_inlet = hx_tr.inlets[0]
        spec.series(hx_tr.outlets[0], cl_ds.inlets[0], role="inter_motif")
        spec.series(cl_ds.outlets[0], vt.inlets[0], role="inter_motif")
    else:
        cl_ds = m.add_control_loop(
            spec, rng, col=1.0, lane=band2_lane, measurement=meas_ds,
            valve_state="open", controller_lane=band2_lane - 0.9,
        )
        hx_tr = m.add_exchanger_train(
            spec, rng, col=3.4, lane=band2_lane, inlet_state="open",
            outlet_state="open", with_temp_tx=True, tx_side="S",
        )
        vt = m.add_vessel_transfer(
            spec, rng, col=7.4, lane=band2_lane, suction_state="open",
            discharge_state=vt_discharge,
        )
        band2_inlet = cl_ds.inlets[0]
        spec.series(cl_ds.outlets[0], hx_tr.inlets[0], role="inter_motif")
        spec.series(hx_tr.outlets[0], vt.inlets[0], role="inter_motif")

    spec.series(tk.outlets[0], outer_split, role="inter_motif")
    spec.add_link(outer_split, byp_nested.inlets[0], byp_port, "W", role="outer_bypass_feed")
    spec.add_link(cl_byp.outlets[0], outer_merge, "E", byp_port, role="outer_bypass_return")
    spec.add_link(outer_split, pp.inlets[0], pp_port, "W", role="outer_pump_feed")
    spec.add_link(cl_pp.outlets[0], outer_merge, "E", pp_port, role="outer_pump_return")

    spec.series(outer_merge, rel.inlets[0], role="inter_motif")
    spec.add_link(rel.outlets[0], band2_inlet, "S", "W", role="band_transfer")


def _build_multi_source_nested(spec, rng):
    """Hard family: two sources feeding a mixer, then outer split with nested bypass & parallel pumps."""
    pattern_name = rng.choice(["bypass_active", "branch_blocked"])
    st = _pick_valve_pattern(rng, pattern_name)
    flip_sources = rng.choice([False, True])
    flip_branches = rng.choice([False, True])
    flip_pump_block = rng.choice([False, True])
    meas_src, meas_byp, meas_pp = rng.sample(MEASUREMENTS, 3)
    vt_discharge = rng.choice(["open", "closed"])

    upper_pump_state = st["branch_b"] if flip_pump_block else "open"
    lower_pump_state = "open" if flip_pump_block else st["branch_b"]

    spec.variants = {
        "pattern": pattern_name,
        "sources_flipped": flip_sources,
        "branches_flipped": flip_branches,
        "pump_block_branch": "upper" if flip_pump_block else "lower",
        "measurements": {"source": meas_src, "bypass_branch": meas_byp, "pump_branch": meas_pp},
        "vt_discharge": vt_discharge,
    }

    # Source trains
    src_pt_lane = 1.0 if flip_sources else -1.0
    src_cl_lane = -1.0 if flip_sources else 1.0
    src_cl_ctrl = 2.1 if flip_sources else -2.1

    tk_pt = m.add_tank_level(spec, rng, col=0.0, lane=src_pt_lane, outlet_state="open")
    pt1 = m.add_pump_train(spec, rng, col=2.0, lane=src_pt_lane, suction_state="open", discharge_state="open")
    spec.series(tk_pt.outlets[0], pt1.inlets[0])

    tk_cl = m.add_tank_level(spec, rng, col=0.0, lane=src_cl_lane, outlet_state="open")
    cl_src = m.add_control_loop(
        spec, rng, col=2.1, lane=src_cl_lane, measurement=meas_src,
        valve_state="open", controller_lane=src_cl_ctrl,
    )
    spec.series(tk_cl.outlets[0], cl_src.inlets[0])

    mix1 = spec.add_motif("mixer", role="source_mixer", params={"sources": 2})
    j_mix1 = spec.add_node(mix1.id, "junction", col=5.9, lane=0.0, role="source_mixer")
    mix1.inlets = [j_mix1, j_mix1]
    mix1.outlets = [j_mix1]
    src_pt_port = "S" if flip_sources else "N"
    src_cl_port = "N" if flip_sources else "S"
    spec.add_link(pt1.outlets[0], j_mix1, "E", src_pt_port, role="source_pump_merge")
    spec.add_link(cl_src.outlets[0], j_mix1, "E", src_cl_port, role="source_control_merge")

    split2 = spec.add_motif("splitter", role="nested_split", params={"branches": 2})
    j_split2 = spec.add_node(split2.id, "junction", col=7.0, lane=0.0, role="process_split")
    split2.inlets = [j_split2]
    split2.outlets = [j_split2, j_split2]
    spec.series(j_mix1, j_split2)

    if not flip_branches:
        byp_lane, byp_sub, byp_ctrl = -1.2, -2.1, -2.1
        pp_lane, pp_up, pp_lo, pp_tx, pp_ctrl = 1.3, 0.6, 2.0, 2.2, -2.2
        byp_port, pp_port = "N", "S"
    else:
        byp_lane, byp_sub, byp_ctrl = 1.2, 2.1, 2.1
        pp_lane, pp_up, pp_lo, pp_tx, pp_ctrl = -1.3, -2.0, -0.6, -2.2, 2.2
        byp_port, pp_port = "S", "N"

    byp = m.add_exchanger_bypass(
        spec, rng, col=8.1, lane=byp_lane, bypass_lane=byp_sub,
        main_state=st["main"], bypass_state=st["bypass"],
        parent_id=split2.id,
    )
    cl_byp = m.add_control_loop(
        spec, rng, col=11.7, lane=byp_lane, measurement=meas_byp,
        valve_state="open", controller_lane=byp_ctrl, parent_id=split2.id,
    )
    spec.series(byp.outlets[0], cl_byp.inlets[0])

    pp = m.add_parallel_pumps(
        spec, rng, col=8.0, lane=pp_lane, upper_lane=pp_up, lower_lane=pp_lo,
        upper_state=upper_pump_state, lower_state=lower_pump_state, parent_id=split2.id,
    )
    p_hx_inst = spec.add_motif("exchanger_unit", role="pump_exchanger_branch", parent_id=split2.id)
    hx_p = spec.add_node(p_hx_inst.id, "exchanger", col=13.5, lane=pp_lane, role="pump_branch_exchanger")
    p_hx_inst.inlets = [hx_p]
    p_hx_inst.outlets = [hx_p]
    cl_pp = m.add_control_loop_on_unit(
        spec, rng, unit_id=hx_p, unit_col=13.5, unit_lane=pp_lane,
        cv_col=14.6, cv_lane=pp_lane, measurement=meas_pp, valve_state="open",
        tx_lane=pp_tx, ctrl_lane=pp_ctrl, parent_id=split2.id, role="pump_branch_control",
    )
    spec.series(pp.outlets[0], hx_p, cl_pp.inlets[0])

    mix2 = spec.add_motif("mixer", role="final_merge", params={"branches": 2})
    j_mix2 = spec.add_node(mix2.id, "junction", col=15.6, lane=0.0, role="final_merge")
    mix2.inlets = [j_mix2, j_mix2]
    mix2.outlets = [j_mix2]
    spec.add_link(j_split2, byp.inlets[0], byp_port, "W", role="bypass_split")
    spec.add_link(j_split2, pp.inlets[0], pp_port, "W", role="pump_split")
    spec.add_link(cl_byp.outlets[0], j_mix2, "E", byp_port, role="bypass_merge")
    spec.add_link(cl_pp.outlets[0], j_mix2, "E", pp_port, role="pump_merge")

    # Band 2 (lower rows): relief + vessel_transfer
    band2_lane = 3.7
    rel = m.add_relief_discharge(spec, rng, col=6.0, lane=band2_lane, vent_lane=band2_lane + 0.9)
    vt = m.add_vessel_transfer(
        spec, rng, col=8.5, lane=band2_lane, suction_state="open",
        discharge_state=vt_discharge,
    )
    spec.add_link(j_mix2, rel.inlets[0], "E", "W", role="band_transfer")
    spec.series(rel.outlets[0], vt.inlets[0])


def _build_dual_stage_nested(spec, rng):
    """Hard family: two sequential parallel-split stages connected via mid-train relief to vessel transfer."""
    pattern_name = rng.choice(["bypass_active", "branch_blocked"])
    st = _pick_valve_pattern(rng, pattern_name)
    flip_stage1 = rng.choice([False, True])
    flip_stage2 = rng.choice([False, True])
    flip_pump_block = rng.choice([False, True])
    meas_s1_a, meas_s1_b, meas_s2 = rng.sample(MEASUREMENTS, 3)
    vt_discharge = rng.choice(["open", "closed"])

    upper_pump_state = st["branch_b"] if flip_pump_block else "open"
    lower_pump_state = "open" if flip_pump_block else st["branch_b"]

    spec.variants = {
        "pattern": pattern_name,
        "stage1_flipped": flip_stage1,
        "stage2_flipped": flip_stage2,
        "pump_block_branch": "upper" if flip_pump_block else "lower",
        "measurements": {"stage1_bypass": meas_s1_a, "stage1_pump": meas_s1_b, "stage2": meas_s2},
        "vt_discharge": vt_discharge,
    }

    tk = m.add_tank_level(spec, rng, col=0.0, lane=0.0, outlet_state="open")

    # Stage 1 parallel split (Band 1, centered around lane 0.0)
    s1_split_inst = spec.add_motif("splitter", role="stage1_split", params={"branches": 2})
    s1_split = spec.add_node(s1_split_inst.id, "junction", col=1.9, lane=0.0, role="stage1_split")
    s1_split_inst.inlets = [s1_split]
    s1_split_inst.outlets = [s1_split, s1_split]

    if not flip_stage1:
        byp_lane, byp_sub, byp_ctrl, byp_tx = -1.3, -2.2, -0.1, -2.2
        pp_lane, pp_up, pp_lo, pp_ctrl = 1.4, 0.7, 2.1, -2.3
        byp_port, pp_port = "N", "S"
    else:
        byp_lane, byp_sub, byp_ctrl, byp_tx = 1.3, 2.2, 0.1, 2.2
        pp_lane, pp_up, pp_lo, pp_ctrl = -1.4, -2.1, -0.7, 2.3
        byp_port, pp_port = "S", "N"

    byp1 = m.add_exchanger_bypass(
        spec, rng, col=3.0, lane=byp_lane, bypass_lane=byp_sub,
        main_state=st["main"], bypass_state=st["bypass"],
        parent_id=s1_split_inst.id, role="stage1_nested_bypass",
    )
    cl1_a = m.add_control_loop(
        spec, rng, col=6.6, lane=byp_lane, measurement=meas_s1_a,
        valve_state="open", controller_lane=byp_ctrl, tx_lane=byp_tx,
        parent_id=s1_split_inst.id, role="stage1_bypass_control",
    )
    spec.series(byp1.outlets[0], cl1_a.inlets[0])

    pp1 = m.add_parallel_pumps(
        spec, rng, col=2.9, lane=pp_lane, upper_lane=pp_up, lower_lane=pp_lo,
        upper_state=upper_pump_state, lower_state=lower_pump_state,
        parent_id=s1_split_inst.id, role="stage1_parallel_pumps",
    )
    cl1_b = m.add_control_loop(
        spec, rng, col=9.2, lane=pp_lane, measurement=meas_s1_b,
        valve_state="open", controller_lane=pp_ctrl,
        parent_id=s1_split_inst.id, role="stage1_pump_control",
    )
    spec.series(pp1.outlets[0], cl1_b.inlets[0])

    s1_merge_inst = spec.add_motif("mixer", role="stage1_merge", params={"branches": 2})
    s1_merge = spec.add_node(s1_merge_inst.id, "junction", col=11.4, lane=0.0, role="stage1_merge")
    s1_merge_inst.inlets = [s1_merge, s1_merge]
    s1_merge_inst.outlets = [s1_merge]

    rel = m.add_relief_discharge(spec, rng, col=12.4, lane=0.0, vent_lane=-2.1)

    spec.series(tk.outlets[0], s1_split, role="inter_motif")
    spec.add_link(s1_split, byp1.inlets[0], byp_port, "W", role="stage1_bypass_feed")
    spec.add_link(cl1_a.outlets[0], s1_merge, "E", byp_port, role="stage1_bypass_return")
    spec.add_link(s1_split, pp1.inlets[0], pp_port, "W", role="stage1_pump_feed")
    spec.add_link(cl1_b.outlets[0], s1_merge, "E", pp_port, role="stage1_pump_return")
    spec.series(s1_merge, rel.inlets[0], role="inter_motif")

    # Stage 2 parallel split (Band 2, centered around lane 5.3 to leave clear band_transfer corridor)
    s2_mid = 5.3
    s2_split_inst = spec.add_motif("splitter", role="stage2_split", params={"branches": 2})
    s2_split = spec.add_node(s2_split_inst.id, "junction", col=1.0, lane=s2_mid, role="stage2_split")
    s2_split_inst.inlets = [s2_split]
    s2_split_inst.outlets = [s2_split, s2_split]

    if not flip_stage2:
        hx2_lane = s2_mid - 1.0
        pt2_lane = s2_mid + 1.0
        cl2_ctrl = s2_mid - 1.9
        hx2_port, pt2_port = "N", "S"
    else:
        hx2_lane = s2_mid + 1.0
        pt2_lane = s2_mid - 1.0
        cl2_ctrl = s2_mid + 1.9
        hx2_port, pt2_port = "S", "N"

    hx2 = m.add_exchanger_train(
        spec, rng, col=2.1, lane=hx2_lane, inlet_state="open",
        outlet_state="open", with_temp_tx=False,
        parent_id=s2_split_inst.id, role="stage2_exchanger_train",
    )
    pt2 = m.add_pump_train(
        spec, rng, col=2.1, lane=pt2_lane, suction_state="open", discharge_state="open",
        parent_id=s2_split_inst.id, role="stage2_pump_train",
    )
    cl2 = m.add_control_loop(
        spec, rng, col=6.0, lane=pt2_lane, measurement=meas_s2,
        valve_state="open", controller_lane=cl2_ctrl,
        parent_id=s2_split_inst.id, role="stage2_cross_control",
    )
    spec.series(pt2.outlets[0], cl2.inlets[0])

    s2_merge_inst = spec.add_motif("mixer", role="stage2_merge", params={"branches": 2})
    s2_merge = spec.add_node(s2_merge_inst.id, "junction", col=8.5, lane=s2_mid, role="stage2_merge")
    s2_merge_inst.inlets = [s2_merge, s2_merge]
    s2_merge_inst.outlets = [s2_merge]

    vt = m.add_vessel_transfer(
        spec, rng, col=9.5, lane=s2_mid, suction_state="open",
        discharge_state=vt_discharge,
    )

    spec.add_link(rel.outlets[0], s2_split, "S", "W", role="band_transfer")
    spec.add_link(s2_split, hx2.inlets[0], hx2_port, "W", role="stage2_hx_feed")
    spec.add_link(hx2.outlets[0], s2_merge, "E", hx2_port, role="stage2_hx_return")
    spec.add_link(s2_split, pt2.inlets[0], pt2_port, "W", role="stage2_pump_feed")
    spec.add_link(cl2.outlets[0], s2_merge, "E", pt2_port, role="stage2_pump_return")
    spec.series(s2_merge, vt.inlets[0], role="inter_motif")


BUILDERS = {
    "series_bypass": _build_series_bypass,
    "series_relief_train": _build_series_relief_train,
    "split_bypass_pump": _build_split_bypass_pump,
    "parallel_branches": _build_parallel_branches,
    "parallel_pumps_branches": _build_parallel_pumps_branches,
    "multi_source_train": _build_multi_source_train,
    "nested_branch": _build_nested_branch,
    "multi_source_nested": _build_multi_source_nested,
    "dual_stage_nested": _build_dual_stage_nested,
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
