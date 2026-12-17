// Page script. Draws cards and talks to the server; it contains no game rules.
var RANK_NAMES = { J: "Jack", Q: "Queen", K: "King", A: "Ace" };
var SUIT_SYMBOLS = { hearts: "♥", diamonds: "♦", clubs: "♣", spades: "♠" };
var RED = "#c8102e";
var BLACK = "#111111";

// Suit symbols for ranks 2 to 10: font size and (x, y) centres on a 100 x 140 card.
// Even grids, sized so that neighbouring symbols do not overlap.
var T = 34, M = 70, B = 106;
function col(x, ys) { return ys.map(function (y) { return [x, y]; }); }
var PIPS = {
  "2": { size: 42, pts: [[50, T], [50, B]] },
  "3": { size: 42, pts: [[50, T], [50, M], [50, B]] },
  "4": { size: 32, pts: col(36, [T, B]).concat(col(64, [T, B])) },
  "5": { size: 32, pts: col(36, [T, B]).concat(col(64, [T, B]), [[50, M]]) },
  "6": { size: 32, pts: col(36, [T, M, B]).concat(col(64, [T, M, B])) },
  "7": { size: 28, pts: col(34, [34, 58, 82, 106]).concat(col(66, [46, 70, 94])) },
  "8": { size: 28, pts: col(34, [34, 58, 82, 106]).concat(col(66, [34, 58, 82, 106])) },
  "9": { size: 24, pts: [28, 50, 72].reduce(function (a, x) { return a.concat(col(x, [T, M, B])); }, []) },
  "10": { size: 23, pts: col(34, [30, 50, 70, 90, 110]).concat(col(66, [30, 50, 70, 90, 110])) }
};

var RESULT_TEXT = { "player win": "You win", "dealer win": "Dealer wins", "player bust": "Bust", "push": "Push", "split": "Round over" };

