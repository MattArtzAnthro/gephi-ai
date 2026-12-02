"""The figure composer's geometry, checked on the points and pixels it produces.

Mutation testing changed figure.py in several hundred ways no test noticed, because the tests
asked whether a figure came out, not whether its parts were where they belong. These check what
a reader of the figure depends on: each glyph is the shape its name says, centred where asked
and pointing up; a group's crop box is its nodes' extent plus the padding; the hit rate counts
what it says; a page is US Letter with the image centred inside half-inch margins; the detail
page shows each group's own pixels in its own cell under its own name.
"""

from __future__ import annotations

import math
import re

import pytest
from PIL import Image, ImageDraw

import figure

WHITE = (255, 255, 255)
CX, CY, D = 130.0, 70.0, 80.0
R = D / 2


# ── glyph outlines ────────────────────────────────────────────────────────

def radii(points):
    return [math.hypot(x - CX, y - CY) for x, y in points]


@pytest.mark.parametrize("name, sides", [("triangle", 3), ("square", 4), ("diamond", 4),
                                         ("pentagon", 5), ("hexagon", 6)])
def test_a_regular_glyph_has_its_corners_evenly_round_the_circle_about_the_centre(name, sides):
    points = figure.glyph_outline(name, CX, CY, D)
    assert len(points) == sides
    assert radii(points) == pytest.approx([R] * sides)
    assert sum(x for x, _ in points) / sides == pytest.approx(CX)
    assert sum(y for _, y in points) / sides == pytest.approx(CY)
    edges = [math.dist(points[i], points[(i + 1) % sides]) for i in range(sides)]
    assert edges == pytest.approx([2 * R * math.sin(math.pi / sides)] * sides), "sides of one length"


@pytest.mark.parametrize("name", ["triangle", "diamond", "pentagon", "star"])
def test_a_pointed_glyph_points_up(name):
    points = figure.glyph_outline(name, CX, CY, D)
    top = min(points, key=lambda p: p[1])
    assert top == pytest.approx((CX, CY - R)), "image y grows downwards, so up is smaller y"
    assert points[0] == pytest.approx((CX, CY - R)), "the outline starts at its point"


def test_a_square_sits_flat_and_a_hexagon_has_a_corner_to_the_right():
    square = figure.glyph_outline("square", CX, CY, D)
    half = R / math.sqrt(2)
    corners = sorted([(CX - half, CY - half), (CX + half, CY - half), (CX - half, CY + half),
                      (CX + half, CY + half)])
    for got, want in zip(sorted(square), corners, strict=True):
        assert got == pytest.approx(want)
    hexagon = figure.glyph_outline("hexagon", CX, CY, D)
    assert hexagon[0] == pytest.approx((CX + R, CY))
    assert max(y for _, y in hexagon) - CY == pytest.approx(R * math.sin(math.pi / 3))


def test_a_star_has_five_points_on_the_circle_and_five_notches_between_them():
    star = figure.glyph_outline("star", CX, CY, D)
    assert len(star) == 10
    assert radii(star) == pytest.approx([R, R * 0.382] * 5)
    angles = [math.atan2(CY - y, x - CX) for x, y in star]
    turns = [(angles[i + 1] - angles[i]) % (2 * math.pi) for i in range(9)]
    assert turns == pytest.approx([math.pi / 5] * 9), "points and notches alternate evenly, one way round"


def test_a_cross_has_four_equal_arms_whose_corners_lie_on_the_circle():
    cross = figure.glyph_outline("cross", CX, CY, D)
    assert len(cross) == 12
    arm = R * 0.34
    offsets = [(x - CX, y - CY) for x, y in cross]
    tips = [o for o in offsets if math.hypot(*o) == pytest.approx(R)]
    inner = [o for o in offsets if math.hypot(*o) == pytest.approx(arm * math.sqrt(2))]
    assert len(tips) == 8 and len(inner) == 4
    assert {(round(abs(x), 6), round(abs(y), 6)) for x, y in inner} == {(round(arm, 6), round(arm, 6))}
    # A quarter turn maps the cross onto itself.
    turned = sorted((round(-y, 6), round(x, 6)) for x, y in offsets)
    assert turned == sorted((round(x, 6), round(y, 6)) for x, y in offsets)
    # The outline is walked in order: no two consecutive corners are the same or opposite.
    for i in range(12):
        (ax, ay), (bx, by) = offsets[i], offsets[(i + 1) % 12]
        assert (ax == pytest.approx(bx)) != (ay == pytest.approx(by)), "each side is level or upright"


