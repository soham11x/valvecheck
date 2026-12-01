from valvecheck.renderer import OrthogonalRouter, Rasterizer, SVGCanvasBuilder


def test_renderer_components_instantiate() -> None:
    assert OrthogonalRouter() is not None
    assert SVGCanvasBuilder() is not None
    assert Rasterizer() is not None
