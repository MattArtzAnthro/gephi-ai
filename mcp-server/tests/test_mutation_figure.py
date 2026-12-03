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


# ── the position transform's edge cases ───────────────────────────────────

def rectangle(span_x=10.0, span_y=10.0, **extra):
    return [{"x": x, "y": y, **extra} for x in (0.0, span_x) for y in (0.0, span_y)]


def test_nodes_without_a_usable_position_do_not_shape_the_transform():
    placed = rectangle(size=2.0)
    stray = [{"y": 5.0, "size": 90.0}, {"x": 1e9, "size": 90.0},
             {"x": math.nan, "y": 0.0, "size": 90.0}, {"x": 0.0, "y": math.inf, "size": 90.0}]
    box = (10, 20, 410, 320)
    alone, among = figure.position_transform(placed, box), figure.position_transform(stray + placed, box)
    for n in placed:
        assert among(n["x"], n["y"]) == pytest.approx(alone(n["x"], n["y"]))


def test_nodes_with_no_size_are_fitted_centre_to_edge():
    to_pixel = figure.position_transform(rectangle(10.0, 5.0), (10, 20, 410, 320))
    assert to_pixel(0.0, 5.0) == pytest.approx((10, 20)), "left-most and highest: the box's top-left"
    assert to_pixel(10.0, 0.0) == pytest.approx((410, 320))
    assert to_pixel(5.0, 2.5) == pytest.approx((210, 170))


@pytest.mark.parametrize("nodes", [
    [{"x": 3.0, "y": 0.0}, {"x": 3.0, "y": 9.0}, {"x": 3.0, "y": 4.0}],
    [{"x": 0.0, "y": 7.0}, {"x": 9.0, "y": 7.0}, {"x": 4.0, "y": 7.0}],
    [{"x": 1.0, "y": 1.0}, {"x": 1.0, "y": 1.0}],
    [{"x": 1.0, "y": 1.0}],
])
def test_nodes_on_one_line_or_one_point_have_no_extent_to_fit(nodes):
    assert figure.position_transform(nodes, (0, 0, 400, 400)) is None


def test_a_layout_under_one_unit_across_is_fitted_like_any_other():
    to_pixel = figure.position_transform(rectangle(0.5, 0.25), (0, 0, 400, 300))
    assert to_pixel(0.0, 0.25) == pytest.approx((0, 0)) and to_pixel(0.5, 0.0) == pytest.approx((400, 300))


def test_a_box_with_half_a_pixel_to_spare_still_gets_a_transform():
    # Unit square, node size 19, box 10 x 10: the nodes' radius takes 4.75 px on each side,
    # leaving 0.5 px for the centres to span.
    to_pixel = figure.position_transform(rectangle(1.0, 1.0, size=19.0), (0, 0, 10, 10))
    assert to_pixel(0.0, 1.0) == pytest.approx((4.75, 4.75)) and to_pixel(1.0, 0.0) == pytest.approx((5.25, 5.25))


@pytest.mark.parametrize("box", [(0, 0, 30, 60), (0, 0, 60, 30)])
def test_a_box_the_widest_node_fills_exactly_leaves_nothing_to_fit(box):
    # Unit square, node size 2: the inset is (30 + 60) / 6 = 15 px, which is all of the short side.
    assert figure.position_transform(rectangle(1.0, 1.0, size=2.0), box) is None


# ── the detail page's arithmetic ──────────────────────────────────────────

def extent(image, colour):
    """Bounding box of the pixels that are exactly `colour`: (left, top, right, bottom)."""
    import numpy as np

    rows, cols = np.nonzero((np.asarray(image.convert("RGB")) == colour).all(axis=-1))
    return (int(cols.min()), int(rows.min()), int(cols.max()) + 1, int(rows.max()) + 1) if len(rows) else None


@pytest.mark.parametrize("groups, rows", [(1, 1), (2, 1), (3, 2), (4, 2), (5, 3)])
def test_the_detail_page_is_as_tall_as_its_rows_of_cells(groups, rows):
    boxes = {f"g{i}": (0, 0, 200, 200) for i in range(groups)}
    page = figure.detail_page(quartered(), boxes, "Detail")
    assert page.size == (70 + 2 * 1070 + 70, 190 + rows * (1020 + 90) + 70)


def test_a_tall_crop_is_fitted_by_its_height_and_centred_across_its_cell():
    # 100 x 200 of solid red, magnified 5.1 times: 510 x 1020 (509 once cut to whole pixels),
    # in the middle of a 1020 cell.
    page = figure.detail_page(quartered(), {"tall": (0, 0, 100, 200), "next": (0, 200, 100, 400)}, "Detail")
    left, _, right, _ = extent(page, (200, 0, 0))
    assert left == 70 + 255 and right - left in (509, 510)
    assert extent(page, (0, 0, 200))[0] == 70 + 1070 + 255, "second cell across"


