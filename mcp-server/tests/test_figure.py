"""Tests for composing a map and its legend into one figure."""

from __future__ import annotations

import math
import sys
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import figure  # noqa: E402


def _map_image(nodes, size=(800, 800), margin=40, background=(255, 255, 255)):
    """Render a stand-in export the way Gephi does it.

    Node centres are fitted inside the margin and each node is drawn with a
    radius derived from its own size, so the non-background area runs half a
    node past the outermost centre exactly as a real export does.
    """
    img = Image.new("RGB", size, background)
    draw = ImageDraw.Draw(img)
    xs = [n["x"] for n in nodes]
    ys = [n["y"] for n in nodes]
    min_x, max_x, min_y, max_y = min(xs), max(xs), min(ys), max(ys)
    w = size[0] - 2 * margin
    h = size[1] - 2 * margin
    scale = (w / (max_x - min_x) + h / (max_y - min_y)) / 2
    for n in nodes:
        px = margin + (n["x"] - min_x) / (max_x - min_x) * w
        py = margin + (max_y - n["y"]) / (max_y - min_y) * h
        r = float(n.get("size", 0.0)) / 2 * scale
        draw.ellipse([px - r, py - r, px + r, py + r], fill=(40, 90, 180))
    return img


def _nodes():
    out = []
    for i in range(60):
        angle = i / 60 * 2 * math.pi
        group = "left" if i % 2 == 0 else "right"
        cx = -100 if group == "left" else 100
        out.append({"x": cx + 30 * math.cos(angle), "y": 30 * math.sin(angle),
                    "size": 4.0, "attributes": {"side": group}})
    return out


# ── glyphs ────────────────────────────────────────────────────────────────

def test_every_named_glyph_can_be_drawn():
    for name in figure.GLYPHS:
        points = figure.glyph_outline(name, 50, 50, 40)
        if name == "circle":
            assert points is None
        else:
            assert points and len(points) >= 3


def test_no_glyph_escapes_the_circle_it_stands_for():
    # A swatch wider than the node it represents misreports the encoding.
    for name in figure.GLYPHS:
        points = figure.glyph_outline(name, 0, 0, 40) or []
        for x, y in points:
            assert math.hypot(x, y) <= 20 + 1e-6, f"{name} vertex outside the circle"


def test_an_unknown_glyph_is_rejected_rather_than_silently_drawn_as_a_circle():
    with pytest.raises(ValueError) as exc:
        figure.glyph_outline("hexagram", 0, 0, 10)
    assert "hexagram" in str(exc.value)


# ── the coordinate transform, which is the risky part ─────────────────────

def test_the_transform_recovers_pixel_positions_from_graph_coordinates():
    nodes = _nodes()
    img = _map_image(nodes)
    to_pixel = figure.position_transform(nodes, figure.content_box(img))

    assert to_pixel is not None
    assert figure.transform_hit_rate(img, nodes, to_pixel) > 0.9


def test_the_transform_flips_y_because_gexf_counts_upwards_and_images_downwards():
    nodes = _nodes()
    img = _map_image(nodes)
    to_pixel = figure.position_transform(nodes, figure.content_box(img))

    top = max(nodes, key=lambda n: n["y"])
    bottom = min(nodes, key=lambda n: n["y"])
    assert to_pixel(top["x"], top["y"])[1] < to_pixel(bottom["x"], bottom["y"])[1]


def test_a_wrong_transform_is_caught_instead_of_producing_plausible_crops():
    # The guard exists because a misaligned crop still looks like a real one.
    nodes = _nodes()
    img = _map_image(nodes)
    shifted = lambda x, y: (10.0, 10.0)  # noqa: E731 — always the blank corner

    assert figure.transform_hit_rate(img, nodes, shifted) < 0.5


def test_a_degenerate_layout_yields_no_transform():
    flat = [{"x": 5.0, "y": 5.0, "size": 4.0, "attributes": {}} for _ in range(10)]
    assert figure.position_transform(flat, (0, 0, 100, 100)) is None
    assert figure.position_transform([], (0, 0, 100, 100)) is None


