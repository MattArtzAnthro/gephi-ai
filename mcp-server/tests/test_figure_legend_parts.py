"""The parts of a figure that only some figures have, and what the composer does without a font.

A legend row may carry a value range, a statistic beside a group, or a note and a statistic beside
a glyph. Each is drawn when given and takes its room in the legend's height. The composer also has
to work on a machine with none of the fonts it prefers, and must not count a node that falls
outside the image as found.
"""

from __future__ import annotations

import math

from PIL import Image, ImageChops, ImageDraw
from test_figure import _map_image, _nodes

import figure

WHITE = (255, 255, 255)


def _legend(channels, notes=()):
    canvas = Image.new("RGB", (700, 500), WHITE)
    figure._draw_legend(canvas, 20, 20, 600, channels, list(notes))
    return canvas


def _differs(a, b, box=None):
    diff = ImageChops.difference(a, b)
    return (diff.crop(box) if box else diff).getbbox() is not None


def test_the_composer_still_writes_text_when_none_of_its_fonts_is_installed(monkeypatch):
    monkeypatch.setattr(figure, "_FONT_CANDIDATES",
                        {False: ("/nowhere/regular.ttf",), True: ("/nowhere/bold.ttf",)})
    canvas = Image.new("RGB", (300, 80), WHITE)

    ImageDraw.Draw(canvas).text((10, 10), "Map title", font=figure.font(30, True), fill=figure.INK)

    assert ImageChops.difference(canvas, Image.new("RGB", (300, 80), WHITE)).getbbox() is not None


def test_a_graph_with_no_placed_node_matches_no_image():
    image = _map_image(_nodes())
    lost = [{"x": math.nan, "y": math.nan, "size": 4.0}]

    assert figure.transform_hit_rate(image, lost, lambda x, y: (400.0, 400.0)) == 0.0


def test_a_node_projected_outside_the_image_counts_as_a_miss():
    image = Image.new("RGB", (100, 100), (40, 90, 180))
    nodes = [{"x": 0.0, "y": 0.0}, {"x": 1.0, "y": 0.0}]

    inside = figure.transform_hit_rate(image, nodes, lambda x, y: (50.0, 50.0))
    half_out = figure.transform_hit_rate(image, nodes, lambda x, y: (50.0, 50.0) if x == 0 else (500.0, -3.0))

    assert inside == 1.0
    assert half_out == 0.5


def test_long_text_is_broken_between_words_into_lines_no_wider_than_asked():
    text = "Placement within a side means nothing and neither does the distance between sides"

    lines = figure._wrap(text, 30)

    assert " ".join(lines) == text
    assert len(lines) > 1 and all(len(line) <= 30 for line in lines)
    assert figure._wrap("", 30) == []


def test_a_word_longer_than_the_line_gets_a_line_to_itself():
    assert figure._wrap("see https://example.org/a/very/long/path now", 12) == \
        ["see", "https://example.org/a/very/long/path", "now"]
    assert figure._wrap("https://example.org/a/very/long/path now", 12) == \
        ["https://example.org/a/very/long/path", "now"], "and no empty line before it"


def test_a_long_note_takes_a_line_of_legend_height_for_each_wrapped_line():
    note = "word " * 40

    assert len(figure._wrap(note, 58)) == 4
    assert figure._legend_height([], [note]) == 60 + 30 * 4


def test_a_value_range_is_written_under_the_channel_and_given_its_room():
    plain = {"channel": "node size", "column": "Degree"}
    ranged = {**plain, "range": [10, 100], "values": [1, 250]}

    assert figure._legend_height([ranged], []) == figure._legend_height([plain], []) + 50
    assert _differs(_legend([plain]), _legend([ranged]))
    assert _differs(_legend([ranged]), _legend([{**ranged, "values": [1, 999]}])), (
        "the numbers written are the column values given")


def test_the_drawn_sizes_are_never_written_as_if_they_were_the_column_values():
    """A size range of 10 to 100 under "encodes Degree" reads as degrees of 10 to 100."""
    plain = {"channel": "node size", "column": "Degree"}
    assert not _differs(_legend([{**plain, "range": [10, 100]}]),
                        _legend([{**plain, "range": [1, 999]}]))
    assert not _differs(_legend([{**plain, "range": [10, 100], "values": [1, 250]}]),
                        _legend([{**plain, "range": [5, 40], "values": [1, 250]}]))


def test_a_statistic_given_for_a_group_is_written_beside_that_group_only():
    groups = {"north": "#0072b2", "south": "#e69f00"}
    plain = _legend([{"channel": "node colour", "groups": groups}])

    with_stat = _legend([{"channel": "node colour", "groups": groups, "stats": {"south": "41 nodes"}}])

    # rows start at y=66 and are 50 tall; the statistic sits at the right of its row
    north_row, south_row = (300, 66, 700, 116), (300, 116, 700, 166)
    assert _differs(plain, with_stat, south_row)
    assert not _differs(plain, with_stat, north_row)


def test_a_glyph_item_carries_its_note_and_its_statistic_when_given():
    def item(**extra):
        return _legend([{"channel": "shape", "items": [{"glyph": "square", "label": "Venue", **extra}]}])

    bare = item()

    assert _differs(bare, item(note="where people met"), (90, 66, 380, 144))
    assert _differs(bare, item(stat="12"), (380, 66, 700, 144))
    assert not _differs(bare, item(stat="12"), (0, 66, 380, 144)), "a statistic moves nothing else"


def test_a_group_whose_crop_falls_off_the_map_gets_no_cell_on_the_detail_page():
    """A box that leaves under two pixels of the map has nothing to magnify. Its cell stays empty
    and unnamed; the other groups keep their place."""
    source = Image.new("RGB", (300, 300), (40, 90, 180))

    page = figure.detail_page(source, {"offmap": (299, 0, 360, 60), "onmap": (0, 0, 60, 60)},
                              "Detail", columns=2, cell=200, pad=20)

    first = page.crop((20, 190, 20 + 201, 190 + 200 + 60))
    second = page.crop((20 + 250, 190, 20 + 250 + 201, 190 + 200 + 60))
    assert first.getcolors() == [(first.width * first.height, WHITE)]
    assert (40, 90, 180) in {colour for _count, colour in second.getcolors(maxcolors=100000)}
