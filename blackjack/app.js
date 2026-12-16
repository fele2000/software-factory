// Page script. Draws cards and talks to the server; it contains no game rules.
var RANK_NAMES = { J: "Jack", Q: "Queen", K: "King", A: "Ace" };
var SUIT_SYMBOLS = { hearts: "♥", diamonds: "♦", clubs: "♣", spades: "♠" };
var RED = "#c8102e";
var BLACK = "#111111";

// Pip positions (x, y) on a 100 x 140 card, for ranks 2 to 10.
var L = 33, C = 50, R = 67;
var PIPS = {
  "2": [[C, 38], [C, 102]],
  "3": [[C, 38], [C, 70], [C, 102]],
  "4": [[L, 38], [R, 38], [L, 102], [R, 102]],
  "5": [[L, 38], [R, 38], [C, 70], [L, 102], [R, 102]],
  "6": [[L, 38], [R, 38], [L, 70], [R, 70], [L, 102], [R, 102]],
  "7": [[L, 38], [R, 38], [C, 54], [L, 70], [R, 70], [L, 102], [R, 102]],
  "8": [[L, 38], [R, 38], [C, 54], [L, 70], [R, 70], [C, 86], [L, 102], [R, 102]],
  "9": [[L, 36], [R, 36], [L, 57], [R, 57], [C, 70], [L, 83], [R, 83], [L, 104], [R, 104]],
  "10": [[L, 36], [R, 36], [C, 47], [L, 57], [R, 57], [L, 83], [R, 83], [C, 93], [L, 104], [R, 104]]
};

function cardLabel(card) {
  var parts = String(card).split(" of ");
  return (RANK_NAMES[parts[0]] || parts[0]) + " of " + parts[1];
}

// Takes a card string such as "Q of hearts" (or null for the hidden card) and returns SVG text.
function cardSvg(card) {
  var open = '<svg class="card-svg" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 140" role="img"';
  if (card === null || card === undefined) {
    return open + ' aria-label="Hidden card"><title>Hidden card</title>' +
      '<defs><pattern id="back-pattern" width="10" height="10" patternUnits="userSpaceOnUse">' +
      '<rect width="10" height="10" fill="#1f3a8a"/><path d="M0 0L10 10M10 0L0 10" stroke="#c9d3f5" stroke-width="1"/>' +
      '</pattern></defs>' +
      '<rect x="1" y="1" width="98" height="138" rx="9" fill="#ffffff" stroke="#333333"/>' +
      '<rect class="back" x="7" y="7" width="86" height="126" rx="5" fill="url(#back-pattern)"/></svg>';
  }
  var parts = String(card).split(" of ");
  var rank = parts[0], suit = parts[1];
  var sym = SUIT_SYMBOLS[suit];
  var fill = (suit === "hearts" || suit === "diamonds") ? RED : BLACK;
  var label = cardLabel(card);
  var s = open + ' aria-label="' + label + '"><title>' + label + '</title>' +
    '<rect class="face" x="1" y="1" width="98" height="138" rx="9" fill="#ffffff" stroke="#333333"/>';
  // Corners: top-left, and bottom-right (turned upside down).
  s += '<g class="corner top-left" fill="' + fill + '" text-anchor="middle">' +
    '<text x="12" y="20" font-size="16" font-weight="bold" font-family="Georgia, serif">' + rank + '</text>' +
    '<text x="12" y="34" font-size="14">' + sym + '</text></g>';
  s += '<g class="corner bottom-right" fill="' + fill + '" text-anchor="middle" transform="rotate(180 50 70)">' +
    '<text x="12" y="20" font-size="16" font-weight="bold" font-family="Georgia, serif">' + rank + '</text>' +
    '<text x="12" y="34" font-size="14">' + sym + '</text></g>';
  if (PIPS[rank]) {
    PIPS[rank].forEach(function (p) {
      var flip = p[1] > 70 ? ' transform="rotate(180 ' + p[0] + ' ' + (p[1] + 1) + ')"' : "";
      s += '<text class="pip" x="' + p[0] + '" y="' + (p[1] + 8) + '" font-size="24" text-anchor="middle" fill="' +
        fill + '"' + flip + '>' + sym + '</text>';
    });
  } else if (rank === "A") {
    s += '<text class="pip big" x="50" y="88" font-size="64" text-anchor="middle" fill="' + fill + '">' + sym + '</text>';
  } else {
    s += '<rect x="24" y="30" width="52" height="80" rx="4" fill="none" stroke="' + fill + '" stroke-width="2"/>' +
      '<text class="face-letter" x="50" y="86" font-size="54" font-weight="bold" font-style="italic" ' +
      'font-family="Georgia, serif" text-anchor="middle" fill="' + fill + '">' + rank + '</text>' +
      '<text x="32" y="46" font-size="12" text-anchor="middle" fill="' + fill + '">' + sym + '</text>' +
      '<text x="68" y="106" font-size="12" text-anchor="middle" fill="' + fill + '" transform="rotate(180 68 102)">' + sym + '</text>';
  }
  return s + '</svg>';
}

