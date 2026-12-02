"""The shared map's page, driven in a real browser.

Spec: specs/shareable-map

pytest does not collect this file in the gate: the project environment has no browser. Run it by
hand, with a Python that has Playwright and its Chromium, before a release that touches the page:

    cd mcp-server && python3.12 -m pytest -q -p no:cacheprovider tests/web_map_browser.py

Every request other than the file itself is aborted and logged, so a test that passes has also
shown that the page needs nothing from the network.
"""

from __future__ import annotations

import io
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import web_map  # noqa: E402
from legend import legend_document  # noqa: E402

HOSTILE = '<img src=x onerror="window.pwned=1">'
CAPTION = "Who works with whom. ForceAtlas2; colour is the team."


def node(key, label, x, y, size, color, group):
    return {"key": key, "label": label, "x": x, "y": y, "size": size, "color": color,
            "attributes": {"group": group, "notes": "private"}}


def graph(*, trimmed=False, hostile=False, filtered=False, label="Alice"):
    nodes = [node("a", HOSTILE if hostile else label, 0, 0, 10, "rgb(200,0,0)", "north"),
             node("m", "Malik", 100, 50, 20, "rgb(0,160,0)", "south"),
             node("b", "Bea", -50, 80, 15, "rgb(0,0,200)", "south"),
             node("z", "Zed", 200, -100, 12, "rgb(120,120,0)", "west")]
    edges = [{"source": "a", "target": "m", "size": 2.0, "color": None},
             {"source": "m", "target": "b", "size": 1.0, "color": None},
             {"source": "b", "target": "z", "size": 1.0, "color": None}]
    return {"nodes": nodes, "edges": edges, "directed": False,
            "node_count_total": 6 if trimmed else 4, "edge_count_total": 5 if trimmed else 3,
            "truncated": trimmed, "filtered": filtered,
            "attr_key": {"group": "group", "notes": "notes"}}


@pytest.fixture(scope="module")
def browser():
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


@pytest.fixture
def open_map(browser, tmp_path):
    pages = []

    def opener(legend_svg=None, **kw):
        payload = web_map.select(graph(**kw), columns=["group"], anonymous=False)
        html = web_map.render(payload, title="Teams", caption=CAPTION, legend_svg=legend_svg)
        path = tmp_path / "map.html"
        path.write_text(html, encoding="utf-8")
        context = browser.new_context(offline=True, viewport={"width": 1200, "height": 800})
        page = context.new_page()
        page.outside = []
        url = path.as_uri()

        def guard(route):
            if route.request.url == url:
                route.continue_()
            else:
                page.outside.append(route.request.url)
                route.abort()

        page.route("**/*", guard)
        page.goto(url)
        page.wait_for_function("window.webMap && window.webMap.renderer")
        page.wait_for_timeout(150)
        pages.append(context)
        return page

    yield opener
    for context in pages:
        context.close()


def keys_by_label(page):
    return page.evaluate("""() => { const g = window.webMap.graph, out = {};
        g.forEachNode((k, a) => { out[a.label] = k; }); return out; }""")


def click_node(page, key):
    point = page.evaluate("""(k) => { const r = window.webMap.renderer;
        const p = r.framedGraphToViewport(r.getNodeDisplayData(k));
        const box = r.getContainer().getBoundingClientRect();
        return {x: box.left + p.x, y: box.top + p.y}; }""", key)
    page.mouse.click(point["x"], point["y"])
    page.wait_for_timeout(100)


def shown_colours(page):
    return page.evaluate("""() => { const r = window.webMap.renderer, out = {};
        window.webMap.graph.forEachNode(k => { out[k] = r.getNodeDisplayData(k).color; });
        return out; }""")


def test_r1_3_every_node_is_drawn_offline(open_map):
    from PIL import Image

    page = open_map()
    assert page.evaluate("window.webMap.graph.order") == 4
    inside = page.evaluate("""() => { const r = window.webMap.renderer, d = r.getDimensions();
        let n = 0; window.webMap.graph.forEachNode(k => {
          const p = r.framedGraphToViewport(r.getNodeDisplayData(k));
          if (p.x >= 0 && p.y >= 0 && p.x <= d.width && p.y <= d.height) n++; }); return n; }""")
    assert inside == 4
    # Each node's own colour is on screen at its centre: the canvas is painted, not just set up.
    centres = page.evaluate("""() => { const r = window.webMap.renderer, out = {};
        const box = r.getContainer().getBoundingClientRect();
        window.webMap.graph.forEachNode((k, a) => {
          const p = r.framedGraphToViewport(r.getNodeDisplayData(k));
          out[k] = [Math.round(box.left + p.x), Math.round(box.top + p.y), a.color]; });
        return out; }""")
    shot = Image.open(io.BytesIO(page.screenshot())).convert("RGB")
    for x, y, colour in centres.values():
        want = [int(v) for v in colour[4:-1].split(",")]
        got = shot.getpixel((x, y))
        assert all(abs(g - w) <= 40 for g, w in zip(got, want, strict=True)), (colour, got)
    assert page.outside == []


