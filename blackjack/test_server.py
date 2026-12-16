import json
import re
import threading
import urllib.request
from http.server import HTTPServer
from pathlib import Path

import blackjack.server as srv


def call(port, path, method="GET"):
    data = b"" if method == "POST" else None
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (port, path), method=method, data=data)
    with urllib.request.urlopen(req) as r:
        return r.read().decode()


def test_flow():
    s = HTTPServer(("127.0.0.1", 0), srv.Handler)
    port = s.server_address[1]
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        for _ in range(40):
            raw = call(port, "/new", "POST")
            st = json.loads(raw)
            assert len(st["player"]) == 2 and not st["over"] and st["outcome"] is None
            assert st["dealer"][1] is None and st["dealer_total"] is None
            hidden = srv.label(srv.game.round.dealer[1])
            assert hidden not in raw and hidden not in call(port, "/state")
            st = json.loads(call(port, "/hit", "POST"))
            if st["over"]:
                assert st["outcome"] == "player bust" and None not in st["dealer"]
            else:
                assert len(st["player"]) == 3 and st["dealer"][1] is None
                st = json.loads(call(port, "/stand", "POST"))
                assert st["over"] and None not in st["dealer"]
                assert st["outcome"] in ("player win", "dealer win", "push")
            assert json.loads(call(port, "/hit", "POST")) == st  # no change once over
    finally:
        s.shutdown()


def test_page_has_no_external_resources_or_rules():
    html = Path(srv.__file__).with_name("index.html").read_text()
    assert not re.search(r"(src|href)\s*=\s*[\"']https?:", html)
    assert "21" not in html and "17" not in html
