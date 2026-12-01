from valvecheck.solver import FaultEngine, FlowEngine, SignalEngine


def test_solver_engines_instantiate() -> None:
    assert FlowEngine() is not None
    assert FaultEngine() is not None
    assert SignalEngine() is not None
