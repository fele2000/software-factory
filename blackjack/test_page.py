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

import blackjack.server as srv

DIR = Path(srv.__file__).parent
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
        return r.read().decode()


def test_server_serves_only_the_three_files(port):
    assert "<html" in get(port, "/")
    assert get(port, "/style.css") == STYLE_CSS.read_text(encoding="utf-8")
    assert get(port, "/app.js") == APP_JS.read_text(encoding="utf-8")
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


def test_only_new_cards_get_slide_class():
    js = APP_JS.read_text(encoding="utf-8")
    assert "i >= old" in js and "slide" in js


def node_cards(cards):
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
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
