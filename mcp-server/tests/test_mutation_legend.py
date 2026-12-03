"""What a drawn legend has to get right, checked on the parsed SVG.

Mutation testing changed legend.py in 91 ways no test noticed: a label moved above its swatch,
a block drawn over the one before it, the high end of a colour bar taken from the second colour,
an invalid colour let through. These tests read the legend the way a renderer does and check
what a reader relies on: every mark is inside the box, each label sits beside its own swatch,
blocks do not overlap, titles name the column and the channel, and nothing but drawing elements
is in the file.

Shifts of one pixel, and a title one point larger, are not pinned: no reader could tell.
"""

from __future__ import annotations

import pytest
from defusedxml import ElementTree

import legend

SVG = "{http://www.w3.org/2000/svg}"

GROUPS = {"channel": "node colour", "column": "team", "groups": {"red": "#ff0000", "blue": "#0000ff",
                                                                "green": "#00ff00"}}
BAR = {"channel": "node colour", "column": "score", "palette": ["#111111", "#222222", "#333333"]}
SIZES = {"channel": "node size", "column": "degree", "range": [4, 40], "values": [1.0, 34.0]}
CAPPED = {"channel": "node size", "column": "degree", "range": [4, 40], "values": [1.0, 34.0],
          "cap": 25.0}
WIDTHS = {"channel": "edge width", "column": "weight", "range": [1, 6]}
EVERY = [GROUPS, BAR, SIZES, CAPPED, WIDTHS]


def parsed(items):
    return ElementTree.fromstring(legend.legend_document(items))


def tag(el):
    return el.tag.replace(SVG, "")


def box(root):
    return float(root.get("width")), float(root.get("height"))


def marks(root):
    """Every drawn element except the background, as (tag, element)."""
    out = [(tag(el), el) for el in root.iter() if tag(el) in ("rect", "text", "circle", "line")]
    return out[1:]  # the first rect is the white background


def extent(kind, el):
    """(left, top, right, bottom) of a mark; a text's box is taken from its baseline and size."""
    f = lambda name: float(el.get(name))  # noqa: E731
    if kind == "rect":
        return f("x"), f("y"), f("x") + f("width"), f("y") + f("height")
    if kind == "circle":
        return f("cx") - f("r"), f("cy") - f("r"), f("cx") + f("r"), f("cy") + f("r")
    if kind == "line":
        return min(f("x1"), f("x2")), min(f("y1"), f("y2")), max(f("x1"), f("x2")), max(f("y1"), f("y2"))
    size = f("font-size")
    if el.get("text-anchor") == "end":
        return f("x") - 1, f("y") - size, f("x"), f("y")
    return f("x"), f("y") - size, f("x") + 1, f("y")


def titles(root):
    return [el for kind, el in marks(root) if kind == "text" and el.get("font-weight") == "bold"]


# ── the file holds drawing elements and nothing else ──────────────────────

@pytest.mark.parametrize("items", [[GROUPS], [BAR], [SIZES], [CAPPED], [WIDTHS], EVERY, [BAR, BAR]])
def test_nothing_but_elements_is_written(items):
    root = parsed(items)
    allowed = {"svg", "rect", "text", "circle", "line", "defs", "linearGradient", "stop"}
    for el in root.iter():
        assert tag(el) in allowed
        if tag(el) != "text":
            assert not (el.text or "").strip(), f"stray text inside <{tag(el)}>: {el.text!r}"
        assert not (el.tail or "").strip(), f"stray text after <{tag(el)}>: {el.tail!r}"


def test_the_fragment_holds_the_same_drawing_as_the_document():
    fragment = ElementTree.fromstring(legend.legend_fragment(EVERY))
    document = parsed(EVERY)
    assert fragment.tag == "g"
    assert len(list(fragment.iter())) == len(list(document.iter()))
    for el in fragment.iter():
        assert not (el.tail or "").strip()