def test_group_boxes_separate_the_two_sides():
    nodes = _nodes()
    img = _map_image(nodes)
    to_pixel = figure.position_transform(nodes, figure.content_box(img))
    boxes = figure.group_boxes(nodes, "side", to_pixel, pad=0)

    assert set(boxes) == {"left", "right"}
    assert boxes["left"][2] < boxes["right"][0], "the two groups must not overlap"


def test_nodes_with_no_value_are_left_out_of_every_box():
    nodes = _nodes() + [{"x": 0.0, "y": 0.0, "size": 4.0, "attributes": {}}]
    img = _map_image(nodes)
    to_pixel = figure.position_transform(nodes, figure.content_box(img))
    boxes = figure.group_boxes(nodes, "side", to_pixel, pad=0)

    assert set(boxes) == {"left", "right"}


# ── composition ───────────────────────────────────────────────────────────

def test_the_composed_figure_is_wider_than_the_map_because_it_carries_a_legend():
    nodes = _nodes()
    img = _map_image(nodes)
    out = figure.compose(img, "A title", "a subtitle",
                         [{"channel": "node colour", "column": "side",
                           "groups": {"left": "#2a78d6", "right": "#e34948"}}],
                         ["disc placement means nothing"])

    assert out.width > out.height * 0.9
    assert out.width > 2200


def test_an_extra_channel_is_drawn_with_its_declared_glyphs():
    nodes = _nodes()
    img = _map_image(nodes)
    plain = figure.compose(img, "T", None,
                           [{"channel": "node colour", "groups": {"a": "#000000"}}], [])
    with_shapes = figure.compose(
        img, "T", None,
        [{"channel": "node colour", "groups": {"a": "#000000"}},
         {"channel": "shape", "column": "kind",
          "items": [{"label": "Person", "glyph": "circle"},
                    {"label": "Org", "glyph": "square"}]}], [])

    from PIL import ImageChops
    assert with_shapes.size == plain.size, "the map still sets the canvas size"
    assert ImageChops.difference(with_shapes, plain).getbbox() is not None, \
        "declaring a shape channel must actually draw glyphs into the key"


def test_writing_produces_both_a_png_and_a_pdf(tmp_path):
    nodes = _nodes()
    img = _map_image(nodes)
    page = figure.compose(img, "T", None,
                          [{"channel": "node colour", "groups": {"a": "#123456"}}], [])

    written = figure.write([page], tmp_path / "fig")

    assert Path(written["png"]).exists()
    assert Path(written["pdf"]).exists()
    assert written["pages"] == 1


def test_a_detail_page_becomes_a_second_pdf_page(tmp_path):
    nodes = _nodes()
    img = _map_image(nodes)
    to_pixel = figure.position_transform(nodes, figure.content_box(img))
    boxes = figure.group_boxes(nodes, "side", to_pixel)
    page1 = figure.compose(img, "T", None,
                           [{"channel": "node colour", "groups": {"a": "#123456"}}], [])
    page2 = figure.detail_page(img, boxes, "Detail")

    written = figure.write([page1, page2], tmp_path / "fig")

    assert written["pages"] == 2
    assert Path(written["pdf"]).stat().st_size > 0


def test_pdf_pages_are_us_letter_turned_to_fit_each_page(tmp_path):
    import re
    wide = Image.new("RGB", (3000, 1800), "white")
    tall = Image.new("RGB", (1800, 3000), "white")

    written = figure.write([wide, tall], tmp_path / "fig")

    boxes = re.findall(rb"/MediaBox \[\s*0 0 ([\d.]+) ([\d.]+)\s*\]", Path(written["pdf"]).read_bytes())
    sizes = [(round(float(w)), round(float(h))) for w, h in boxes]
    assert sizes == [(792, 612), (612, 792)]
    assert Image.open(written["png"]).size == (3000, 1800)


def test_a_ranking_colour_is_drawn_as_a_gradient_from_low_to_high():
    """A ranking's key is a bar from the low colour to the high one, with no swatch per value."""
    from PIL import Image

    import figure

    canvas = Image.new("RGB", (700, 400), (255, 255, 255))
    figure._draw_legend(canvas, 20, 20, 600,
                        [{"channel": "node colour", "column": "Degree",
                          "palette": ["#0000ff", "#ff0000"]}], [])
    colours = {canvas.getpixel((x, y)) for x in range(700) for y in range(400)}
    assert (0, 0, 255) in colours and (255, 0, 0) in colours
    assert figure._legend_height([{"channel": "c", "palette": ["#000000", "#ffffff"]}], []) > \
        figure._legend_height([{"channel": "c"}], [])