def test_a_glyph_is_named_without_regard_to_case_or_surrounding_space():
    assert figure.glyph_outline("  Star ", CX, CY, D) == figure.glyph_outline("star", CX, CY, D)
    assert figure.glyph_outline(" CIRCLE", CX, CY, D) is None


def test_an_unknown_glyph_is_refused_with_the_names_that_exist():
    with pytest.raises(ValueError) as exc:
        figure.glyph_outline("blob", 0, 0, 10)
    assert str(exc.value) == ("Unknown glyph 'blob'; expected one of circle, square, triangle, "
                              "diamond, star, pentagon, hexagon, cross")


# ── drawn glyphs ──────────────────────────────────────────────────────────

def drawn(name, **kw):
    image = Image.new("RGB", (260, 140), WHITE)
    figure.draw_glyph(ImageDraw.Draw(image), name, CX, CY, D, **kw)
    return image


@pytest.mark.parametrize("name", figure.GLYPHS)
def test_a_drawn_glyph_is_filled_at_its_centre_and_stays_inside_its_circle(name):
    image = drawn(name)
    assert image.getpixel((int(CX), int(CY))) == figure.GLYPH_FILL
    left, top, right, bottom = figure.content_box(image)
    assert left >= CX - R - 1 and top >= CY - R - 1
    assert right <= CX + R + 2 and bottom <= CY + R + 2
    assert (right - left) >= R and (bottom - top) >= R, "drawn at the size asked for"
    assert abs((left + right) / 2 - CX) <= 2, "centred where asked"
    colours = {c for _, c in image.getcolors()}
    assert colours == {WHITE, figure.GLYPH_FILL, figure.GLYPH_EDGE}, "filled and outlined, as stated"


def test_a_circle_fills_its_circle_and_a_diamond_leaves_the_corners_of_it_empty():
    off_axis = (int(CX + R * 0.62), int(CY + R * 0.62))  # inside the circle, outside the diamond
    assert drawn("circle").getpixel(off_axis) == figure.GLYPH_FILL
    assert drawn("diamond").getpixel(off_axis) == WHITE
    top = (int(CX), int(CY - R * 0.9))
    assert drawn("diamond").getpixel(top) != WHITE and drawn("square").getpixel(top) == WHITE


def test_a_glyph_is_drawn_in_the_colours_given():
    image = drawn("circle", fill=(200, 0, 0), outline=(0, 0, 200))
    assert image.getpixel((int(CX), int(CY))) == (200, 0, 0)
    assert {c for _, c in image.getcolors()} == {WHITE, (200, 0, 0), (0, 0, 200)}
    assert image.getpixel((int(CX - R), int(CY))) == (0, 0, 200), "the outline is the edge"


# ── content box ───────────────────────────────────────────────────────────

def test_the_content_box_is_the_extent_of_what_is_not_background():
    image = Image.new("RGB", (100, 80), WHITE)
    ImageDraw.Draw(image).rectangle([10, 20, 39, 59], fill=(0, 0, 0))
    assert figure.content_box(image) == (10, 20, 40, 60)
    assert figure.content_box(Image.new("RGB", (100, 80), WHITE)) == (0, 0, 100, 80), "blank: the whole"
    dark = Image.new("RGB", (100, 80), (0, 0, 0))
    ImageDraw.Draw(dark).point((5, 6), fill=WHITE)
    assert figure.content_box(dark, background=(0, 0, 0)) == (5, 6, 6, 7)
    rgba = Image.new("RGBA", (50, 50), (255, 255, 255, 0))
    ImageDraw.Draw(rgba).point((7, 8), fill=(9, 9, 9, 255))
    assert figure.content_box(rgba) == (7, 8, 8, 9)


# ── hit rate ──────────────────────────────────────────────────────────────

def dots(points, size=(50, 50), colour=(0, 0, 0), background=WHITE):
    image = Image.new("RGB", size, background)
    for point in points:
        image.putpixel(point, colour)
    return image


def test_the_hit_rate_is_the_share_of_nodes_that_land_on_a_drawn_pixel():
    nodes = [{"x": float(i), "y": 3.0} for i in range(10)]
    image = dots([(i, 3) for i in range(0, 10, 2)])
    assert figure.transform_hit_rate(image, nodes, lambda x, y: (x, y)) == 0.5
    assert figure.transform_hit_rate(image, nodes[:1], lambda x, y: (x, y)) == 1.0
    assert figure.transform_hit_rate(image, nodes[1:2], lambda x, y: (x, y)) == 0.0