def test_a_legend_without_a_colour_bar_has_no_defs():
    assert "<defs" not in legend.legend_document([GROUPS, SIZES, WIDTHS])


def test_each_colour_bar_is_filled_from_its_own_gradient():
    root = parsed([BAR, {**BAR, "palette": ["#aaaaaa", "#bbbbbb"]}])
    gradients = {g.get("id"): [s.get("stop-color") for s in g] for g in root.iter(SVG + "linearGradient")}
    bars = [el.get("fill") for el in root.iter(SVG + "rect") if (el.get("fill") or "").startswith("url(")]
    assert len(gradients) == 2 and "None" not in gradients
    assert bars == [f"url(#{name})" for name in gradients]
    assert list(gradients.values()) == [["#111111", "#333333"], ["#aaaaaa", "#bbbbbb"]], (
        "a bar runs from the first colour of its palette to the last")
    assert [d for d in root if tag(d) == "defs"] == [root[1]], "one defs block, before the drawing"


# ── everything is inside the box, and the box is no bigger than its content ──

@pytest.mark.parametrize("items", [[GROUPS], [BAR], [SIZES], [CAPPED], [WIDTHS], EVERY])
def test_every_mark_is_inside_the_box_with_a_margin(items):
    root = parsed(items)
    width, height = box(root)
    for kind, el in marks(root):
        left, top, right, bottom = extent(kind, el)
        assert left >= 2 and top >= 2, f"{kind} starts outside the box"
        assert right <= width - 2 and bottom <= height - 2, f"{kind} runs past the box"


@pytest.mark.parametrize("items", [[GROUPS], [BAR], [SIZES], [CAPPED], [WIDTHS], EVERY])
def test_the_box_ends_just_below_the_last_mark(items):
    root = parsed(items)
    lowest = max(extent(kind, el)[3] for kind, el in marks(root))
    assert 2 <= box(root)[1] - lowest <= 24, "dead space under the legend"


def test_the_background_and_the_viewbox_are_the_size_of_the_document():
    root = parsed(EVERY)
    width, height = root.get("width"), root.get("height")
    background = root[0]
    assert (background.get("width"), background.get("height")) == (width, height)
    assert root.get("viewBox") == f"0 0 {width} {height}"


# ── blocks ────────────────────────────────────────────────────────────────

def test_each_block_is_headed_by_its_column_and_channel_in_bold():
    heads = titles(parsed(EVERY))
    assert [h.text for h in heads] == ["team  (node colour)", "score  (node colour)",
                                       "degree  (node size)", "degree  (node size)",
                                       "weight  (edge width)"]
    for head in heads:
        assert head.get("font-weight") == "bold" and float(head.get("font-size")) >= 12


def test_a_mapping_with_no_column_or_channel_recorded_is_headed_by_what_is_known():
    assert titles(parsed([{"groups": {"a": "red"}}]))[0].text == "  ()"
    assert titles(parsed([{"groups": {"a": "red"}, "channel": "node colour"}]))[0].text == "  (node colour)"
    assert titles(parsed([{"groups": {"a": "red"}, "column": "team"}]))[0].text == "team  ()"


def test_row_labels_are_plain_and_smaller_than_the_title():
    root = parsed(EVERY)
    title_size = min(float(t.get("font-size")) for t in titles(root))
    rows = [el for kind, el in marks(root) if kind == "text" and el.get("font-weight") != "bold"]
    assert rows
    for row in rows:
        assert row.get("font-weight") in (None, "normal")
        assert float(row.get("font-size")) < title_size