def test_a_wide_crop_is_fitted_by_its_width_and_centred_down_its_cell():
    boxes = {"a": (0, 0, 200, 100), "b": (200, 0, 400, 100), "wide": (0, 200, 200, 300)}
    page = figure.detail_page(quartered(), boxes, "Detail")
    _, top, _, bottom = extent(page, (200, 0, 0))
    assert top == 190 + 255 and bottom - top in (509, 510)
    assert extent(page, (0, 0, 200))[1] == 190 + 1110 + 255, "second row down"


@pytest.mark.parametrize("box, shown", [((0, 0, 2, 200), True), ((0, 0, 1, 200), False),
                                        ((0, 0, 200, 2), True), ((0, 0, 200, 1), False)])
def test_a_group_two_pixels_across_is_shown_and_one_pixel_across_is_not(box, shown):
    page = figure.detail_page(quartered(), {"sliver": box}, "Detail")
    assert (extent(page, (200, 0, 0)) is not None) is shown
    below_title = page.crop((0, 190, page.width, page.height)).convert("L")
    assert (below_title.getextrema()[0] < 255) is shown, "no frame and no caption for a group left out"


def label_ink(name):
    page = figure.detail_page(quartered(), {name: (0, 0, 200, 200)}, "Detail")
    strip = page.crop((70, 190 + 1020 + 4, page.width, 190 + 1020 + 80))
    left, _, right, _ = figure.content_box(strip)
    return right - left


def test_each_cell_is_captioned_with_its_own_groups_name():
    assert label_ink("WWWWWWWWWWWW") > 2 * label_ink("il") > 0


# ── the composed figure ───────────────────────────────────────────────────

BLUE = (10, 60, 160)
TEAMS = {"channel": "colour", "column": "team", "groups": {"a": "#ff0000", "b": "#00aa00"}}


def test_the_map_is_drawn_2200_wide_with_a_55_pixel_margin_round_the_whole_figure():
    out = figure.compose(block(1100, 550), "Tall", None, [], [])
    assert figure.content_box(out) == (55, 55, out.width - 55, out.height - 55)
    left, top, right, bottom = extent(out, BLUE)
    assert (left, right, bottom - top) == (55, 55 + 2200, 1100), "twice the size, shape kept"
    assert bottom == out.height - 55 and top > 55, "the title is above it and nothing is below"


def test_a_subtitle_is_written_under_the_title_and_moves_the_map_down_fifty_pixels():
    plain = figure.compose(block(1100, 550), "Tall", None, [], [])
    titled = figure.compose(block(1100, 550), "Tall", "a subtitle", [], [])
    assert extent(titled, BLUE)[1] - extent(plain, BLUE)[1] == 50
    def between(image):
        return image.crop((0, 55 + 70, image.width, extent(image, BLUE)[1])).convert("L").getextrema()[0]

    assert between(titled) < 200, "ink between the title and the map"
    assert between(plain) == 255


def test_the_legend_starts_beside_the_top_of_the_map_fifty_pixels_to_its_right():
    out = figure.compose(block(1100, 550), "Tall", None, [TEAMS], [])
    map_box, red, green = extent(out, BLUE), extent(out, (255, 0, 0)), extent(out, (0, 170, 0))
    assert 50 <= red[0] - map_box[2] <= 53, "the first swatch, inside its outline"
    assert 110 <= red[1] - map_box[1] <= 130, "under the channel's heading and the column it encodes"
    assert (green[0], green[1] - red[1]) == (red[0], 50), "one swatch under the other"
    assert red[2] - red[0] == pytest.approx(31, abs=2) and red[3] - red[1] == pytest.approx(31, abs=2)


def legend_ink(map_height, channels, notes):
    """Height of everything drawn right of the map, for a map of the given height."""
    out = figure.compose(block(2200, map_height), "Tall", None, channels, notes)
    right_of_map = out.crop((extent(out, BLUE)[2] + 1, 0, out.width, out.height))
    box = figure.content_box(right_of_map)
    return box[3] - box[1]


GROUPS = {"channel": "colour", "column": "team", "groups": {f"g{i}": "#ff0000" for i in range(6)}}
ITEMS = {"channel": "shape", "items": [{"glyph": "square", "label": f"kind {i}", "note": "a note"}
                                       for i in range(6)]}