def test_a_projection_is_rounded_to_the_nearest_pixel_and_the_edges_of_the_image_count():
    image = dots([(0, 0), (49, 49), (7, 8)])
    for x, y in ((0.4, -0.4), (49.4, 48.6), (6.6, 8.4)):
        assert figure.transform_hit_rate(image, [{"x": x, "y": y}], lambda a, b: (a, b)) == 1.0
    for x, y in ((50.0, 49.0), (49.0, 50.0), (-1.0, 0.0), (0.0, -1.0)):
        assert figure.transform_hit_rate(image, [{"x": x, "y": y}], lambda a, b: (a, b)) == 0.0


def test_about_two_hundred_nodes_are_sampled_evenly_through_the_list_unless_asked():
    # 1,000 nodes, the first 500 on a drawn pixel: every fifth node is tried by default, so half
    # hit. Were only the head of the list tried, all would.
    nodes = [{"x": 1.0 if i < 500 else 2.0, "y": 1.0} for i in range(1000)]
    image = dots([(1, 1)])
    tried = []

    def to_pixel(x, y):
        tried.append(x)
        return x, y

    assert figure.transform_hit_rate(image, nodes, to_pixel) == 0.5
    assert len(tried) == 200
    tried.clear()
    assert figure.transform_hit_rate(image, nodes, to_pixel, sample=10) == 0.5
    assert len(tried) == 10
    tried.clear()
    figure.transform_hit_rate(image, nodes[:150], to_pixel)
    assert len(tried) == 150, "fewer nodes than the sample: every one is tried"


def test_unplaced_nodes_are_not_sampled_and_the_background_can_be_named():
    nan = math.nan
    nodes = [{"x": 1.0, "y": 1.0}, {"x": nan, "y": 1.0}, {"x": 1.0, "y": nan}, {"y": 1.0}, {"x": 1.0}]
    assert figure.transform_hit_rate(dots([(1, 1)]), nodes, lambda x, y: (x, y)) == 1.0
    on_black = dots([(1, 1)], colour=WHITE, background=(0, 0, 0))
    assert figure.transform_hit_rate(on_black, nodes[:1], lambda x, y: (x, y), background=(0, 0, 0)) == 1.0
    assert figure.transform_hit_rate(on_black, nodes[:1], lambda x, y: (x, y)) == 0.0


# ── group boxes ───────────────────────────────────────────────────────────

def test_a_group_box_is_the_extent_of_its_nodes_plus_thirty_pixels_unless_stated():
    nodes = [{"x": 100.0, "y": 400.0, "attributes": {"team": "red"}},
             {"x": 180.5, "y": 250.0, "attributes": {"team": "red"}},
             {"x": 120.0, "y": 300.0, "attributes": {"team": "red"}},
             {"x": 600.0, "y": 50.0, "attributes": {"team": 7}},
             {"x": 1.0, "y": 1.0, "attributes": {"team": None}},
             {"x": 1.0, "y": 1.0, "attributes": None},
             {"x": 1.0, "y": 1.0},
             {"x": math.nan, "y": 0.0, "attributes": {"team": "red"}},
             {"x": 0.0, "y": math.inf, "attributes": {"team": "red"}},
             {"y": 0.0, "attributes": {"team": "red"}},
             {"x": 0.0, "attributes": {"team": "red"}}]
    flip = lambda x, y: (x, 1000.0 - y)  # noqa: E731

    assert figure.group_boxes(nodes, "team", flip) == {
        "red": (70, 570, 210, 780), "7": (570, 920, 630, 980)}
    assert figure.group_boxes(nodes, "team", flip, pad=0.0) == {
        "red": (100, 600, 180, 750), "7": (600, 950, 600, 950)}
    assert figure.group_boxes(nodes, "absent", flip) == {}


# ── colours and wrapping ──────────────────────────────────────────────────

@pytest.mark.parametrize("value, rgb", [
    ("#ff8000", (255, 128, 0)), ("#0A0b0C", (10, 11, 12)), ("#000000", (0, 0, 0)),
    ("#gggggg", (153, 153, 153)), ("ff80000", (153, 153, 153)), ("#ff80", (153, 153, 153)),
    ("#ff800000", (153, 153, 153)), ("red", (153, 153, 153)), (None, (153, 153, 153)),
    ("", (153, 153, 153)), (0, (153, 153, 153)), ("#ff80zz", (153, 153, 153))])
