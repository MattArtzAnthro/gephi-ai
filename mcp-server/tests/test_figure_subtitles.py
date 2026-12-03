"""Figure subtitles longer than the room set aside for them."""

from __future__ import annotations

import pytest
from PIL import Image, ImageChops

import figure

RED = (255, 0, 0)
LONG = " ".join(["The ties are co-authorships between 2010 and 2020, weighted by joint papers."] * 6)


def _red_box(image: Image.Image) -> tuple[int, int, int, int]:
    """The bounding box of the pure-red map pixels."""
    r, g, b = image.convert("RGB").split()
    red = ImageChops.multiply(Image.eval(r, lambda v: 255 if v == 255 else 0),
                              Image.eval(g, lambda v: 255 if v == 0 else 0))
    red = ImageChops.multiply(red, Image.eval(b, lambda v: 255 if v == 0 else 0))
    box = red.getbbox()
    assert box is not None
    return box


def _all_red(image: Image.Image, box: tuple[int, int, int, int]) -> bool:
    region = image.convert("RGB").crop(box)
    return region.getextrema() == ((255, 255), (0, 0), (0, 0))


@pytest.mark.parametrize("subtitle", [None, "One short line.", LONG], ids=["none", "short", "long"])
def test_the_subtitle_is_never_drawn_over_the_map(subtitle):
    page = figure.compose(Image.new("RGB", (800, 500), RED), "Title", subtitle, [], [])

    box = _red_box(page)

    assert _all_red(page, box), "text was drawn inside the map"


def test_a_long_subtitle_pushes_the_map_down_by_its_extra_lines():
    two = "word " * 55   # two lines at 150 characters
    lines = len(figure._wrap(LONG, 150))
    assert len(figure._wrap(two, 150)) == 2 and lines > 2
    short_page = figure.compose(Image.new("RGB", (800, 500), RED), "Title", two, [], [])
    long_page = figure.compose(Image.new("RGB", (800, 500), RED), "Title", LONG, [], [])

    assert _red_box(long_page)[1] - _red_box(short_page)[1] == 34 * (lines - 2)


def test_the_detail_page_keeps_every_subtitle_line_above_the_tiles():
    source = Image.new("RGB", (400, 400), RED)
    page = figure.detail_page(source, {"A": (0, 0, 200, 200), "B": (200, 200, 400, 400)},
                              "Title", LONG)
    lines = len(figure._wrap(LONG, 150))
    last_line_bottom = 124 + (lines - 1) * 34 + 30

    tiles_top = _red_box(page)[1]

    assert tiles_top > last_line_bottom
