"""Unit tests for canonical v4 graph solvers (FlowEngine, FaultEngine, SignalEngine)."""
from __future__ import annotations

from valvecheck.schemas import CanonicalGraph, EdgeType, GraphEdge, GraphNode
from valvecheck.solver import FaultEngine, FlowEngine, SignalEngine


def _node(nid: str, tag: str, ntype: str, state: str | None = None) -> GraphNode:
    return GraphNode(id=nid, tag=tag, type=ntype, state=state)


def _edge(eid: str, src: str, dst: str, etype: EdgeType = EdgeType.PROCESS_PIPE) -> GraphEdge:
    return GraphEdge(id=eid, type=etype, source=src, target=dst)


def test_solver_engines_instantiate() -> None:
    assert FlowEngine() is not None
    assert FaultEngine() is not None
    assert SignalEngine() is not None


def test_flow_open_and_closed_valves_and_directionality() -> None:
    graph = CanonicalGraph(
        nodes=[
            _node("TK-101", "TK-101", "tank"),
            _node("V-101", "V-101", "gate", state="open"),
            _node("P-101", "P-101", "pump"),
            _node("V-102", "V-102", "ball", state="closed"),
            _node("VES-101", "VES-101", "vessel"),
        ],
        edges=[
            _edge("L001", "TK-101", "V-101"),
            _edge("L002", "V-101", "P-101"),
            _edge("L003", "P-101", "V-102"),
            _edge("L004", "V-102", "VES-101"),
        ],
        sources=["TK-101"],
        sinks=["VES-101"],
    )
    fe = FlowEngine()
    assert fe.is_reachable(graph, "TK-101", "P-101") is True
    assert fe.is_reachable(graph, "P-101", "TK-101") is False  # Directed edges only
    assert fe.is_reachable(graph, "TK-101", "VES-101") is False
    assert fe.audit_directed_path(graph, ["TK-101", "V-101", "P-101"]) is True
    assert fe.audit_directed_path(graph, ["P-101", "V-101", "TK-101"]) is False


def test_parallel_bypass_isolation_fault_and_signal_exclusion() -> None:
    graph = CanonicalGraph(
        nodes=[
            _node("TK-101", "TK-101", "tank"),
            _node("V-100", "V-100", "gate", state="open"),
            _node("J-101", "J-101", "junction"),
            _node("V-101", "V-101", "gate", state="closed"),
            _node("HX-101", "HX-101", "exchanger"),
            _node("V-102", "V-102", "ball", state="open"),
            _node("J-102", "J-102", "junction"),
            _node("VES-101", "VES-101", "vessel"),
            _node("TT-101", "TT-101", "temperature"),
        ],
        edges=[
            _edge("L001", "TK-101", "V-100"),
            _edge("L002", "V-100", "J-101"),
            _edge("L003", "J-101", "V-101"),
            _edge("L004", "V-101", "HX-101"),
            _edge("L005", "HX-101", "J-102"),
            _edge("L006", "J-101", "V-102"),
            _edge("L007", "V-102", "J-102"),
            _edge("L008", "J-102", "VES-101"),
            _edge("L009", "HX-101", "TT-101", etype=EdgeType.SIGNAL_LINE),
        ],
        sources=["TK-101"],
        sinks=["VES-101"],
    )
    fe = FlowEngine()
    fault = FaultEngine(fe)
    sig = SignalEngine()

    assert fe.is_reachable(graph, "TK-101", "VES-101") is True
    assert fe.is_reachable(graph, "TK-101", "HX-101") is False
    assert fe.is_reachable(graph, "TK-101", "TT-101") is False

    # Both V-100 and V-102 individually disconnect TK-101 -> VES-101 because V-101 is already closed
    assert fault.find_isolation_valves(graph, "TK-101", "VES-101") == ["V-100", "V-102"]
    assert fault.simulate_valve_stuck_closed(graph, "TK-101", "V-102") == []

    # Signal vs fluid discrimination: HX-101 has process neighbors V-101, J-102 and signal neighbor TT-101
    assert sig.direct_process_neighbors(graph, "HX-101") == ["J-102", "V-101"]
    assert sig.direct_signal_neighbors(graph, "HX-101") == ["TT-101"]