def test_a_hex_colour_is_read_and_anything_else_is_grey(value, rgb):
    assert figure._rgb(value) == rgb


def test_wrapping_keeps_every_word_in_order_on_lines_that_fit():
    text = "one two three four five six seven"
    assert figure._wrap(text, 9) == ["one two", "three", "four five", "six seven"]
    assert figure._wrap(text, 1000) == [text]
    assert figure._wrap("exactly10!", 10) == ["exactly10!"]
    assert figure._wrap("fits in 10 x", 10) == ["fits in 10", "x"]
    assert figure._wrap("", 10) == [] and figure._wrap("   ", 10) == []
    assert figure._wrap("unbreakablyverylongword a", 5) == ["unbreakablyverylongword", "a"]


# ── a US Letter page ──────────────────────────────────────────────────────

def block(width, height, colour=(10, 60, 160)):
    return Image.new("RGB", (width, height), colour)


@pytest.mark.parametrize("size, sheet", [((400, 200), (3300, 2550)), ((200, 400), (2550, 3300)),
                                        ((300, 300), (2550, 3300))])
def test_a_page_is_us_letter_at_300_dpi_turned_to_suit_the_image(size, sheet):
    assert figure.letter_page(block(*size)).size == sheet


@pytest.mark.parametrize("size", [(400, 200), (200, 400), (4000, 1000), (1100, 850), (3, 2000)])
def test_the_image_fills_the_page_inside_half_inch_margins_and_is_centred(size):
    page = figure.letter_page(block(*size))
    left, top, right, bottom = figure.content_box(page)
    margin = 150  # half an inch at 300 dpi
    assert left >= margin - 1 and top >= margin - 1
    assert right <= page.width - margin + 1 and bottom <= page.height - margin + 1
    assert abs(left - (page.width - right)) <= 1 and abs(top - (page.height - bottom)) <= 1, "centred"
    touches_sides = left <= margin + 1
    touches_top = top <= margin + 1
    assert touches_sides or touches_top, "scaled up to the margins on its tighter side"
    drawn_ratio = (right - left) / (bottom - top)
    assert drawn_ratio == pytest.approx(size[0] / size[1], rel=0.02) or min(right - left, bottom - top) < 8


def test_resolution_and_margin_can_be_stated():
    page = figure.letter_page(block(400, 200), dpi=100, margin_in=1.0)
    assert page.size == (1100, 850)
    assert figure.content_box(page) == (100, 200, 1000, 650)
    assert page.getpixel((550, 425)) == (10, 60, 160) and page.getpixel((50, 425)) == WHITE and page.getpixel((550, 190)) == WHITE


def test_writing_names_both_files_after_the_base_and_stamps_the_resolution(tmp_path):
    pages = [block(400, 200), block(200, 400, (160, 60, 10))]
    out = figure.write(iter(pages), tmp_path / "fig.draft", dpi=200)
    assert out == {"png": str(tmp_path / "fig.png"), "pdf": str(tmp_path / "fig.pdf"), "pages": 2}
    with Image.open(tmp_path / "fig.png") as png:
        assert png.size == (400, 200), "the PNG is the first page as composed, not the letter sheet"
        assert png.info["dpi"] == pytest.approx((200, 200), abs=0.1)
    pdf = (tmp_path / "fig.pdf").read_bytes()
    assert pdf.startswith(b"%PDF")
    assert len(re.findall(rb"/Type\s*/Page(?![a-zA-Z])", pdf)) == 2
    # 11 x 8.5 in, then 8.5 x 11 in, in points: each sheet turned to suit its own page.
    boxes = [tuple(round(float(n)) for n in found.split()[2:])
             for found in re.findall(rb"/MediaBox\s*\[([^\]]*)\]", pdf)]
    assert boxes == [(792, 612), (612, 792)]

    one = figure.write([block(400, 200)], tmp_path / "single")
    assert one["pages"] == 1
    with Image.open(tmp_path / "single.png") as png:
        assert png.info["dpi"] == pytest.approx((300, 300), abs=0.1)


# ── the detail page ───────────────────────────────────────────────────────