RAMP = {"channel": "size", "column": "degree", "palette": ["#ffffff", "#000000"], "range": (1, 40)}
NOTES = ["A first note that is long enough to be wrapped onto more than a single line of the key.",
         "A second note."] * 3


@pytest.mark.parametrize("channels, notes", [
    ([GROUPS, GROUPS], []), ([ITEMS, ITEMS], []), ([RAMP, GROUPS, ITEMS], []), ([RAMP], NOTES),
    ([GROUPS], NOTES), ([], NOTES)])
def test_a_legend_taller_than_the_map_is_drawn_whole(channels, notes):
    # Beside a very tall map there is room for any legend; beside a short one the canvas has to
    # be made tall enough for it. Nothing may be lost between the two.
    assert legend_ink(100, channels, notes) == legend_ink(3000, channels, notes) > 100


def test_each_note_adds_its_lines_to_the_legend():
    assert legend_ink(100, [GROUPS], NOTES) > legend_ink(100, [GROUPS], NOTES[:2]) > legend_ink(100, [GROUPS], [])


def legend_of(channel, notes=()):
    out = figure.compose(block(1100, 550), "Tall", None, [channel], list(notes))
    return out.crop((extent(out, BLUE)[2] + 1, 0, out.width, out.height))


def same_picture(a, b):
    from PIL import ImageChops

    return a.size == b.size and ImageChops.difference(a, b).getbbox() is None


@pytest.mark.parametrize("one, other", [
    ({"channel": "colour", "groups": {"a": "#ff0000"}}, {"channel": "size", "groups": {"a": "#ff0000"}}),
    ({"groups": {"a": "#ff0000"}}, {"channel": "colour", "groups": {"a": "#ff0000"}}),
    ({"channel": "node SIZE", "groups": {"a": "#ff0000"}}, {"channel": "Node Size", "groups": {"a": "#ff0000"}}),
    (TEAMS, {**TEAMS, "column": "house"}),
    (TEAMS, {k: v for k, v in TEAMS.items() if k != "column"}),
    (TEAMS, {**TEAMS, "groups": {"a": "#ff0000", "bbb": "#00aa00"}}),
    (TEAMS, {**TEAMS, "stats": {"a": "12 nodes"}}),
    ({"channel": "shape", "items": [{"glyph": "square", "label": "kin"}]},
     {"channel": "shape", "items": [{"glyph": "square", "label": "friend"}]}),
    ({"channel": "shape", "items": [{"glyph": "square", "label": "kin"}]},
     {"channel": "shape", "items": [{"glyph": "star", "label": "kin"}]}),
    ({"channel": "shape", "items": [{"glyph": "square", "label": "kin"}]},
     {"channel": "shape", "items": [{"glyph": "square", "label": "kin", "note": "by birth"}]}),
    ({"channel": "shape", "items": [{"glyph": "square", "label": "kin"}]},
     {"channel": "shape", "items": [{"glyph": "square", "label": "kin", "stat": "40%"}]}),
    ({"channel": "shape", "items": [{"glyph": "circle", "label": "kin"}]},
     {"channel": "shape", "items": [{"label": "kin"}]}),
    ({"channel": "size", "values": (1, 40)}, {"channel": "size", "values": (2, 40)}),
    ({"channel": "size", "values": (1, 40)}, {"channel": "size", "values": (1, 41)}),
    ({"channel": "size", "range": (1, 40)}, {"channel": "size", "range": (1, 40), "values": (1, 40)}),
    ({"channel": "size", "palette": ["#ffffff", "#000000"]}, {"channel": "size", "palette": ["#ffffff", "#ff0000"]}),
])
def test_what_the_legend_is_told_is_what_it_shows(one, other):
    same = one == {"channel": "shape", "items": [{"glyph": "circle", "label": "kin"}]}
    assert same_picture(legend_of(one), legend_of(other)) is same, "a circle is the glyph when none is named"


def test_a_channel_named_in_lower_case_is_given_a_capital_and_any_other_is_left_as_written():
    def headed(name):
        return legend_of({"channel": name, "groups": {"a": "#ff0000"}})

    assert same_picture(headed("colour"), headed("Colour"))