// Friendly result text from the server's outcome and chips_change (display only).
function resultText(outcome, change) {
  if (!outcome) { return ""; }
  var text = RESULT_TEXT[outcome] || outcome;
  if (change === null || change === undefined) { return text; }
  return text + (change > 0 ? " - you won " + change + " chips"
    : change < 0 ? " - you lost " + (-change) + " chips"
    : " - no chips won or lost");
}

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
  var corner = function (cls, extra) {
    return '<g class="corner ' + cls + '" fill="' + fill + '" text-anchor="middle" font-family="Arial, Helvetica, sans-serif"' + extra + '>' +
      '<text x="14" y="21" font-size="15" font-weight="bold">' + rank + '</text>' +
      '<text x="14" y="37" font-size="14">' + sym + '</text></g>';
  };
  s += corner("top-left", "") + corner("bottom-right", ' transform="rotate(180 50 70)"');
  if (PIPS[rank]) {
    var size = PIPS[rank].size;
    PIPS[rank].pts.forEach(function (p) {
      var flip = p[1] > 70 ? ' transform="rotate(180 ' + p[0] + ' ' + p[1] + ')"' : "";
      s += '<text class="pip" x="' + p[0] + '" y="' + (p[1] + Math.round(size * 0.33)) + '" font-size="' + size +
        '" text-anchor="middle" fill="' + fill + '"' + flip + '>' + sym + '</text>';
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

// New bet after clicking a chip: current bet plus chip, never more than the balance.
function addChip(bet, chip, balance) { return Math.min(bet + chip, balance); }

// Table styles: the key is the CSS class suffix ("style-" + key) and localStorage value.
var STYLE_KEY = "blackjack-table-style";
var DEFAULT_STYLE = "green";
var STYLES = ["green", "blue", "red"];

// The style to use on load: the saved one if valid, otherwise the default.
function chosenStyle(saved) { return STYLES.indexOf(saved) !== -1 ? saved : DEFAULT_STYLE; }

if (typeof module !== "undefined") {
  module.exports = {
    addChip: addChip, cardSvg: cardSvg, cardLabel: cardLabel, resultText: resultText, PIPS: PIPS,
    STYLES: STYLES, DEFAULT_STYLE: DEFAULT_STYLE, STYLE_KEY: STYLE_KEY, chosenStyle: chosenStyle
  };
}

if (typeof document !== "undefined") {
  var pending = 0;      // sum of clicked chips, not yet sent to the server
  var balance = 0;      // last balance from the server
  var shown = { player: 0, dealer: 0, dealerHidden: false };

  var $ = function (id) { return document.getElementById(id); };

  var renderHand = function (id, list, key, el) {
    var old = shown[key];
    var html = list.map(function (c, i) {
      var cls = "card";
      if (i >= old) { cls += " slide"; }
      else if (key === "dealer" && i === 1 && shown.dealerHidden && c !== null) { cls += " flip"; }
      return '<div class="' + cls + '">' + cardSvg(c) + "</div>";
    }).join("");
    (el || $(id)).innerHTML = html;
    shown[key] = list.length;
  };

  var HAND_TEXT = { "player win": "Win", "dealer win": "Lose", "player bust": "Bust", "push": "Push" };

  var showSplit = function (s) {
    $("split-area").hidden = !s.split;
    document.querySelector(".table").classList.toggle("is-split", !!s.split);
    $("player-area").hidden = s.split;
    if (!s.split) { shown.h0 = 0; shown.h1 = 0; return; }
    s.hands.forEach(function (h, i) {
      var box = $("hand-" + i);
      box.className = "split-hand" + (h.active ? " active" : "");
      box.querySelector(".marker").textContent = h.active ? "▶" : "";
      box.querySelector(".h-total").textContent = "(" + h.total + ")";
      box.querySelector(".h-bet").textContent = h.bet;
      box.querySelector(".h-res").hidden = !h.result;
      box.querySelector(".h-result").textContent = h.result ? HAND_TEXT[h.result] : "";
      renderHand(null, h.cards, "h" + i, box.querySelector(".hand"));
    });
  };

  var show = function (s) {
    showSplit(s);
    renderHand("player", s.player, "player");
    renderHand("dealer", s.dealer, "dealer");
    shown.dealerHidden = s.dealer.length > 1 && s.dealer[1] === null;
    balance = s.balance;
    $("balance").textContent = s.balance;
    $("stat-won").textContent = s.stats.won;
    $("stat-lost").textContent = s.stats.lost;
    $("stat-pushed").textContent = s.stats.pushed;
    $("stat-biggest-win").textContent = s.stats.biggest_win;
    $("player-total").textContent = s.player_total === null ? "" : "(" + s.player_total + ")";
    $("dealer-total").textContent = s.dealer_total === null ? "" : "(" + s.dealer_total + ")";
    var text = resultText(s.outcome, s.chips_change);
    $("outcome").textContent = text;
    if (!s.active) { pending = 0; }
    $("bet").textContent = s.active ? s.bet : pending;
    $("hit").disabled = !s.active;
    $("stand").disabled = !s.active;
    $("double").disabled = !s.can_double;
    $("split").disabled = !s.can_split;
    $("allin").disabled = s.active || s.game_over;
    $("deal").disabled = s.active || s.game_over;
    $("clear").disabled = s.active || s.game_over;
    Array.prototype.forEach.call(document.querySelectorAll(".chip"), function (b) {
      b.disabled = s.active || s.game_over;
    });
    $("gameover").hidden = !s.game_over;
  };

  var send = function (path, method, body) {
    if (path === "/deal" || path === "/restart") { shown.player = 0; shown.dealer = 0; shown.h0 = 0; shown.h1 = 0; shown.dealerHidden = false; }
    var opts = { method: method };
    if (body !== undefined) { opts.body = JSON.stringify(body); }
    fetch(path, opts).then(function (r) { return r.json(); }).then(function (s) {
      if (s.error) { $("message").textContent = s.error; return; }
      $("message").textContent = "";
      show(s);
    });
  };

  var applyStyle = function (style) {
    var table = document.querySelector(".table");
    STYLES.forEach(function (s) { table.classList.remove("style-" + s); });
    table.classList.add("style-" + style);
    Array.prototype.forEach.call(document.querySelectorAll(".style-btn"), function (b) {
      b.classList.toggle("selected", b.dataset.style === style);
    });
  };

  var savedStyle = null;
  try { savedStyle = localStorage.getItem(STYLE_KEY); } catch (e) { /* localStorage unavailable */ }
  applyStyle(chosenStyle(savedStyle));

  Array.prototype.forEach.call(document.querySelectorAll(".style-btn"), function (b) {
    b.onclick = function () {
      var style = b.dataset.style;
      applyStyle(style);
      try { localStorage.setItem(STYLE_KEY, style); } catch (e) { /* localStorage unavailable */ }
    };
  });

  Array.prototype.forEach.call(document.querySelectorAll(".chip"), function (b) {
    b.onclick = function () { pending = addChip(pending, Number(b.dataset.value), balance); $("bet").textContent = pending; };
  });
  $("allin").onclick = function () { pending = balance; $("bet").textContent = pending; };
  $("clear").onclick = function () { pending = 0; $("bet").textContent = pending; };
  $("deal").onclick = function () { send("/deal", "POST", { bet: pending }); };
  $("hit").onclick = function () { send("/hit", "POST"); };
  $("stand").onclick = function () { send("/stand", "POST"); };
  $("double").onclick = function () { send("/double", "POST"); };
  $("split").onclick = function () { send("/split", "POST"); };
  $("restart").onclick = function () { send("/restart", "POST"); };
  send("/state", "GET");
}