if (typeof module !== "undefined") { module.exports = { cardSvg: cardSvg, cardLabel: cardLabel }; }

if (typeof document !== "undefined") {
  var pending = 0;      // sum of clicked chips, not yet sent to the server
  var shown = { player: 0, dealer: 0, dealerHidden: false };

  var $ = function (id) { return document.getElementById(id); };

  var renderHand = function (id, list, key) {
    var old = shown[key];
    var html = list.map(function (c, i) {
      var cls = "card";
      if (i >= old) { cls += " slide"; }
      else if (key === "dealer" && i === 1 && shown.dealerHidden && c !== null) { cls += " flip"; }
      return '<div class="' + cls + '">' + cardSvg(c) + "</div>";
    }).join("");
    $(id).innerHTML = html;
    shown[key] = list.length;
  };

  var show = function (s) {
    renderHand("player", s.player, "player");
    renderHand("dealer", s.dealer, "dealer");
    shown.dealerHidden = s.dealer.length > 1 && s.dealer[1] === null;
    $("balance").textContent = s.balance;
    $("player-total").textContent = s.player_total === null ? "" : "(" + s.player_total + ")";
    $("dealer-total").textContent = s.dealer_total === null ? "" : "(" + s.dealer_total + ")";
    var text = s.outcome || "";
    if (s.outcome && s.chips_change !== null) {
      text += s.chips_change > 0 ? " - you won " + s.chips_change + " chips"
            : s.chips_change < 0 ? " - you lost " + (-s.chips_change) + " chips"
            : " - no chips won or lost";
    }
    $("outcome").textContent = text;
    if (!s.active) { pending = 0; }
    $("bet").textContent = s.active ? s.bet : pending;
    $("hit").disabled = !s.active;
    $("stand").disabled = !s.active;
    $("deal").disabled = s.active || s.game_over;
    $("clear").disabled = s.active || s.game_over;
    Array.prototype.forEach.call(document.querySelectorAll(".chip"), function (b) {
      b.disabled = s.active || s.game_over;
    });
    $("gameover").hidden = !s.game_over;
  };

  var send = function (path, method, body) {
    if (path === "/deal" || path === "/restart") { shown.player = 0; shown.dealer = 0; shown.dealerHidden = false; }
    var opts = { method: method };
    if (body !== undefined) { opts.body = JSON.stringify(body); }
    fetch(path, opts).then(function (r) { return r.json(); }).then(function (s) {
      if (s.error) { $("message").textContent = s.error; return; }
      $("message").textContent = "";
      show(s);
    });
  };

  Array.prototype.forEach.call(document.querySelectorAll(".chip"), function (b) {
    b.onclick = function () { pending += Number(b.dataset.value); $("bet").textContent = pending; };
  });
  $("clear").onclick = function () { pending = 0; $("bet").textContent = pending; };
  $("deal").onclick = function () { send("/deal", "POST", { bet: pending }); };
  $("hit").onclick = function () { send("/hit", "POST"); };
  $("stand").onclick = function () { send("/stand", "POST"); };
  $("restart").onclick = function () { send("/restart", "POST"); };
  send("/state", "GET");
}