def test_r1_2_no_request_leaves_the_page(open_map):
    page = open_map(hostile=True)
    page.fill("#search", "img")
    page.wait_for_timeout(100)
    assert page.outside == []
    assert page.evaluate("window.pwned") is None
    assert page.locator("#hits button").first.text_content() == HOSTILE


def test_r1_4_wheel_zooms_and_drag_pans(open_map):
    page = open_map()
    camera = "window.webMap.renderer.getCamera().getState()"
    before = page.evaluate(camera)
    page.mouse.move(900, 700)
    page.mouse.wheel(0, -400)
    page.wait_for_timeout(300)
    zoomed = page.evaluate(camera)
    assert zoomed["ratio"] < before["ratio"]
    page.mouse.move(900, 700)
    page.mouse.down()
    page.mouse.move(700, 600, steps=8)
    page.mouse.up()
    page.wait_for_timeout(300)
    panned = page.evaluate(camera)
    assert (panned["x"], panned["y"]) != (zoomed["x"], zoomed["y"])


def test_r2_1_search_highlights_every_label_containing_the_text(open_map):
    page = open_map()
    keys = keys_by_label(page)
    page.fill("#search", "ALI")
    page.wait_for_timeout(100)
    assert sorted(page.evaluate("window.webMap.state().matches")) == sorted([keys["Alice"], keys["Malik"]])
    assert sorted(page.locator("#hits button").all_text_contents()) == ["Alice", "Malik"]
    colours = shown_colours(page)
    assert colours[keys["Alice"]] == "rgb(200,0,0)"
    assert colours[keys["Zed"]] != "rgb(120,120,0)", "a node that does not match is dimmed"


def test_r2_2_clicking_a_node_shows_its_label_and_shared_columns(open_map):
    page = open_map()
    click_node(page, keys_by_label(page)["Malik"])
    assert page.locator("#panel").is_visible()
    assert page.locator("#panel h2").text_content() == "Malik"
    assert page.locator("#panel dt").all_text_contents() == ["group"]
    assert page.locator("#panel dd").all_text_contents() == ["south"]
    assert "private" not in page.content()


def test_r2_3_clicking_a_node_highlights_its_neighbours_and_dims_the_rest(open_map):
    page = open_map()
    keys = keys_by_label(page)
    click_node(page, keys["Malik"])
    state = page.evaluate("window.webMap.state()")
    assert state["selected"] == keys["Malik"]
    assert sorted(state["neighbours"]) == sorted([keys["Alice"], keys["Bea"]])
    colours = shown_colours(page)
    assert colours[keys["Bea"]] == "rgb(0,0,200)"
    assert colours[keys["Zed"]].startswith("rgba(") and colours[keys["Zed"]].endswith(",0.12)")


def test_r2_4_the_first_tab_reaches_the_search_box(open_map):
    page = open_map()
    page.keyboard.press("Tab")
    assert page.evaluate("document.activeElement.id") == "search"
    assert page.evaluate("document.activeElement.labels[0].textContent") == "Find"


def test_r2_5_clearing_the_search_restores_every_node(open_map):
    page = open_map()
    exported = shown_colours(page)
    page.fill("#search", "bea")
    page.wait_for_timeout(100)
    assert shown_colours(page) != exported
    page.fill("#search", "")
    page.wait_for_timeout(100)
    assert shown_colours(page) == exported
    assert page.evaluate("window.webMap.state().matches") is None


def test_r4_2_the_caption_is_visible_on_load(open_map):
    page = open_map()
    assert page.locator("#caption").is_visible()
    assert page.locator("#caption").text_content() == CAPTION
    assert page.title() == "Teams"


def test_r5_3_a_trimmed_map_says_how_much_it_shows(open_map):
    page = open_map(trimmed=True)
    note = page.locator("#shown")
    assert note.is_visible()
    assert "4 of 6 nodes" in note.text_content() and "3 of 5 edges" in note.text_content()


def test_an_untrimmed_map_has_no_trimming_note(open_map):
    assert not open_map().locator("#shown").is_visible()


def test_a_filtered_map_says_how_much_of_the_network_it_shows(open_map):
    note = open_map(filtered=True, trimmed=True).locator("#shown")
    assert note.is_visible()
    text = note.text_content()
    assert "4 of 6 nodes" in text and "3 of 5 edges" in text and "filter in Gephi" in text


def test_r4_3_the_legend_the_server_draws_is_shown(open_map):
    items = [{"channel": "node colour", "column": "group",
              "groups": {"north": "#c80000", "south": "#00a000"}}]
    svg = legend_document(items).split("?>", 1)[1].strip()
    legend = open_map(legend_svg=svg).locator("#legend")
    assert legend.is_visible()
    assert legend.locator("svg").count() == 1
    text = legend.text_content()
    assert "group" in text and "north" in text and "south" in text


def test_a_label_in_any_script_can_be_found(open_map):
    page = open_map(label="Zoë Łukasz 東京")
    page.fill("#search", "zoë")
    page.wait_for_timeout(100)
    assert page.locator("#hits button").all_text_contents() == ["Zoë Łukasz 東京"]