def test_a_colour_that_is_not_hex_draws_grey():
    import figure

    assert figure._rgb("red") == (153, 153, 153) and figure._rgb("#zz0000") == (153, 153, 153)
    assert figure._rgb("#0a0b0c") == (10, 11, 12)


# ── large nodes on a small layout: the inset has to be solved, not approached ──

def _square(span, size):
    return [{"x": x, "y": y, "size": size, "attributes": {}}
            for x in (0.0, span) for y in (0.0, span)]


def _true_centres(nodes, size=(800, 800), margin=40):
    """Where _map_image drew each node's centre."""
    xs, ys = [n["x"] for n in nodes], [n["y"] for n in nodes]
    w, h = size[0] - 2 * margin, size[1] - 2 * margin
    return [(margin + (n["x"] - min(xs)) / (max(xs) - min(xs)) * w,
             margin + (max(ys) - n["y"]) / (max(ys) - min(ys)) * h) for n in nodes]


@pytest.mark.parametrize("node_size_over_span", [0.01, 0.1, 0.4, 0.7, 0.95, 1.0, 1.2, 2.0, 5.0])
def test_node_centres_are_recovered_however_large_the_nodes_are_drawn(node_size_over_span):
    # Nodes as wide as the layout itself happen on small graphs (a handful of nodes sized by a
    # ranking). The transform used to step towards the inset four times and stop wherever it
    # was; from a ratio near 1 the steps overshoot further each time, and centres were mapped
    # outside the image.
    span = 10.0
    nodes = _square(span, span * node_size_over_span)
    # Leave room for the discs: radius in pixels is size / 2 * scale.
    margin = int(400 * node_size_over_span / (1 + node_size_over_span)) + 20
    img = _map_image(nodes, margin=margin)
    box = figure.content_box(img)

    to_pixel = figure.position_transform(nodes, box)

    assert to_pixel is not None
    for node, (cx, cy) in zip(nodes, _true_centres(nodes, margin=margin), strict=True):
        px, py = to_pixel(node["x"], node["y"])
        assert abs(px - cx) <= 2 and abs(py - cy) <= 2, (
            f"centre drawn at ({cx:.0f}, {cy:.0f}) mapped to ({px:.0f}, {py:.0f})")
        assert box[0] <= px <= box[2] and box[1] <= py <= box[3], "a centre left the drawn area"
    assert figure.transform_hit_rate(img, nodes, to_pixel) == 1.0


def test_the_drawn_area_runs_exactly_half_the_widest_node_past_the_outer_centres():
    # The stated model, checked directly: outermost centre minus the widest node's radius in
    # pixels is the edge of the content box, on every side.
    nodes = [{"x": 0.0, "y": 0.0, "size": 30.0}, {"x": 40.0, "y": 25.0, "size": 8.0}]
    left, top, right, bottom = box = (100, 50, 700, 450)

    to_pixel = figure.position_transform(nodes, box)

    x0, y0 = to_pixel(0.0, 0.0)      # left, bottom
    x1, y1 = to_pixel(40.0, 25.0)    # right, top
    scale_x, scale_y = (x1 - x0) / 40.0, (y0 - y1) / 25.0
    radius = 30.0 / 2 * (scale_x + scale_y) / 2
    assert x0 - radius == pytest.approx(left, abs=0.5)
    assert x1 + radius == pytest.approx(right, abs=0.5)
    assert y1 - radius == pytest.approx(top, abs=0.5)
    assert y0 + radius == pytest.approx(bottom, abs=0.5)


def test_a_box_too_narrow_to_hold_the_widest_node_yields_no_transform():
    # A tall thin box cannot hold a disc whose radius the tall side sets; saying so beats
    # returning a transform that maps centres outside the box.
    nodes = [{"x": 0.0, "y": 0.0, "size": 50.0}, {"x": 1000.0, "y": 1.0, "size": 50.0}]
    assert figure.position_transform(nodes, (0, 0, 20, 4000)) is None