def test_a_ramp_runs_from_its_first_colour_to_its_last_and_is_marked_low_and_high():
    legend = legend_of({"channel": "size", "palette": ["#ff0000", "#00ff00", "#0000ff"]})
    row = extent(legend, (255, 0, 0))[1] + 10
    reds = [x for x in range(legend.width) if legend.getpixel((x, row)) == (255, 0, 0)]
    blues = [x for x in range(legend.width) if legend.getpixel((x, row)) == (0, 0, 255)]
    assert reds and blues and max(reds) < min(blues), "red at the low end, blue at the high end"
    assert extent(legend, (0, 255, 0)) is None, "the middle colour is not part of the ramp"
    assert max(blues) - min(reds) == pytest.approx(860 - 80, abs=3), "the bar leaves 80 px of the legend's width"
    under = legend.crop((0, row + 25, legend.width, row + 70)).convert("L")
    half = under.width // 2
    assert under.crop((0, 0, half, under.height)).getextrema()[0] < 200, "'low' under the left end"
    assert under.crop((half, 0, under.width, under.height)).getextrema()[0] < 200, "'high' under the right"


def test_notes_are_ruled_off_from_the_channels_above_them():
    with_note, without = legend_of(TEAMS, ["A note."]), legend_of(TEAMS)
    assert not same_picture(with_note, without)
    assert not same_picture(legend_of(TEAMS, ["A note."]), legend_of(TEAMS, ["Another note."]))
    # The rule is a line across the legend, 40 px short of its width.
    rule = extent(with_note, figure.RULE)
    assert rule is not None and rule[2] - rule[0] == pytest.approx(860 - 40, abs=2)


# ── small parts ───────────────────────────────────────────────────────────

def test_a_font_is_the_first_candidate_that_loads_regular_unless_bold_is_asked(monkeypatch):
    def load(path, size):
        if "missing" in path:
            raise OSError(path)
        return (path, size)

    monkeypatch.setattr(figure.ImageFont, "truetype", load)
    monkeypatch.setattr(figure.ImageFont, "load_default", lambda: "built-in")
    monkeypatch.setattr(figure, "_FONT_CANDIDATES", {
        False: ("missing-1.ttf", "missing-2.ttf", "regular.ttf", "later.ttf"), True: ("bold.ttf",)})
    assert figure.font(20) == ("regular.ttf", 20)
    assert figure.font(20, True) == ("bold.ttf", 20)
    monkeypatch.setattr(figure, "_FONT_CANDIDATES", {False: ("missing-1.ttf",), True: ("missing-2.ttf",)})
    assert figure.font(20) == "built-in"


def test_a_very_small_cross_still_fits_its_circle():
    cross = figure.glyph_outline("cross", 0.0, 0.0, 1.0)
    assert max(math.hypot(x, y) for x, y in cross) == pytest.approx(0.5)


def test_nodes_left_out_of_the_boxes_do_not_stop_the_ones_after_them():
    nodes = [{"x": 1.0, "y": 1.0, "attributes": {}},
             {"x": math.nan, "y": 0.0, "attributes": {"team": "red"}},
             {"x": 100.0, "y": 200.0, "attributes": {"team": "red"}},
             {"x": 1.0, "y": 1.0},
             {"x": 300.0, "y": 50.0, "attributes": {"team": "blue"}}]
    assert figure.group_boxes(nodes, "team", lambda x, y: (x, y)) == {
        "red": (70, 170, 130, 230), "blue": (270, 20, 330, 80)}


def test_a_colour_with_a_letter_past_f_is_not_a_hex_colour():
    assert figure._rgb("#0000gg") == (153, 153, 153)
    assert figure._rgb("#00gg00") == (153, 153, 153)


@pytest.mark.parametrize("mode", ["L", "P", "RGBA"])
def test_the_hit_rate_reads_an_image_of_any_mode_as_colours(mode):
    nodes = [{"x": float(i), "y": 3.0} for i in range(10)]
    image = dots([(i, 3) for i in range(0, 10, 2)]).convert(mode)
    assert figure.transform_hit_rate(image, nodes, lambda x, y: (x, y)) == 0.5


# ── the legend is read top to bottom ──────────────────────────────────────

MAGENTA = (255, 0, 255)
MARKER = {"channel": "marker", "groups": {"m": "#ff00ff"}}


def marker_top(*above, notes=()):
    """Where a magenta swatch lands when the given channels are drawn above it."""
    out = figure.compose(block(1100, 550), "Tall", None, [*above, MARKER], list(notes))
    return extent(out, MAGENTA)[1]