def quartered():
    """A 400 x 400 map: red top-left, green top-right, blue bottom-left, black bottom-right."""
    image = Image.new("RGB", (400, 400), WHITE)
    draw = ImageDraw.Draw(image)
    draw.rectangle([0, 0, 199, 199], fill=(200, 0, 0))
    draw.rectangle([200, 0, 399, 199], fill=(0, 160, 0))
    draw.rectangle([0, 200, 199, 399], fill=(0, 0, 200))
    draw.rectangle([200, 200, 399, 399], fill=(0, 0, 0))
    return image


BOXES = {"red": (0, 0, 200, 200), "green": (200, 0, 400, 200), "blue": (0, 200, 200, 400)}


def test_each_group_is_magnified_into_its_own_cell_two_to_a_row():
    page = figure.detail_page(quartered(), BOXES, "Detail: team")
    # Three groups, two columns: two rows of 1020-pixel cells, 50 apart across.
    assert page.width == 70 + 2 * (1020 + 50) + 70
    centre = {name: (70 + (i % 2) * 1070 + 510, 190 + (i // 2) * 1110 + 510)
              for i, name in enumerate(BOXES)}
    assert page.getpixel(centre["red"]) == (200, 0, 0)
    assert page.getpixel(centre["green"]) == (0, 160, 0)
    assert page.getpixel(centre["blue"]) == (0, 0, 200)
    for cx, cy in centre.values():
        for dx, dy in ((-500, -500), (500, -500), (-500, 500), (500, 500)):
            assert page.getpixel((cx + dx, cy + dy)) == page.getpixel((cx, cy)), "the crop fills its cell"
        assert page.getpixel((cx + 535, cy)) == WHITE or cx > 1500, "cells do not run together"
    empty = (70 + 1070 + 510, 190 + 1110 + 510)
    assert page.getpixel(empty) == WHITE, "no fourth group, so no fourth cell"
    assert page.height >= 190 + 2 * 1110, "room for both rows and their names"


def test_a_crop_keeps_its_shape_and_is_centred_in_its_cell():
    page = figure.detail_page(quartered(), {"wide": (0, 0, 200, 100)}, "Detail", columns=1, cell=400, pad=10)
    assert page.width == 10 + (400 + 50) + 10
    inside = figure.content_box(page.crop((12, 192, 408, 588)))
    assert (inside[2] - inside[0], inside[3] - inside[1]) == (396, 200), "twice as wide as tall"
    assert page.getpixel((10 + 200, 190 + 200)) == (200, 0, 0)
    assert page.getpixel((10 + 200, 190 + 50)) == WHITE and page.getpixel((10 + 200, 190 + 350)) == WHITE


def test_a_box_reaching_past_the_map_is_cut_at_the_maps_edge():
    page = figure.detail_page(quartered(), {"corner": (-500, -500, 100, 100)}, "Detail", columns=1,
                              cell=300, pad=10)
    assert page.getpixel((10 + 150, 190 + 150)) == (200, 0, 0)
    assert page.getpixel((10 + 20, 190 + 20)) == (200, 0, 0), "the cell holds map, not the empty overhang"


def test_title_subtitle_and_group_names_are_written_and_a_subtitle_moves_the_cells_down():
    plain = figure.detail_page(quartered(), BOXES, "Detail: team", cell=300)
    titled = figure.detail_page(quartered(), BOXES, "Detail: team", "Same map, magnified.", cell=300)
    assert titled.height - plain.height == 60
    assert plain.getpixel((70 + 150, 190 + 150)) == (200, 0, 0)
    assert titled.getpixel((70 + 150, 250 + 150)) == (200, 0, 0)

    def ink(image, box):
        return figure.content_box(image.crop(box)) != (0, 0, box[2] - box[0], box[3] - box[1]) or \
            image.crop(box).getpixel((0, 0)) != WHITE

    assert ink(plain, (70, 40, 700, 130)), "the title is at the top"
    assert not ink(plain, (70, 131, 700, 185)) and ink(titled, (70, 131, 700, 185)), "the subtitle under it"
    for i in range(3):
        left, top = 70 + (i % 2) * 350, 190 + (i // 2) * 390 + 300
        assert ink(plain, (left, top + 8, left + 300, top + 80)), "each cell is named beneath it"
    assert not ink(plain, (70 + 350, 190 + 390 + 308, 70 + 650, 190 + 390 + 380)), "no name with no cell"
