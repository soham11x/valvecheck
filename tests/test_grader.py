from valvecheck.eval import DeterministicGrader


def test_grader_instantiates() -> None:
    assert DeterministicGrader() is not None