def test_blocks_follow_one_another_down_the_page_without_overlapping():
    root = parsed(EVERY)
    heads = titles(root)
    tops = [extent("text", h)[1] for h in heads]
    assert tops == sorted(tops) and len(set(tops)) == len(tops)
    # Every mark between one title and the next (in document order) lies between them on the page.
    block, spans = -1, {}
    for kind, el in marks(root):
        if el in heads:
            block += 1
            continue
        left, top, right, bottom = extent(kind, el)
        lo, hi = spans.get(block, (top, bottom))
        spans[block] = (min(lo, top), max(hi, bottom))
    for index, (lo, hi) in spans.items():
        assert lo >= float(heads[index].get("y")), f"block {index} is drawn over its own title"
        if index + 1 < len(heads):
            assert hi <= tops[index + 1], f"block {index} runs into the next title"


# ── a categorical key ─────────────────────────────────────────────────────

def test_each_group_label_sits_beside_its_own_swatch():
    root = parsed([GROUPS])
    swatches = [el for kind, el in marks(root) if kind == "rect"]
    labels = [el for kind, el in marks(root) if kind == "text" and el.get("font-weight") != "bold"]
    assert [s.get("fill") for s in swatches] == ["#ff0000", "#0000ff", "#00ff00"]
    assert [lab.text for lab in labels] == ["red", "blue", "green"]
    previous_bottom = float(titles(root)[0].get("y"))
    for swatch, label in zip(swatches, labels, strict=True):
        left, top, right, bottom = extent("rect", swatch)
        assert right - left == bottom - top > 0, "a swatch is a square"
        assert top >= previous_bottom, "rows overlap"
        assert right < float(label.get("x")) <= right + 12, "the label starts just right of the swatch"
        baseline = float(label.get("y"))
        assert top + (bottom - top) / 2 < baseline <= bottom, "the label is on its swatch's row"
        previous_bottom = bottom


# ── colours and widths written into attributes ────────────────────────────

@pytest.mark.parametrize("bad", [None, "", 0, 'red" onload="alert(1)', "#12", "#1234567", "rgb(1,2,3)",
                                 "url(#x)", "a" * 21, "#ff0000;"])
def test_a_value_that_is_not_a_colour_becomes_grey(bad):
    root = parsed([{"channel": "node colour", "column": "c", "groups": {"only": bad}}])
    swatch = [el for kind, el in marks(root) if kind == "rect"][0]
    assert swatch.get("fill") == "#999999"


@pytest.mark.parametrize("good", ["#abc", "#A1b2C3", "red", "a" * 20])
def test_a_colour_is_written_as_given(good):
    root = parsed([{"channel": "node colour", "column": "c", "groups": {"only": good}}])
    assert [el for kind, el in marks(root) if kind == "rect"][0].get("fill") == good


@pytest.mark.parametrize("given, drawn", [(0.5, "0.5"), (0, "0"), (-3, "0"), (40, "40"), (41, "40"),
                                         ("2.5", "2.5"), ("wide", "1"), (None, "1")])
def test_a_line_is_drawn_as_wide_as_stated_within_limits(given, drawn):
    root = parsed([{"channel": "edge width", "column": "w", "range": [given, 3]}])
    lines = [el for kind, el in marks(root) if kind == "line"]
    assert [line.get("stroke-width") for line in lines] == [drawn, "3"]


# ── the three keys for a number ───────────────────────────────────────────

def test_a_colour_bar_is_marked_low_on_the_left_and_high_on_the_right_beneath_it():
    root = parsed([BAR])
    bar = [el for kind, el in marks(root) if kind == "rect"][0]
    left, top, right, bottom = extent("rect", bar)
    width, _ = box(root)
    assert left == width - right > 0, "the bar is centred in the box"
    ends = {el.text: el for kind, el in marks(root) if kind == "text" and el.get("font-weight") != "bold"}
    assert set(ends) == {"low", "high"}
    assert float(ends["low"].get("x")) == left
    assert float(ends["high"].get("x")) == right and ends["high"].get("text-anchor") == "end"
    for end in ends.values():
        assert bottom < float(end.get("y")) - float(end.get("font-size")) + 4, "the word is on the bar"
        assert float(end.get("y")) == float(ends["low"].get("y"))


