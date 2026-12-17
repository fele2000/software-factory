"""Tests for the static files and the SVG card drawing (run through node)."""
import json
import re
import shutil
import subprocess
import threading
import urllib.error
import urllib.request
from http.server import HTTPServer
from pathlib import Path

import pytest

import blackjack.web.server as srv

DIR = Path(srv.__file__).parent / "static"
APP_JS = DIR / "app.js"
STYLE_CSS = DIR / "style.css"
INDEX = DIR / "index.html"


@pytest.fixture
def port():
    httpd = HTTPServer(("127.0.0.1", 0), srv.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield httpd.server_address[1]
    httpd.shutdown()
    httpd.server_close()


def get(port, path):
    with urllib.request.urlopen("http://127.0.0.1:%d%s" % (port, path)) as r:
        return r.read()


def test_server_serves_only_the_three_files(port):
    assert b"<html" in get(port, "/")
    assert get(port, "/style.css") == STYLE_CSS.read_bytes()
    assert get(port, "/app.js") == APP_JS.read_bytes()
    for path in ("/server.py", "/index.html", "/style.css/", "/app.js?x=1", "/test_page.py"):
        with pytest.raises(urllib.error.HTTPError) as e:
            get(port, path)
        assert e.value.code == 404


def test_no_external_resources_in_any_file():
    for f in (INDEX, APP_JS, STYLE_CSS):
        text = f.read_text(encoding="utf-8")
        assert not re.search(r"https?://(?!www\.w3\.org/2000/svg)", text), f.name
        assert "@import" not in text


def test_reduced_motion_disables_animation():
    css = STYLE_CSS.read_text(encoding="utf-8")
    assert re.search(r"prefers-reduced-motion:\s*reduce\)\s*\{[^}]*animation:\s*none", css)


def test_css_hides_hidden_elements():
    css = STYLE_CSS.read_text(encoding="utf-8")
    assert re.search(r"\[hidden\]\s*\{\s*display:\s*none\s*!important;?\s*\}", css)


def test_only_new_cards_get_slide_class():
    js = APP_JS.read_text(encoding="utf-8")
    assert "i >= old" in js and "slide" in js


def node_cards(cards):
    node = shutil.which("node")
    if node is None:
        pytest.fail("node is not installed; the card tests need it")
    script = ("const a=require(process.argv[1]);"
              "const c=JSON.parse(process.argv[2]);"
              "console.log(JSON.stringify(c.map(x=>a.cardSvg(x))));")
    out = subprocess.run([node, "-e", script, str(APP_JS), json.dumps(cards)],
                         capture_output=True, text=True, encoding="utf-8", check=True)
    return json.loads(out.stdout)


ALL_CARDS = [r + " of " + s for s in ("clubs", "diamonds", "hearts", "spades")
             for r in ("2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K", "A")]
NAMES = {"J": "Jack", "Q": "Queen", "K": "King", "A": "Ace"}
SYMBOLS = {"hearts": "♥", "diamonds": "♦", "clubs": "♣", "spades": "♠"}
RED, BLACK = "#c8102e", "#111111"


def test_all_52_cards_drawn_correctly():
    svgs = node_cards(ALL_CARDS)
    assert len(svgs) == 52
    for card, svg in zip(ALL_CARDS, svgs):
        rank, suit = card.split(" of ")
        colour, other = (RED, BLACK) if suit in ("hearts", "diamonds") else (BLACK, RED)
        assert svg.startswith("<svg") and svg.endswith("</svg>")
        assert 'aria-label="%s of %s"' % (NAMES.get(rank, rank), suit) in svg
        pips = re.findall(r'<text class="pip[^"]*"[^>]*>(.)</text>', svg)
        assert all(p == SYMBOLS[suit] for p in pips)
        assert svg.count('fill="%s"' % colour) >= 3
        assert 'fill="%s"' % other not in svg
        assert 'class="corner top-left"' in svg and 'class="corner bottom-right"' in svg
        if rank.isdigit():
            assert len(pips) == int(rank)
            assert "face-letter" not in svg
        elif rank == "A":
            assert len(pips) == 1 and 'class="pip big"' in svg
        else:
            assert len(pips) == 0
            assert '<text class="face-letter"' in svg and ">%s</text>" % rank in svg


def test_hidden_card_has_pattern_and_no_rank_or_suit():
    svg = node_cards([None])[0]
    assert 'class="back"' in svg and "<pattern" in svg
    assert 'aria-label="Hidden card"' in svg and "<title>Hidden card</title>" in svg
    assert "<text" not in svg
    for word in ("hearts", "diamonds", "clubs", "spades"):
        assert word not in svg


def node_eval(expr):
    node = shutil.which("node")
    if node is None:
        pytest.fail("node is not installed; the card tests need it")
    script = "const a=require(process.argv[1]);console.log(JSON.stringify(" + expr + "))"
    out = subprocess.run([node, "-e", script, str(APP_JS)],
                         capture_output=True, text=True, encoding="utf-8", check=True)
    return json.loads(out.stdout)


def test_friendly_results():
    r = node_eval('[a.resultText("player win",20),a.resultText("dealer win",-20),a.resultText("player bust",-5),'
                  'a.resultText("push",0),a.resultText(null,null)]')
    assert r == ["You win - you won 20 chips", "Dealer wins - you lost 20 chips", "Bust - you lost 5 chips",
                 "Push - no chips won or lost", ""]


def test_suit_symbols_do_not_overlap_and_are_larger():
    pips = node_eval("a.PIPS")
    for rank in map(str, range(2, 11)):
        size, pts = pips[rank]["size"], pips[rank]["pts"]
        assert len(pts) == int(rank)
        for i, p in enumerate(pts):
            assert 20 <= p[0] <= 80 and 20 <= p[1] <= 120
            for q in pts[:i]:
                assert max(abs(p[0] - q[0]), abs(p[1] - q[1])) >= 0.85 * size, (rank, p, q)
    assert all(pips[r]["size"] >= 32 for r in "23456")


def test_corner_text_uses_arial_and_ten_stays_inside_card():
    svg = node_cards(["10 of hearts"])[0]
    assert "Arial" in svg
    assert 'x="14" y="21" font-size="15"' in svg  # centred at 14: "10" spans about 4 to 24


def test_style_selector_appears_above_the_table_with_all_options():
    html = INDEX.read_text(encoding="utf-8")
    selector_pos = html.index('id="style-selector"')
    table_pos = html.index('class="table')
    assert selector_pos < table_pos
    buttons = re.findall(r'<button class="style-btn" data-style="(\w+)">([^<]+)</button>', html)
    assert buttons == [("green", "Green felt"), ("blue", "Blue felt"), ("red", "Dark red")]


def test_table_defaults_to_green_felt_in_markup():
    html = INDEX.read_text(encoding="utf-8")
    assert re.search(r'<div class="table style-green">', html)


def test_css_defines_a_distinct_background_for_each_table_style():
    css = STYLE_CSS.read_text(encoding="utf-8")
    backgrounds = {}
    for style in ("green", "blue", "red"):
        m = re.search(r"\.table\.style-%s\s*\{\s*background:\s*([^;]+);" % style, css)
        assert m, style
        backgrounds[style] = m.group(1)
    assert len(set(backgrounds.values())) == 3


def test_js_exposes_style_constants_and_picks_the_saved_or_default_style():
    styles, default, key = node_eval("a.STYLES"), node_eval("a.DEFAULT_STYLE"), node_eval("a.STYLE_KEY")
    assert styles == ["green", "blue", "red"]
    assert default == "green"
    assert isinstance(key, str) and key
    assert node_eval('a.chosenStyle("blue")') == "blue"
    assert node_eval('a.chosenStyle("not-a-style")') == "green"
    assert node_eval("a.chosenStyle(null)") == "green"


def test_js_applies_and_persists_the_chosen_style(port):
    html = get(port, "/").decode("utf-8")
    assert "style-selector" in html

    js = APP_JS.read_text(encoding="utf-8")
    assert "localStorage.getItem(STYLE_KEY)" in js
    assert "localStorage.setItem(STYLE_KEY, style)" in js
    assert 'table.classList.add("style-" + style)' in js
    assert 'b.dataset.style === style' in js