@pytest.mark.parametrize("part, room", [
    ({}, 0),
    ({"column": "team"}, 40),
    ({"groups": {"a": "#ff0000"}}, 50),
    ({"groups": {"a": "#ff0000", "b": "#00aa00", "c": "#0000aa"}}, 150),
    ({"items": [{"glyph": "square", "label": "kin"}]}, 78),
    ({"items": [{"glyph": "square", "label": "kin"}, {"glyph": "star", "label": "friend"}]}, 156),
    ({"palette": ["#ffffff", "#000000"]}, 80),
    ({"range": (1, 40)}, 50),
    ({"values": (1, 40)}, 50),
    ({"column": "degree", "palette": ["#ffffff", "#000000"], "range": (1, 40)}, 170),
])
def test_each_part_of_a_channel_takes_its_own_room_and_pushes_the_rest_down(part, room):
    # A channel with only a heading takes 46 px for the heading and 26 px after it.
    assert marker_top({"channel": "first"}) - marker_top() == 72
    assert marker_top({"channel": "first", **part}) - marker_top({"channel": "first"}) == room


def test_a_shape_is_drawn_in_its_own_row_inside_the_legends_edge():
    shapes = {"channel": "shape", "items": [{"glyph": "square"}]}
    out = figure.compose(block(1100, 550), "Tall", None, [MARKER, shapes], [])
    legend = out.crop((extent(out, BLUE)[2] + 1, 0, out.width, out.height))
    left, top, _, _ = extent(legend, MAGENTA)
    # The swatch's row is 50 px and its channel ends with 26 px; the next heading takes 46 px.
    row = top - 1 + 50 + 26 + 46
    glyph = figure.content_box(legend.crop((0, row, legend.width, legend.height)))
    assert glyph[0] >= left - 1, "no further left than the swatches above it"
    assert 0 <= glyph[1] <= 12 and 30 <= glyph[3] - glyph[1] <= 50, "in its own row, not over the heading"


def test_a_channel_with_no_name_is_headed_channel():
    groups = {"a": "#ff0000"}
    assert same_picture(legend_of({"groups": groups}), legend_of({"channel": "channel", "groups": groups}))


def test_notes_come_under_their_rule_one_line_after_another():
    def rule_and_text(notes):
        legend = legend_of(TEAMS, notes)
        rule = extent(legend, figure.RULE)
        under = figure.content_box(legend.crop((0, rule[3] + 1, legend.width, legend.height)))
        return rule, under, legend

    rule, under, legend = rule_and_text(["One."])
    green = extent(legend, (0, 170, 0))
    assert rule[1] == green[1] - 1 + 50 + 26, "the rule follows the last channel (a swatch's fill starts a pixel inside it)"
    assert 10 <= under[1] <= 40, "the first note starts a little under the rule"
    _, two, _ = rule_and_text(["One.", "One."])
    _, three, _ = rule_and_text(["One.", "One.", "One."])
    assert (two[3] - under[3], three[3] - two[3]) == (36, 36), "30 px a line and 6 px between notes"


@pytest.mark.parametrize("one, other", [
    ({"groups": {"a": "#ff0000"}, "stats": {"a": "12 nodes"}}, {"groups": {"a": "#ff0000"}, "stats": {"a": "7 nodes"}}),
    ({"items": [{"glyph": "square", "label": "kin", "note": "by blood"}]},
     {"items": [{"glyph": "square", "label": "kin", "note": "by marriage"}]}),
    ({"items": [{"glyph": "square", "label": "kin", "stat": "12 ties"}]},
     {"items": [{"glyph": "square", "label": "kin", "stat": "7 ties"}]}),
    ({"items": [{"glyph": "square", "label": "kin"}]}, {"items": [{"glyph": "square"}]}),
])
def test_a_count_or_a_note_beside_a_legend_entry_is_the_one_it_was_given(one, other):
    assert not same_picture(legend_of(one), legend_of(other))


def test_an_entry_with_no_label_has_nothing_written_beside_its_shape():
    bare = legend_of({"items": [{"glyph": "square"}]})
    assert same_picture(bare, legend_of({"items": [{"glyph": "square", "label": ""}]}))


def test_a_label_and_its_note_are_written_to_the_right_of_their_shape():
    shape = legend_of({"items": [{"glyph": "square"}]})
    labelled = legend_of({"items": [{"glyph": "square", "label": "kin", "note": "by blood"}]})
    assert figure.content_box(labelled)[2] > figure.content_box(shape)[2]
    assert figure.content_box(labelled)[0] == figure.content_box(shape)[0]


def test_a_second_line_of_subtitle_is_written_34_pixels_under_the_first():
    def words(subtitle):
        out = figure.compose(block(1100, 550), "Tall", subtitle, [], [])
        return figure.content_box(out.crop((0, 100, out.width, extent(out, BLUE)[1])))

    one, two = words("subtitle"), words(" ".join(["subtitle"] * 20))
    assert two[1] == one[1] and two[3] - one[3] == 34