def test_node_size_is_keyed_by_a_small_and_a_large_circle_then_the_range():
    root = parsed([SIZES])
    small, large = [el for kind, el in marks(root) if kind == "circle"]
    label = [el for kind, el in marks(root) if kind == "text" and el.get("font-weight") != "bold"][0]
    assert float(small.get("r")) < float(large.get("r"))
    assert small.get("cy") == large.get("cy"), "the circles share a row"
    assert extent("circle", small)[2] < extent("circle", large)[0], "the circles do not touch"
    assert label.text == "1 to 34"
    assert extent("circle", large)[2] < float(label.get("x")) <= extent("circle", large)[2] + 12
    assert abs(float(label.get("y")) - 4 - float(large.get("cy"))) <= 2, "the range is on the circles' row"
    assert extent("circle", small)[1] >= float(titles(root)[0].get("y")), "a circle covers the title"


def test_a_size_key_never_shows_the_sizes_in_place_of_the_column_values():
    """The drawn sizes, 4 to 40, sat under the column's name, where they read as its values.
    Without the values the key says only which way the sizes run."""
    root = parsed([{"channel": "node size", "column": "degree", "range": [4, 40]}])
    texts = [el.text for kind, el in marks(root) if kind == "text" and el.get("font-weight") != "bold"]
    assert texts == ["low to high"]


@pytest.mark.parametrize("values, shown", [
    ([0.000123456, 0.0456789], "0.000123 to 0.0457"),
    ([2.0, 1234567.0], "2 to 1,234,567"),
    ([-3.5, 12.25], "-3.5 to 12.2"),
])
def test_the_size_key_writes_the_column_values_readably(values, shown):
    root = parsed([{**SIZES, "values": values}])
    texts = [el.text for kind, el in marks(root) if kind == "text" and el.get("font-weight") != "bold"]
    assert texts == [shown]


def test_a_capped_size_key_says_so_on_a_row_of_its_own():
    root = parsed([CAPPED])
    texts = [el for kind, el in marks(root) if kind == "text" and el.get("font-weight") != "bold"]
    assert [t.text for t in texts] == ["1 to 25", "25 and above: largest size"]
    lowest_circle = max(extent(kind, el)[3] for kind, el in marks(root) if kind == "circle")
    cap = texts[1]
    assert float(cap.get("y")) - float(cap.get("font-size")) >= lowest_circle - 2, "the note is on the circles"
    assert float(cap.get("y")) > float(texts[0].get("y")) + float(cap.get("font-size"))


def test_edge_width_is_keyed_by_a_thin_and_a_thick_line_then_the_range():
    root = parsed([WIDTHS])
    thin, thick = [el for kind, el in marks(root) if kind == "line"]
    label = [el for kind, el in marks(root) if kind == "text" and el.get("font-weight") != "bold"][0]
    for line in (thin, thick):
        assert line.get("y1") == line.get("y2"), "a key line is level"
        assert float(line.get("x2")) - float(line.get("x1")) >= 20, "a key line is long enough to judge"
    assert thin.get("y1") == thick.get("y1")
    assert float(thin.get("x2")) < float(thick.get("x1")), "the two lines do not touch"
    assert (thin.get("stroke-width"), thick.get("stroke-width")) == ("1", "6")
    assert label.text == "low to high"
    assert float(thick.get("x2")) < float(label.get("x")) <= float(thick.get("x2")) + 12
    assert abs(float(label.get("y")) - 4 - float(thin.get("y1"))) <= 2, "the range is on the lines' row"
    assert float(thin.get("y1")) - 3 >= float(titles(root)[0].get("y")), "a line crosses the title"


def test_a_size_key_with_values_that_are_not_numbers_still_draws():
    root = parsed([{**SIZES, "values": ["few", "many"], "cap": 25.0}])
    texts = [el.text for kind, el in marks(root) if kind == "text" and el.get("font-weight") != "bold"]
    assert texts[0] == "few to many"
