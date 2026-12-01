from valvecheck.generator import CounterfactualMutator


def test_mutator_instantiates() -> None:
    assert CounterfactualMutator() is not None
