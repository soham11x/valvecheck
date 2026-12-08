"""Parameterized P&ID motif library with explicit interfaces and provenance.

Local (col, lane) coordinates are layout hints only. Only explicit links in the
pyDEXPI EngineeringModel create connectivity.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from pydexpi import pydexpi_classes as dex

from valvecheck.schemas import EQUIPMENT_NODE_TYPES

MOTIF_LIBRARY_VERSION = "3.0.0"

DEXPI_TYPES = {
    "tank": dex.Tank,
    "vessel": dex.Vessel,
    "pump": dex.CentrifugalPump,
    "exchanger": dex.TubularHeatExchanger,
    "gate": dex.GateValve,
    "ball": dex.BallValve,
    "check": dex.CheckValve,
    "control": dex.OperatedValve,
    "relief": dex.SpringLoadedGlobeSafetyValve,
}

EQUIPMENT = EQUIPMENT_NODE_TYPES

PREFIX = dict(
    tank="TK",
    vessel="VES",
    pump="P",
    exchanger="HX",
    gate="V",
    ball="V",
    check="CV",
    control="FCV",
    relief="PSV",
    vent="VENT",
    level="LT",
    flow="FT",
    temperature="TT",
    pressure="PT",
    controller="FIC",
    junction="J",
)

MEASUREMENT_PREFIX = {
    "flow": ("FT", "FIC", "FCV"),
    "temperature": ("TT", "TIC", "TCV"),
    "pressure": ("PT", "PIC", "PCV"),
}


@dataclass
class NodeSpec:
    local_id: int
    type: str
    col: float
    lane: float
    motif_id: int
    role: str = ""
    state: str | None = None
    orientation: str | None = None
    tag_prefix: str | None = None
    boundary: str | None = None


@dataclass
class LinkSpec:
    src: int
    dst: int
    start: str = "E"
    end: str = "W"
    signal: bool = False
    role: str = ""


@dataclass
class MotifInstance:
    id: int
    name: str
    version: str
    role: str
    parent_id: int | None = None
    params: dict = field(default_factory=dict)
    inlets: list[int] = field(default_factory=list)
    outlets: list[int] = field(default_factory=list)
    node_ids: list[int] = field(default_factory=list)


@dataclass
class CompositionSpec:
    family: str
    tier: str
    seed: int
    branch_nesting_depth: int
    requested_knobs: dict
    variants: dict = field(default_factory=dict)
    nodes: list[NodeSpec] = field(default_factory=list)
    links: list[LinkSpec] = field(default_factory=list)
    motifs: list[MotifInstance] = field(default_factory=list)

    def add_motif(self, name, role="", parent_id=None, params=None):
        mid = len(self.motifs)
        inst = MotifInstance(
            id=mid,
            name=name,
            version=MOTIF_LIBRARY_VERSION,
            role=role,
            parent_id=parent_id,
            params=params or {},
        )
        self.motifs.append(inst)
        return inst

    def add_node(
        self,
        motif_id,
        kind,
        col,
        lane,
        role="",
        state=None,
        orientation=None,
        tag_prefix=None,
        boundary=None,
    ):
        nid = len(self.nodes)
        self.nodes.append(
            NodeSpec(
                local_id=nid,
                type=kind,
                col=col,
                lane=lane,
                motif_id=motif_id,
                role=role,
                state=state,
                orientation=orientation,
                tag_prefix=tag_prefix,
                boundary=boundary,
            )
        )
        self.motifs[motif_id].node_ids.append(nid)
        return nid

    def add_link(self, src, dst, start="E", end="W", signal=False, role=""):
        self.links.append(
            LinkSpec(src=src, dst=dst, start=start, end=end, signal=signal, role=role)
        )

    def series(self, *node_ids, role="process"):
        for a, b in zip(node_ids, node_ids[1:]):
            self.add_link(a, b, "E", "W", signal=False, role=role)


def isolation(spec, rng, motif_id, col, lane, state="open", role="series_isolation"):
    kind = rng.choice(["gate", "ball"])
    return spec.add_node(motif_id, kind, col, lane, role=role, state=state)


def add_tank_level(spec, rng, col, lane, outlet_state="open", parent_id=None):
    inst = spec.add_motif(
        "tank_level",
        role="source_feed",
        parent_id=parent_id,
        params={"outlet_state": outlet_state},
    )
    tk = spec.add_node(inst.id, "tank", col, lane, role="feed_tank", boundary="source")
    lt = spec.add_node(inst.id, "level", col, lane - 0.85, role="level_transmitter")
    v = isolation(
        spec, rng, inst.id, col + 1.0, lane, state=outlet_state, role="tank_outlet_isolation"
    )
    spec.add_link(tk, lt, "N", "S", signal=True, role="sensing")
    spec.series(tk, v)
    inst.inlets = []  # Terminal source motif (tk has boundary="source")
    inst.outlets = [v]
    return inst


def add_pump_train(
    spec,
    rng,
    col,
    lane,
    suction_state="open",
    discharge_state="open",
    parent_id=None,
    role="pump_train",
):
    inst = spec.add_motif(
        "pump_train",
        role=role,
        parent_id=parent_id,
        params={"suction_state": suction_state, "discharge_state": discharge_state},
    )
    a = isolation(
        spec, rng, inst.id, col, lane, state=suction_state, role="pump_suction_isolation"
    )
    p = spec.add_node(inst.id, "pump", col + 1.0, lane, role="pump")
    c = spec.add_node(
        inst.id, "check", col + 2.0, lane, role="discharge_check", orientation="E"
    )
    b = isolation(
        spec,
        rng,
        inst.id,
        col + 3.0,
        lane,
        state=discharge_state,
        role="pump_discharge_isolation",
    )
    spec.series(a, p, c, b)
    inst.inlets = [a]
    inst.outlets = [b]
    return inst


def add_control_loop(
    spec,
    rng,
    col,
    lane,
    measurement="flow",
    valve_state="open",
    controller_lane=None,
    tx_lane=None,
    sensor_on="vessel",
    parent_id=None,
    role="control_loop",
):
    tx_prefix, ctrl_prefix, cv_prefix = MEASUREMENT_PREFIX[measurement]
    ctrl_lane = lane - 0.85 if controller_lane is None else controller_lane
    inst = spec.add_motif(
        "control_loop",
        role=role,
        parent_id=parent_id,
        params={
            "measurement": measurement,
            "valve_state": valve_state,
            "sensor_on": sensor_on,
        },
    )
    unit = spec.add_node(inst.id, sensor_on, col, lane, role="sensed_unit")
    if tx_lane is None:
        tx_lane = (
            ctrl_lane
            if abs(ctrl_lane - lane) >= 0.7
            else (lane - 0.85 if ctrl_lane <= lane else lane + 0.85)
        )
    tx = spec.add_node(
        inst.id,
        measurement,
        col,
        tx_lane,
        role=f"{measurement}_transmitter",
        tag_prefix=tx_prefix,
    )
    cv = spec.add_node(
        inst.id,
        "control",
        col + 1.4,
        lane,
        role="control_valve",
        state=valve_state,
        tag_prefix=cv_prefix,
    )
    ctrl = spec.add_node(
        inst.id,
        "controller",
        col + 1.4,
        ctrl_lane,
        role="controller",
        tag_prefix=ctrl_prefix,
    )
    spec.series(unit, cv)
    tx_port = "N" if tx_lane <= lane else "S"
    unit_to_tx_end = "S" if tx_port == "N" else "N"
    spec.add_link(unit, tx, tx_port, unit_to_tx_end, signal=True, role="sensing")
    spec.add_link(tx, ctrl, "E", "W", signal=True, role="measurement_signal")
    spec.add_link(
        ctrl,
        cv,
        "S" if ctrl_lane < lane else "N",
        "N" if ctrl_lane < lane else "S",
        signal=True,
        role="actuation",
    )
    inst.inlets = [unit]
    inst.outlets = [cv]
    return inst


def add_control_loop_on_unit(
    spec,
    rng,
    unit_id,
    unit_col,
    unit_lane,
    cv_col,
    cv_lane,
    measurement="flow",
    valve_state="open",
    tx_lane=None,
    ctrl_lane=None,
    parent_id=None,
    role="control_loop",
):
    """Control loop whose transmitter senses an existing equipment node."""
    tx_prefix, ctrl_prefix, cv_prefix = MEASUREMENT_PREFIX[measurement]
    tx_lane = unit_lane - 0.85 if tx_lane is None else tx_lane
    ctrl_lane = cv_lane - 0.85 if ctrl_lane is None else ctrl_lane
    inst = spec.add_motif(
        "control_loop",
        role=role,
        parent_id=parent_id,
        params={"measurement": measurement, "valve_state": valve_state},
    )
    tx = spec.add_node(
        inst.id,
        measurement,
        unit_col,
        tx_lane,
        role=f"{measurement}_transmitter",
        tag_prefix=tx_prefix,
    )
    cv = spec.add_node(
        inst.id,
        "control",
        cv_col,
        cv_lane,
        role="control_valve",
        state=valve_state,
        tag_prefix=cv_prefix,
    )
    ctrl = spec.add_node(
        inst.id,
        "controller",
        cv_col,
        ctrl_lane,
        role="controller",
        tag_prefix=ctrl_prefix,
    )
    u_side = "N" if tx_lane < unit_lane else "S"
    t_side = "S" if tx_lane < unit_lane else "N"
    spec.add_link(unit_id, tx, u_side, t_side, signal=True, role="sensing")
    spec.add_link(tx, ctrl, "E", "W", signal=True, role="measurement_signal")
    c_side = "S" if ctrl_lane < cv_lane else "N"
    v_side = "N" if ctrl_lane < cv_lane else "S"
    spec.add_link(ctrl, cv, c_side, v_side, signal=True, role="actuation")
    inst.inlets = [cv]
    inst.outlets = [cv]
    return inst


def add_exchanger_bypass(
    spec,
    rng,
    col,
    lane,
    bypass_lane=None,
    main_state="open",
    bypass_state="closed",
    parent_id=None,
    role="exchanger_bypass",
):
    """Clean parallel exchanger + bypass without artificial woven crossings."""
    b_lane = lane - 0.85 if bypass_lane is None else bypass_lane
    inst = spec.add_motif(
        "exchanger_bypass",
        role=role,
        parent_id=parent_id,
        params={"main_state": main_state, "bypass_state": bypass_state},
    )
    split = spec.add_node(inst.id, "junction", col, lane, role="bypass_split")
    v_main = isolation(
        spec, rng, inst.id, col + 0.9, lane, state=main_state, role="exchanger_isolation"
    )
    hx = spec.add_node(inst.id, "exchanger", col + 1.9, lane, role="exchanger")
    v_byp = isolation(
        spec,
        rng,
        inst.id,
        col + 1.4,
        b_lane,
        state=bypass_state,
        role="bypass_isolation",
    )
    join = spec.add_node(inst.id, "junction", col + 2.8, lane, role="bypass_merge")
    spec.series(split, v_main, hx, join)
    b_side = "N" if b_lane < lane else "S"
    spec.add_link(split, v_byp, b_side, "W", signal=False, role="bypass_branch")
    spec.add_link(v_byp, join, "E", b_side, signal=False, role="bypass_branch")
    inst.inlets = [split]
    inst.outlets = [join]
    return inst


def add_exchanger_train(
    spec,
    rng,
    col,
    lane,
    inlet_state="open",
    outlet_state="open",
    with_temp_tx=False,
    tx_side="N",
    parent_id=None,
    role="exchanger_train",
):
    inst = spec.add_motif(
        "exchanger_train",
        role=role,
        parent_id=parent_id,
        params={
            "inlet_state": inlet_state,
            "outlet_state": outlet_state,
            "with_temp_tx": with_temp_tx,
        },
    )
    v1 = isolation(
        spec, rng, inst.id, col, lane, state=inlet_state, role="train_inlet_isolation"
    )
    hx1 = spec.add_node(inst.id, "exchanger", col + 1.0, lane, role="exchanger_1")
    hx2 = spec.add_node(inst.id, "exchanger", col + 2.0, lane, role="exchanger_2")
    v2 = isolation(
        spec,
        rng,
        inst.id,
        col + 3.0,
        lane,
        state=outlet_state,
        role="train_outlet_isolation",
    )
    spec.series(v1, hx1, hx2, v2)
    if with_temp_tx:
        t_lane = lane - 0.85 if tx_side == "N" else lane + 0.85
        tt = spec.add_node(
            inst.id,
            "temperature",
            col + 1.0,
            t_lane,
            role="temperature_transmitter",
            tag_prefix="TT",
        )
        spec.add_link(
            hx1, tt, tx_side, "S" if tx_side == "N" else "N", signal=True, role="sensing"
        )
    inst.inlets = [v1]
    inst.outlets = [v2]
    return inst


def add_parallel_pumps(
    spec,
    rng,
    col,
    lane,
    upper_lane,
    lower_lane,
    upper_state="open",
    lower_state="closed",
    parent_id=None,
    role="parallel_pumps",
):
    inst = spec.add_motif(
        "parallel_pumps",
        role=role,
        parent_id=parent_id,
        params={"upper_state": upper_state, "lower_state": lower_state},
    )
    split = spec.add_node(inst.id, "junction", col, lane, role="pump_split")
    join = spec.add_node(inst.id, "junction", col + 4.8, lane, role="pump_merge")
    up = add_pump_train(
        spec,
        rng,
        col + 0.9,
        upper_lane,
        suction_state=upper_state,
        discharge_state="open",
        parent_id=inst.id,
        role="parallel_pump_branch_a",
    )
    lo = add_pump_train(
        spec,
        rng,
        col + 0.9,
        lower_lane,
        suction_state=lower_state,
        discharge_state="open",
        parent_id=inst.id,
        role="parallel_pump_branch_b",
    )
    spec.add_link(split, up.inlets[0], "N", "W", signal=False, role="pump_branch_a")
    spec.add_link(up.outlets[0], join, "E", "N", signal=False, role="pump_branch_a")
    spec.add_link(split, lo.inlets[0], "S", "W", signal=False, role="pump_branch_b")
    spec.add_link(lo.outlets[0], join, "E", "S", signal=False, role="pump_branch_b")
    inst.inlets = [split]
    inst.outlets = [join]
    return inst


def add_relief_discharge(
    spec, rng, col, lane, vent_lane=None, parent_id=None, role="relief_discharge"
):
    v_lane = lane - 0.9 if vent_lane is None else vent_lane
    inst = spec.add_motif("relief_discharge", role=role, parent_id=parent_id, params={})
    j = spec.add_node(inst.id, "junction", col, lane, role="relief_tap")
    psv = spec.add_node(
        inst.id, "relief", col + 1.0, v_lane, role="relief_valve", state="open"
    )
    vent = spec.add_node(
        inst.id, "vent", col + 2.3, v_lane, role="vent_sink", boundary="sink"
    )
    ves = spec.add_node(inst.id, "vessel", col + 1.5, lane, role="protected_vessel")
    j_side = "N" if v_lane < lane else "S"
    spec.add_link(j, psv, j_side, "W", signal=False, role="relief_inlet")
    spec.add_link(psv, vent, "E", "W", signal=False, role="relief_discharge")
    spec.series(j, ves)
    inst.inlets = [j]
    inst.outlets = [ves]
    return inst


def add_vessel_transfer(
    spec,
    rng,
    col,
    lane,
    suction_state="open",
    discharge_state="open",
    parent_id=None,
    role="vessel_transfer",
):
    inst = spec.add_motif(
        "vessel_transfer",
        role=role,
        parent_id=parent_id,
        params={"suction_state": suction_state, "discharge_state": discharge_state},
    )
    ves = spec.add_node(inst.id, "vessel", col, lane, role="source_vessel")
    pt = add_pump_train(
        spec,
        rng,
        col + 1.0,
        lane,
        suction_state=suction_state,
        discharge_state=discharge_state,
        parent_id=inst.id,
        role="transfer_pump_train",
    )
    tk = spec.add_node(
        inst.id, "tank", col + 5.0, lane, role="receiving_tank", boundary="sink"
    )
    spec.add_link(ves, pt.inlets[0], "E", "W", signal=False, role="transfer_suction")
    spec.add_link(
        pt.outlets[0], tk, "E", "W", signal=False, role="transfer_discharge"
    )
    inst.inlets = [ves]
    inst.outlets = []  # Terminal sink motif (tk has boundary="sink")
    return inst
