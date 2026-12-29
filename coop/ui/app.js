"use strict";
// The window. It draws whatever the app on this PC reports and sends button clicks back.

const TOKEN = document.querySelector("meta[name=coop]").content;
const $ = (id) => document.getElementById(id);
const PAGES = [["race", "Race weekend"], ["car", "Car upgrades"], ["contracts", "Contracts"],
  ["standings", "Standings"], ["season", "Season"], ["settings", "Settings"]];
const KINDS = { qualifying: "Qualifying", sprint_qualifying: "Sprint qualifying", sprint: "Sprint", race: "Race" };
const OUT = { finished: "Finished", dnf: "Didn't finish", dsq: "Disqualified", nc: "Not classified", retired: "Retired", dns: "Didn't start" };
const ui = { page: "race", draft: {}, busy: false, seen: new Set(), log: null, saves: null, open: {} };
let V = null, C = null, S = null, lost = false;

// ------------------------------------------------------------ small helpers

function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className = v;
    else if (k === "style") el.style.cssText = v;
    else if (k === "value") el.value = v;
    else if (v === true) el.setAttribute(k, "");
    else el.setAttribute(k, v);
  }
  add(el, kids);
  if (tag === "select" && props && props.value !== undefined) el.value = props.value;
  return el;
}
function add(el, kids) {
  for (const kid of kids.flat(Infinity)) if (kid !== null && kid !== undefined && kid !== false) el.append(kid);
}
const p = (text, cls) => h("p", { class: cls }, text);
const money = (n) => `$${n.toFixed(1)}M`;
const plural = (n, one, many) => `${n} ${n === 1 ? one : many || one + "s"}`;
const lap = (ms) => (ms > 1 ? `${Math.floor(ms / 60000)}:${((ms % 60000) / 1000).toFixed(3).padStart(6, "0")}` : "");
const kindName = (k) => KINDS[k] || k;
const session = () => { const k = S.sessions[S.index]; return (k.includes("qualifying") ? "" : "the ") + kindName(k).toLowerCase(); };
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

function button(text, action, cls, extra) {
  return h("button", { type: "button", class: cls, disabled: ui.busy, onclick: action, ...extra }, text);
}
function field(id, title, props = {}, hint) {
  const { start = "", tag = "input", kids = [], ...rest } = props;
  const value = ui.draft[id] ?? start;
  const el = h(tag, { id, ...rest, value: tag === "select" ? undefined : value,
    oninput: (e) => { ui.draft[id] = e.target.value; } }, kids);
  if (tag === "select") {
    el.value = value;
    if (el.selectedIndex < 0) { delete ui.draft[id]; el.value = start; } // that choice is gone
  }
  return h("label", { for: id }, title, el, hint && h("span", { class: "soft" }, hint));
}
const read = (id, start = "") => ui.draft[id] ?? start;
const options = (pairs) => pairs.map(([v, t]) => h("option", { value: v }, t));

// ------------------------------------------------------------ talking to the app

async function call(op, payload = {}) {
  const reply = await fetch("/api/do", { method: "POST",
    headers: { "X-Coop": TOKEN, "Content-Type": "application/json" }, body: JSON.stringify({ op, payload }) });
  const answer = await reply.json();
  if (answer.error) throw new Error(answer.error);
  return answer.data;
}
async function run(op, payload = {}, after) {
  if (ui.busy) return;
  ui.busy = true;
  draw();
  try {
    const sent = C && C.at ? { at: C.at, ...payload } : payload;
    const data = await call(op, sent);
    if (after) after(data);
  } catch (e) {
    toast(e instanceof TypeError ? "F1 Co-op has closed. Open it again" : e.message, "error");
  }
  ui.busy = false;
  draw();
}
async function follow() {
  let known = -1;
  for (;;) {
    try {
      const reply = await fetch(`/api/state?known=${known}`, { headers: { "X-Coop": TOKEN } });
      const next = await reply.json();
      if (next.error) { location.reload(); return; }
      if (next.failed) { toast(next.failed, "error"); await new Promise((r) => setTimeout(r, 8000)); continue; }
      const moved = !V || lost || !same({ ...V, revision: 0 }, { ...next, revision: 0 });
      known = next.revision;
      lost = false;
      if (moved) take(next);
    } catch {
      if (!lost) { lost = true; draw(); }
      await new Promise((r) => setTimeout(r, 1500));
    }
  }
}
function take(next) {
  const before = S;
  V = next; C = next.career; S = C && C.state;
  if (!before || !S || before.events !== S.events || before.id !== S.id) { ui.log = null; ui.saves = null; }
  if (before && S && (before.year !== S.year || before.round !== S.round))
    for (const k of Object.keys(ui.draft)) if (/^[oc]-/.test(k)) delete ui.draft[k];
  for (const d of document.querySelectorAll("dialog[data-at]")) if (!C || !same(C.at, JSON.parse(d.dataset.at))) {
    d.close();
    d.remove();
    toast("The career moved on, so that result is no longer needed");
  }
  if (!!before !== !!S) ui.page = "race";
  for (const n of V.notices) if (!ui.seen.has(n.id)) { ui.seen.add(n.id); toast(n.text, n.kind); }
  draw();
}
function toast(text, kind) {
  const el = h("div", { class: "toast " + (kind === "error" ? "error" : "") }, text);
  const all = $("toasts");
  all.append(el);
  if (all.showPopover) { // shown again, so it lies above a dialog that opened later
    if (all.matches(":popover-open")) all.hidePopover();
    all.showPopover();
  }
  setTimeout(() => el.remove(), kind === "error" ? 9000 : 6000);
}

// ------------------------------------------------------------ drawing

let focus = null;
const twins = (f) => [...$(f.area).querySelectorAll(f.tag)].filter((x) => x.id === f.id && (f.tag !== "BUTTON" || x.textContent === f.text));
function draw() {
  // Everything is drawn again, so remember where the keyboard was and what was folded open.
  const active = document.activeElement, area = active && active.closest("#top, #tabs, #asks, #page");
  if (area) {
    focus = { area: area.id, tag: active.tagName, id: active.id, text: active.textContent, from: active.selectionStart, to: active.selectionEnd };
    focus.at = twins(focus).indexOf(active);
  } else if (active !== document.body) focus = null; // else a pressed button that is switched off for a moment
  for (const d of $("page").querySelectorAll("details")) ui.open[d.firstChild.textContent] = d.open;
  $("top").replaceChildren(...top_());
  $("tabs").replaceChildren(...(S ? PAGES.map(([id, name]) => h("button", { type: "button",
    "aria-current": ui.page === id ? "page" : null, onclick: () => { ui.page = id; draw(); scrollTo(0, 0); } }, name)) : []));
  $("asks").replaceChildren(...asks());
  const page = lost ? gone() : !V ? p("Opening") : !C ? home() : !S ? connecting() : pages[ui.page]();
  $("page").replaceChildren(...[page].flat());
  for (const d of $("page").querySelectorAll("details")) d.open = ui.open[d.firstChild.textContent] ?? d.open;
  const el = focus && twins(focus)[focus.at];
  if (el) {
    el.focus({ preventScroll: true });
    try { if (focus.from !== null && focus.from !== undefined) el.setSelectionRange(focus.from, focus.to); } catch { /* not a text field */ }
  }
  if (!el || !el.disabled) focus = null;
}
function gone() {
  return h("div", { class: "stack" }, h("h1", {}, "F1 Co-op is closed"),
    p("Your career is saved. Open F1 Co-op again to continue."));
}
function connecting() {
  return h("div", { class: "stack" }, h("h1", {}, "Looking for your friend's PC"),
    p(C.error || "This takes a few seconds."),
    p("The career lives on the host's PC, so F1 Co-op has to be open there.", "soft"),
    h("div", { class: "row" }, button("Close career", () => run("close"))));
}
function top_() {
  if (!S) return [h("span", { class: "name" }, "F1 Co-op"),
    h("div", { class: "links" }, V && button("Quit", quit, "plain"))];
  const on = C.online[S.friend];
  return [
    h("div", {}, h("div", { class: "name" }, S.name),
      h("div", { class: "soft" }, S.phase === "weekend" ? `${S.year}, round ${S.round} of ${S.rounds}` : S.phase === "winter" ? `After the ${S.year} season` : "Career complete")),
    h("div", { class: "links" },
      h("span", {}, h("i", { class: "dot " + (on && C.connected ? "on" : "") }),
        !C.connected ? "Reconnecting" : `${S.players[S.friend]} is ${on ? "online" : "offline"}`),
      S.phase === "weekend" && restartButton(),
      button("Close career", () => run("close"), "plain"), button("Quit", quit, "plain")),
  ];
}
function quit() {
  confirmBox("Quit F1 Co-op?", "Everything is saved. While it's closed, results don't count" +
    (C && C.role === "host" ? " and your friend can't open the career." : "."), "Quit",
  async () => { try { await call("quit"); } catch { /* it is closing */ } lost = true; draw(); });
}
function restartButton() {
  const mine = S.votes[S.me];
  if (mine && mine[0] === "restart") return button("Cancel restart", () => run("cancel"));
  return button("Restart race", () => run("restart", { how: "game" }), "stop",
    { title: C.hotkey ? "Ctrl+Alt+R does the same while you drive" : null });
}

// ------------------------------------------------------------ requests that need both players

const track = (id) => (S.circuits.find((c) => c.id === id) || {}).name || "an add-on circuit";
function wish(vote) {
  const what = session();
  switch (vote[0]) {
    case "restart": return vote[1] === "game" ? "restart F1 25 on both PCs" : `restart ${what} from the lobby`;
    case "simulate": return `simulate ${what}`;
    case "skip": return `leave out ${S.event}`;
    case "substitute": return vote[1] === null ? `drive ${S.venue} after all` : `drive ${S.event} at ${track(vote[1])}`;
    case "undo": return "take back the last session, and the upgrades and contracts since then";
    case "begin": return `start the ${S.year + 1} season`;
    case "stand_ins": return vote[1] === "pace" ? "give the fast teams the game's fast cars" : "keep every team in the car with its own name";
  }
  return "continue";
}
const payloadOf = (v) => (v[0] === "restart" ? { how: v[1] } : v[0] === "substitute" ? { track: v[1] } : v[0] === "stand_ins" ? { by: v[1] } : {});
function asks() {
  if (!S || lost) return [];
  const mine = S.votes[S.me], theirs = S.votes[S.friend], out = [];
  if (theirs && !same(mine, theirs)) {
    out.push(h("div", { class: "ask " + (theirs[0] === "restart" ? "red" : "") },
      h("span", {}, `${S.players[S.friend]} wants to ${wish(theirs)}.`),
      h("div", { class: "row" }, button("Yes", () => run(theirs[0], payloadOf(theirs))),
        button("No", () => run("decline")))));
  } else if (mine) {
    out.push(h("div", { class: "ask" }, h("span", {}, `You asked to ${wish(mine)}. ${S.players[S.friend]} has to agree.`),
      h("div", { class: "row" }, button("Cancel", () => run("cancel")))));
  }
  return out;
}

// ------------------------------------------------------------ home

function home() {
  const years = Array.from({ length: 11 }, (_, i) => [2016 + i, String(2016 + i)]);
  return h("div", { class: "stack wide" },
    V.careers.length > 0 && h("section", { class: "panel" }, h("h2", {}, "Your careers"),
      h("ul", { class: "rows" }, V.careers.map((c) => h("li", {},
        h("div", {}, h("h3", {}, c.name), p(c.role === "host" ? "Saved on this PC" : "Saved on your friend's PC, with a copy here", "soft")),
        h("div", { class: "row" },
          c.role === "guest" && c.copy && button("Host it here", () => confirmBox("Host this career from now on?",
            "Use this when your friend's PC is gone. You continue from the copy on this PC and send them a new invite code. Their own version stops being the shared one.",
            "Host it here", () => run("take_over", { id: c.id })), "plain"),
          c.backups.length > 0 && button("Backups", () => backupBox(c), "plain"),
          button("Remove", () => confirmBox("Remove this career from the list?", "Its save file stays on the disk.", "Remove", () => run("forget", { id: c.id })), "plain"),
          button("Open", () => run("open", { id: c.id }), "main")))))),
    V.invited && h("section", { class: "panel stack" }, h("h2", {}, "Join your friend's career"),
      p("The invite is already in this folder. Your friend needs to have F1 Co-op open."),
      field("i-name", "Your name", { start: V.name, maxlength: 24 }),
      h("div", {}, button("Join career", () => run("join", { code: V.invited, name: read("i-name", V.name) }), "main"))),
    h("div", { class: "two" },
      h("section", { class: "panel stack" }, h("h2", {}, "Start a career"),
        p("The career is saved on this PC. Your friend joins with a code.", "soft"),
        field("n-name", "Career name", { start: "Our career", maxlength: 24 }),
        field("n-host", "Your name", { start: V.name, maxlength: 24 }),
        h("div", { class: "two" }, field("n-first", "First season", { tag: "select", start: "2016", kids: options(years) }),
          field("n-last", "Last season", { tag: "select", start: "2026", kids: options(years) })),
        field("n-contracts", "Contracts", { tag: "select", start: "real",
          kids: options([["real", "Teams make offers and can drop you"], ["free", "Pick any team every year"]]) }),
        field("n-stand", "Cars for 2016 to 2024", { tag: "select", start: "pace",
          kids: options([["pace", "Fast teams get the game's fast cars"], ["name", "Every team keeps the car with its name"]]) }, "The game only has 2025 and 2026 cars. You can change this later."),
        h("div", {}, button("Start career", () => run("new", { name: read("n-name", "Our career"), host: read("n-host", V.name),
          first: +read("n-first", 2016), last: +read("n-last", 2026), contracts: read("n-contracts", "real"), stand_ins: read("n-stand", "pace") }), "main"))),
      h("section", { class: "panel stack" }, h("h2", {}, V.invited ? "Join with another code" : "Join your friend"),
        p("Your friend sends you a code. They need to have F1 Co-op open when you join.", "soft"),
        field("j-name", "Your name", { start: V.name, maxlength: 24 }),
        field("j-code", "Invite code", { tag: "textarea", rows: 2, spellcheck: "false" }),
        h("div", {}, button("Join career", () => run("join", { code: read("j-code"), name: read("j-name", V.name) }, () => { delete ui.draft["j-code"]; }), "main")))));
}

// ------------------------------------------------------------ dialogs

function box(fill, wide) {
  const d = h("dialog", { style: wide ? "width:min(760px,94vw)" : null });
  d.append(fill(d));
  d.addEventListener("close", () => d.remove());
  document.body.append(d);
  d.showModal();
  return d;
}
function confirmBox(title, text, yes, action) {
  box((d) => h("div", { class: "stack" }, h("h2", {}, title), p(text), h("div", { class: "row" },
    h("button", { type: "button", class: "main", onclick: () => { d.close(); action(); } }, yes),
    h("button", { type: "button", onclick: () => d.close() }, "Cancel"))));
}
function backupBox(c) {
  box((d) => h("div", { class: "stack" }, h("h2", {}, "Continue from a backup"),
    p("F1 Co-op makes one after every session. Continuing from one creates a new save and a new invite code; the current save stays on the disk."),
    h("ul", { class: "rows" }, c.backups.map((b) => {
      const m = /^(?:kept\d+-)?(\d+)-(\d+)-r(\d+)/.exec(b.file);
      return h("li", {}, h("span", {}, m ? `${m[2]}, round ${+m[3]}, after ${plural(+m[1], "session")}` : b.file,
        h("span", { class: "soft", style: "display:block" }, new Date(b.at * 1000).toLocaleString("en-GB"))),
        h("button", { type: "button", onclick: () => { d.close(); run("restore_file", { id: c.id, file: b.file }); } }, "Continue from here"));
    })), h("div", {}, h("button", { type: "button", onclick: () => d.close() }, "Close"))), true);
}
function typeBox() {
  // Everyone in expected order first; the player moves them into the real order.
  const race = ["race", "sprint"].includes(S.sessions[S.index]);
  const order = S.grid.flatMap((t) => t.drivers).map((d) => ({ driver: d.id, name: d.name, number: d.number, status: "finished" }));
  let fastest = "";
  const at = C.at, list = h("ol", { class: "order" });
  const number = () => order.forEach((r, i) => {
    r.num.textContent = r.input.value = i + 1;
    r.up.disabled = i === 0;
    r.down.disabled = i === order.length - 1;
  });
  // Only the moved row changes place, so a click on another button isn't lost.
  const move = (r, to) => {
    const active = document.activeElement;
    order.splice(order.indexOf(r), 1);
    order.splice(Math.max(0, Math.min(order.length, to)), 0, r);
    r.li.remove();
    list.insertBefore(r.li, list.children[order.indexOf(r)] || null);
    number();
    if (r.li.contains(active)) (active.disabled ? r.input : active).focus();
  };
  for (const r of order) {
    r.num = h("span", { class: "num" });
    r.input = h("input", { "aria-label": `${r.name}, position`, style: "width:56px;padding:4px 6px", inputmode: "numeric",
      onchange: () => { const to = parseInt(r.input.value, 10); if (to >= 1) move(r, to - 1); else number(); } });
    r.up = h("button", { type: "button", "aria-label": `Move ${r.name} up`, onclick: () => move(r, order.indexOf(r) - 1) }, "▲");
    r.down = h("button", { type: "button", "aria-label": `Move ${r.name} down`, onclick: () => move(r, order.indexOf(r) + 1) }, "▼");
    r.li = h("li", { class: r.driver === "host" || r.driver === "guest" ? r.driver : "" }, r.num, h("span", {}, r.name),
      race ? h("select", { "aria-label": `${r.name}, status`, onchange: (e) => { r.status = e.target.value; } }, options(Object.entries(OUT))) : h("span"),
      h("span", { class: "row", style: "gap:4px;flex-wrap:nowrap" }, r.input, r.up, r.down));
    list.append(r.li);
  }
  number();
  let sending = false;
  const cancel = h("button", { type: "button", onclick: () => d.close() }, "Cancel");
  const d = box((d) => h("div", { class: "stack" }, h("h2", {}, `Type in the result of ${session()}`),
    p("Put everyone in finishing order. Type a new position, or use the arrows.", "soft"), list,
    race && h("label", {}, "Fastest lap", h("select", { onchange: (e) => { fastest = e.target.value; } },
      options([["", "Not known"], ...order.map((r) => [r.driver, r.name])]))),
    h("div", { class: "row" }, h("button", { type: "button", class: "main", onclick: async () => {
      if (ui.busy) return;
      sending = cancel.disabled = true; // it's on its way, so there is nothing to cancel
      delete d.dataset.at; // it stays open until the result has arrived, so nothing has to be typed twice
      await run("typed_result", { at, rows: order.map((r) => ({ driver: r.driver, status: r.status, fastest: r.driver === fastest })) }, () => d.close());
      sending = cancel.disabled = false;
      if (d.open && C && same(C.at, at)) d.dataset.at = JSON.stringify(at);
      else d.close();
    } }, "Send result"), cancel)), true);
  d.addEventListener("cancel", (e) => { if (sending) e.preventDefault(); });
  d.dataset.at = JSON.stringify(at);
}

// ------------------------------------------------------------ race weekend

const pages = { race, car, contracts, standings, season, settings };
const names = () => Object.fromEntries(S.grid.flatMap((t) => t.drivers).map((d) => [d.id, d.name]));

function race() {
  return h("div", { class: "race" },
    h("div", { class: "stack wide" }, board(), C.error && !C.connected && p(C.error),
      S.phase === "winter" ? winter() : S.phase === "finished" ? theEnd() :
        [C.role === "host" && !C.online[S.friend] && invite(), S.choose_seats && seats(), circuit(), checks(), liveBox(), results()], latest()),
    h("aside", { class: "stack wide" }, h("section", { class: "stack" }, h("h2", {}, "Drivers"), S.drivers.length ? driverTable(true) : p("No results yet this season.", "soft")),
      S.news.length > 0 && h("section", { class: "stack" }, h("h2", {}, "News"), S.news.slice(0, 5).map((n) => p(n.text, "soft")))));
}
function board() {
  const slot = (left, side) => h("div", { class: "slot" }, left, side);
  if (S.phase !== "weekend") {
    const y = S.years[S.years.length - 1];
    return h("div", { class: "board" },
      slot(h("div", { class: "big" }, y.champion.length ? y.champion.join(" and ") : "No champion"), h("div", { class: "side mid" }, `${y.year} champion`)),
      ["host", "guest"].map((w) => slot(h("div", { class: "mid " + w }, S.players[w]),
        h("div", { class: "side" }, h("div", { class: "mid" }, y.players[w].place ? `P${y.players[w].place}` : ""), h("div", { class: "dim" }, `${y.players[w].points} points for ${y.players[w].team}`)))));
  }
  return h("div", { class: "board" },
    slot(h("div", { class: "big" }, S.event), h("div", { class: "side" }, h("div", { class: "mid" }, kindName(S.sessions[S.index])),
      h("div", { class: "dim" }, S.substitute === null ? S.venue : track(S.substitute)))),
    ["host", "guest"].map((w) => slot(h("div", { class: "mid " + w }, `${S.players[w]} ${S.seats[w].number}`),
      h("div", { class: "side" }, h("div", { class: "mid" }, S.seats[w].team_name), h("div", { class: "dim" }, `${S.cars === "game" && S.seats[w].car !== S.seats[w].team_name ? `Drives ${carOf(w)}. ` : ""}Team goal P${S.seats[w].goal}`)))));
}
function seats() {
  return h("section", { class: "panel stack" }, h("h2", {}, "Choose your seat"),
    p("Take the same team or race each other. You replace the driver you pick. This closes after the first session.", "soft"),
    h("div", { class: "scroll" }, h("table", {}, h("tbody", {}, S.grid.map((t) => h("tr", {},
      h("td", {}, h("strong", {}, t.name), h("div", { class: "soft" }, t.gap ? `${t.gap.toFixed(2)}% off the fastest car` : "Fastest car")),
      t.drivers.map((d) => h("td", {}, d.me ? h("strong", { class: S.me }, `${d.name} (you)`) : d.friend ? h("strong", { class: S.friend }, d.name)
        : button(d.name, () => run("seat", { team: t.id, slot: d.slot }))))))))));
}
function circuit() {
  if (S.track !== null && !S.layout_note) return null;
  if (S.track !== null) return p(`F1 25 has today's ${S.venue}. The ${S.year} layout was a little different.`, "soft");
  if (S.index > 0) return null;
  if (S.substitute !== null) return h("div", { class: "row" }, p(`${S.event} is at ${track(S.substitute)} this time.`),
    button("Change", () => run("substitute", { track: null }), "plain"));
  const pick = read("c-track", String(S.stand_in));
  return h("section", { class: "panel stack" }, h("h2", {}, `F1 25 doesn't have ${S.venue}`),
    p("Agree on another circuit, simulate the weekend or leave it out."),
    h("div", { class: "row" }, h("div", { style: "min-width:220px" }, field("c-track", "Drive at", { tag: "select", start: String(S.stand_in),
      kids: options(S.circuits.map((c) => [String(c.id), c.name])) })),
    h("div", { style: "align-self:end" }, button("Use this circuit", () => run("substitute", { track: +pick2() }), "main"))),
    S.addon_circuit && S.cars === "swofty" && h("div", { class: "row" }, p(`Or drive the real one: the Swofty add-on "${S.addon_circuit[1]}", installed on both PCs.`, "soft"),
      button("We have that add-on", () => run("substitute", { track: -1 }), "plain")));
  function pick2() { return read("c-track", pick); }
}
function checks() {
  const pc = V.pc, friend = C.status[S.friend] || {}, on = C.connected && C.online[S.friend], name = S.players[S.friend];
  const item = (ok, text, note, action) => h("li", {}, h("span", { class: "mark " + (ok ? "ok" : "bad"), "aria-label": ok ? "Ready" : "Not ready" }, ok ? "✓" : "!"),
    h("div", {}, text, note && h("div", { class: "soft" }, note)), action || h("span"));
  const list = [];
  list.push(item(on, on ? `${name} is connected` : `${name} isn't connected`,
    on ? (C.way === "relay" ? "Through a public server that can't read your career. Changes take a moment longer." : null) : "They open F1 Co-op on their PC. It connects by itself."));
  const mine = C.mine, gap = (a, b) => on && a && b && !same(a, b), swofty = S.cars === "swofty", other_ = C.versions[S.friend];
  if (other_ && !on) list.push(item(false, `${name} has F1 Co-op ${other_}, and you have ${V.version}`, "You need the same version. Whoever has the newer one sends it to the other.",
    V.can_zip && button("Make the zip for my friend", () => run("make_zip"))));
  if (C.lobby) list.push(item(!C.lobby.problems.length, C.lobby.problems.length ? (C.lobby.where === "lobby" ? "The lobby isn't right yet" : "This session doesn't fit the career") : C.lobby.where === "lobby" ? "The lobby is right so far" : "The game is in the right session",
    [...C.lobby.problems, ...C.lobby.hints].map((t) => p(t))));
  if (gap(mine.build, friend.build) && mine.build[0] === friend.build[0]) list.push(item(false, "You have different versions of F1 25",
    "Let Steam or the EA app update it on both PCs."));
  if (swofty && !S.pack.stock) {
    list.push(item(S.pack.ready, S.pack.ready ? `The ${S.year} cars are installed here` : `The ${S.year} cars aren't installed here`,
      S.pack.ready ? null : `Get "${S.pack.base.name}" and "${S.pack.looks.name}" in Swofty Launcher.`));
    if (on) list.push(item(friend.pack, friend.pack ? `${name} has the ${S.year} cars` : `${name} doesn't have the ${S.year} cars yet`));
  }
  const now = C.content, here = now.mine;
  if (here && !now.profile.modded && here.game.state === "changed") list.push(item(false, `Your F1 25 has ${odd(here.game)}`,
    "Before you go online, close the game. " + (here.game.extras ? "Move extra files out of its folder. " : "") + (here.game.count > here.game.extras ? "For changed files, verify the game's files in Steam. " : "") + "The Car upgrades page shows which ones.", again()));
  if (here && now.profile.modded) for (const t of here.troubles) list.push(item(false, t));
  for (const d of now.differs) if (!d.told) list.push(item(false, d.text, d.note));
  const heard = C.heard, ready = heard || (pc.telemetry && !C.listener_error);
  list.push(item(ready, heard ? "Receiving data from the game" : C.listener_error ? "F1 Co-op can't receive the game's data" : ready ? "Telemetry is on" : "Telemetry is off",
    C.listener_error || (C.rivals.length && !heard ? `${C.rivals.join(" and ")} also waits for the game's data on this port, and only one program gets it. Close it if results don't come in.` : null) || (ready ? null : pc.telemetry_locked || (pc.telemetry_known ? (pc.running ? (pc.telemetry_next ? "Close F1 25 once, and F1 Co-op turns it on." : "Close F1 25, then choose Turn on telemetry.") : "Without it you have to type in results.") : "F1 25's settings weren't found on this PC. Start the game once.")),
    !ready && !C.listener_error && pc.telemetry_known && button("Turn on telemetry", () => run("telemetry_on"))));
  const up = S.upgrades;
  const open = button("Open", () => { ui.page = "car"; draw(); }, "plain");
  if (swofty && up.wanted) {
    const done = up.installed === up.wanted;
    list.push(item(done && !C.rebuilt, !done ? "This round's upgrades aren't in Swofty Launcher yet" : C.rebuilt ? "F1 25 was updated since you added the upgrades" : "This round's upgrades are in Swofty Launcher",
      done && C.rebuilt ? "Put them on again, and check in the game that they still work." : null, open));
    if (on && done && friend.upgrades !== up.wanted) list.push(item(false, `${name} doesn't have the same upgrades`, "Both of you need this round's upgrades.", open));
  }
  list.push(item(pc.running, pc.running ? "F1 25 is running" : "F1 25 isn't running",
    on && friend.running ? `${name} has it running` : null, !pc.running && button(swofty ? "Open Swofty Launcher" : "Start F1 25", () => run("start_game"))));
  return h("section", { class: "stack" }, h("h2", {}, "Before you start"), h("ul", { class: "checks" }, list), !swofty && level(), setup());
}
const odd = (g) => [g.count - g.extras && plural(g.count - g.extras, "changed file"), g.extras && plural(g.extras, "extra file")].filter(Boolean).join(" and ");
const again = () => button(C.content.checking ? "Checking" : "Check again", () => run("check_content"), "plain", { disabled: ui.busy || C.content.checking });
// What this round needs, and what this PC has. Everything here is only read, never changed.
function installed() {
  const { mine, profile: need, differs } = C.content, name = S.players[S.friend], on = C.connected && C.online[S.friend];
  const line = (a, b) => h("tr", {}, h("td", {}, a), h("td", {}, b));
  const theirs = C.status[S.friend] || {}, their = theirs.content, later = "Not checked yet, because F1 25 is running";
  const state = !mine ? (C.content.checking ? "Being checked" : V.pc.running ? later : "Not checked yet") : { stock: "Unchanged, the same as Steam's own list", changed: `Has ${odd(mine.game)}`, unknown: "Can't be checked. F1 Co-op needs Steam's file list for that" }[mine.game.state];
  const files = mine ? [["Changed", mine.game.changed], ["Extra", mine.game.extra], ["Missing", mine.game.missing]].filter(([, l]) => l.length).map(([t, l]) => `${t}: ${l.join(", ")}`) : [];
  const builds = C.mine.build && theirs.build && C.mine.build[0] === theirs.build[0] && !same(C.mine.build, theirs.build);
  const friend = !on ? "Offline, so not compared" : !their ? (theirs.running ? later : "Not checked yet") : !mine ? "Not compared yet"
    : differs.length || builds ? [builds && p("Has another version of F1 25"), differs.map((d) => p(d.text))]
      : !need.modded && their.game.state !== "stock" ? "F1 25 can't be checked there. Nothing else differs" : "Nothing that gets in the way";
  const addons = mine ? Object.entries(mine.addons) : [];
  return h("section", { class: "stack" }, h("h2", {}, "What is installed"),
    h("div", { class: "scroll" }, h("table", {}, h("tbody", {},
      line("This round needs", need.needs.length ? need.needs.map((n) => n.name).join(", ") : `Only F1 25 with its ${need.cars} cars, unchanged`),
      line("F1 25 on this PC", h("span", {}, state, files.map((t) => h("span", { class: "soft", style: "display:block" }, t)))),
      line(name, friend)))),
    addons.length > 0 && h("details", {}, h("summary", {}, `Add-ons for Swofty Launcher: ${addons.length}`), h("div", { class: "scroll" }, h("table", {}, h("tbody", {}, addons.map(([id, a]) => line(a.name || id,
      a.broken ? "Damaged" : [a.version, a.on ? "on" : "off", a.gameplay ? "has to match" : "only looks", a.licence || "no licence given"].join(", "))))))),
    h("div", { class: "row" }, again(), p("F1 Co-op only looks. Add-ons come from their own makers, so each of you installs them yourself.", "soft")));
}
// The running order with that year's drivers, also in a small window that stays above the game.
function liveBox() {
  const float = "documentPictureInPicture" in window;
  return h("section", { class: "stack" }, h("h2", {}, "Live board"),
    p(`While you drive, this shows who is where with the real ${S.year} drivers. The game itself keeps its own names on screen.`, "soft"),
    float && h("div", { class: "row" }, button(ui.float ? "Close the small board" : "Keep it on top of the game", floatBoard, ui.float ? "" : "main"),
      p("Set F1 25 to windowed fullscreen for this. Its own list can go off in the on-screen display settings.", "soft")),
    h("div", { id: "live" }, liveTable(false)));
}
function liveTable(small) {
  const b = ui.live;
  if (!b) return p("Waiting for the game. It fills in when you're on track.", "soft");
  const first = b.cars[0], behind = (c) => c.out ? "Out" : c.pit ? "Pit" : !b.race ? lap(c.last_ms) : c === first ? `Lap ${Math.min(b.lap, b.laps || b.lap)}${b.laps ? `/${b.laps}` : ""}`
    : c.down ? `+${plural(c.down, "lap")}` : c.gap_ms ? `+${(c.gap_ms / 1000).toFixed(1)}` : "";
  return h("table", {}, !small && h("thead", {}, h("tr", {}, h("th", {}, "Pos"), h("th", {}, "Driver"), h("th", {}, "Team"), h("th", {}, "Name in the game"), h("th", { class: "r" }, b.race ? "Gap" : "Last lap"))),
    h("tbody", {}, b.cars.map((c) => h("tr", { class: c.driver === "host" || c.driver === "guest" ? c.driver : "" }, h("td", { class: "pos" }, c.position),
      h("td", {}, small && c.name.includes(" ") ? c.name.slice(c.name.indexOf(" ") + 1) : c.name), !small && [h("td", {}, c.team), h("td", { class: "soft" }, c.shown)], h("td", { class: "r" }, behind(c))))));
}
function drawLive() {
  if ($("live")) $("live").replaceChildren(liveTable(false));
  if (ui.float) ui.float.document.body.replaceChildren(liveTable(true));
}
async function floatBoard() {
  if (ui.float) { ui.float.close(); return; }
  try {
    const w = await documentPictureInPicture.requestWindow({ width: 280, height: 700 });
    w.document.head.append(h("link", { rel: "stylesheet", href: location.origin + "/style.css" }));
    w.document.body.className = "float";
    w.addEventListener("pagehide", () => { ui.float = null; draw(); });
    ui.float = w;
  } catch { toast("This browser can't keep a window on top. Open F1 Co-op in Edge or Chrome", "error"); }
  draw();
  drawLive();
}
async function watchLive() {
  for (;;) {
    try {
      const reply = await fetch("/api/live", { headers: { "X-Coop": TOKEN } });
      if (!reply.ok) throw new Error("not allowed");
      const next = (await reply.json()).board || null;
      if (!same(next, ui.live)) { ui.live = next; drawLive(); }
    } catch {
      if (ui.live) { ui.live = null; drawLive(); } // old positions would look live
      await new Promise((r) => setTimeout(r, 1500));
    }
  }
}
function level() {
  const usual = read("r-ai", S.ai.usual === null ? "" : String(S.ai.usual)), shift = S.ai.level - S.ai.usual;
  const ups = S.stand_ins === "pace" ? "Upgrades lower it, until they bring you a faster car in the game. Then it goes up again." : "Upgrades lower it as they arrive.";
  return h("details", { open: S.ai.level !== null }, h("summary", {}, S.ai.level === null ? "AI level that fits your upgrades (optional)" : `AI level for this round: ${S.ai.level}`), h("div", { class: "stack" },
    p("You set the AI level in the game, as always. This only works out a number for you.", "soft"), S.ai.level !== null && p(`Set the AI level to ${S.ai.level} for this round.`),
    S.ai.level !== null && p(shift ? `That is ${Math.abs(shift)} ${shift < 0 ? "below" : "above"} your usual level, because your ${S.seats.host.team === S.seats.guest.team ? "car is" : "cars together are"} ${shift < 0 ? "better" : "worse"} against the field than the ones you drive in the game. ${ups} It's an estimate.`
      : `${ups} It's an estimate.`, "soft"),
    h("div", { class: "row", style: "align-items:end" }, h("div", { style: "width:190px" }, field("r-ai", "Your usual AI level", { type: "number", min: "0", max: "110", start: S.ai.usual === null ? "" : String(S.ai.usual) })),
      button(S.ai.usual === null ? "Work out the level" : "Change", () => run("ai", { level: usual === "" ? null : +usual }, () => { delete ui.draft["r-ai"]; }), S.ai.usual === null ? "main" : ""))));
}
function setup() {
  const left = S.sessions.slice(S.index).map(kindName).join(", then ").toLowerCase();
  const steps = S.cars === "game" ? [
    `One of you opens a private multiplayer lobby in F1 25 with the ${S.car_year} cars and invites the other.`,
    "Fill the other seats with AI drivers and use realistic car performance, not equal.",
  ] : [
    S.pack.stock ? "In Swofty Launcher, both turn on F1 Co-op upgrades." : `In Swofty Launcher, both turn on "${S.pack.base.name}" and its real liveries.`,
    "Meet in a race room in the launcher. One of you needs its paid Supporter access for that.",
  ];
  if (S.cars === "game" && S.car_year !== S.year) steps.push(`The ${S.car_year} cars stand in for ${S.year}, ${S.stand_ins === "pace" ? "by pace: the fastest team of the year gets the game's fastest car" : "by name"}. ${heirs()}`);
  if (S.cars === "game") steps.push(`The game shows its own driver names. F1 Co-op goes by the team, so points and tables have the real ${S.year} drivers. The live board shows them while you drive.`);
  steps.push(`Circuit: ${S.substitute === null ? S.venue : track(S.substitute)}. Sessions: ${left}.`,
    ["host", "guest"].map((w) => `${S.players[w]} takes ${S.cars === "game" ? carOf(w) : "the " + S.seats[w].team_name}, for ${S.seats[w].instead_of}${S.cars === "game" && S.seats[w].car !== S.seats[w].team_name ? `'s ${S.seats[w].team_name} seat` : ""}.`).join(" "),
    "Drive to the flag and wait for the results screen. The result comes in here on its own.");
  return h("details", { open: S.events === 0 }, h("summary", {}, "How to set up the session in the game"),
    h("ol", { style: "list-style:decimal;padding-left:22px", class: "stack" }, steps.map((s) => h("li", {}, s))));
}
const carOf = (w) => (/^[AE]/.test(S.seats[w].car) ? "an " : "a ") + S.seats[w].car;
const heirs = () => S.grid.filter((t) => t.car !== t.name).map((t) => `${t.car} is ${t.name}`).join(", ") + ".";
const quickest = (rows) => rows.filter((r) => r.best_ms > 0).sort((a, b) => a.best_ms - b.best_ms)[0]?.driver;
function rowsTable(rows, against, typed) {
  const fast = quickest(rows), fast_ = against && quickest(against);
  const who = names(), other_ = against && Object.fromEntries(against.map((r) => [r.driver, r]));
  return h("div", { class: "scroll" }, h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, "Pos"), h("th", {}, "Driver"),
    against && h("th", {}, S.players[S.friend]), h("th", {}, "Result"), h("th", { class: "r" }, "Best lap"))), h("tbody", {}, rows.map((r) => {
    const o = other_ && other_[r.driver], differs = o && (o.position !== r.position || o.status !== r.status || (!typed && (o.laps !== r.laps || o.penalty_s !== r.penalty_s))
      || (fast !== fast_ && [fast, fast_].includes(r.driver)));
    return h("tr", { class: (r.driver === "host" || r.driver === "guest" ? r.driver : "") + (differs ? " differs" : "") },
      h("td", { class: "pos" }, r.position), h("td", {}, who[r.driver] || r.driver), against && h("td", {}, o ? `P${o.position}${o.status !== r.status ? `, ${OUT[o.status].toLowerCase()}` : ""}${fast !== fast_ && fast_ === r.driver ? ", fastest lap" : ""}` : ""),
      h("td", {}, OUT[r.status] + (r.penalty_s ? `, +${r.penalty_s}s` : "")), h("td", { class: "r" }, lap(r.best_ms) || (fast === r.driver ? "Fastest" : "")));
  }))));
}
function results() {
  const mine = S.reports[S.me], theirs = S.reports[S.friend], name = S.players[S.friend], what = session();
  const useTheirs = theirs && button(`Use ${name}'s result`, () => run("accept", { uid: theirs.uid }), "main");
  const body = [];
  for (const g of C.held) body.push(h("div", { class: "panel stack" }, h("h3", {}, `Your PC recorded a ${g.kind.replace("_", " ")}`),
    g.problem ? p(`It doesn't fit this session: ${g.problem}.`) : [p("Check this before it counts:"), h("ul", {}, g.notes.map((n) => h("li", {}, n))), rowsTable(g.rows)],
    h("div", { class: "row" }, !g.problem && button("Count this result", () => run("send_result", { uid: g.uid }), "main"),
      button("Ignore it", () => run("drop_result", { uid: g.uid })))));
  if (mine && theirs) body.push(p(`Your PCs recorded different results for ${what}. The differences are marked. Agree on one: either of you can use the other's.`),
    rowsTable(mine.rows, theirs.rows, mine.source === "typed" || theirs.source === "typed"), h("div", { class: "row" }, useTheirs));
  else if (theirs) body.push(p(`${name} sent ${theirs.source === "typed" ? "a typed result" : "the result from the game"}. If yours arrives and matches, it counts by itself.`),
    theirs.notes.map((n) => p(n, "soft")), rowsTable(theirs.rows), h("div", { class: "row" }, useTheirs));
  else if (mine) body.push(p(`Your result is in. It counts once ${name}'s PC reports the same, or ${name} accepts yours.`), rowsTable(mine.rows));
  else if (!C.held.length) body.push(p(`Finish ${what} in the game and it counts by itself.`));
  body.push(h("div", { class: "row" }, button("Type in the result", typeBox),
    button(`Simulate ${what}`, () => run("simulate")), S.index === 0 && button("Leave out this weekend", () => run("skip")),
    button("Restart from the lobby", () => run("restart", { how: "lobby" }))));
  return h("section", { class: "stack" }, h("h2", {}, "Result"), body);
}
function latest() {
  if (!S.latest) return null;
  const l = S.latest, how = { simulated: "simulated", typed: "typed in", game: "from the game" }[l.source];
  return h("div", { class: "row" }, p(l.source === "skipped" ? `Last: ${l.year} round ${l.round}, left out.` : `Last counted: ${l.year} round ${l.round}, ${kindName(l.session).toLowerCase()}, ${l.session.includes("qualifying") ? l.winner + " fastest" : "won by " + l.winner} (${how}).`, "soft"),
    S.can_undo && button("Take it back", () => confirmBox("Take back the last session?",
      "Upgrades you ordered and contracts you talked about or signed since then are taken back too, for both of you. Your friend has to agree.", "Take it back", () => run("undo")), "plain"));
}
function winter() {
  const m = S.market;
  return h("section", { class: "panel stack" }, h("h2", {}, `On to ${S.year + 1}`),
    ["host", "guest"].map((w) => p(m.signed[w] ? `${S.players[w]} drives for ${m.signed[w].name}.` : m.ready[w] ? `${S.players[w]}'s contract continues.` : `${S.players[w]} still needs a contract.`)),
    h("div", { class: "row" }, !m.ready[S.me] && button("Open contracts", () => { ui.page = "contracts"; draw(); }, "main"),
      m.ready.host && m.ready.guest && button(`Start ${S.year + 1}`, () => run("begin"), "main")));
}
function theEnd() {
  return h("section", { class: "panel stack" }, h("h2", {}, "That was the whole career"), p("Every season is on the Season page. Close this career to start another."));
}

// ------------------------------------------------------------ car upgrades

function car() {
  const mates = S.seats.host.team === S.seats.guest.team, widest = Math.max(...S.grid.map((t) => t.gap), 0.01);
  return h("div", { class: "stack wide" }, h("div", { class: "two" },
    h("div", { class: "stack wide" }, garage(S.me, true, mates), !mates && garage(S.friend, false)),
    h("section", { class: "stack" }, h("h2", {}, "Every car this round"), p("Gap to the fastest car per lap: how the real season went, plus your own upgrades.", "soft"),
      h("table", {}, h("tbody", {}, S.grid.map((t) => {
        const who = ["host", "guest"].filter((w) => S.seats[w].team === t.id);
        return h("tr", {}, h("td", { style: "width:44%" }, h("strong", { class: who.length === 1 ? who[0] : "" }, t.name), h("div", { class: "soft" }, t.chassis)),
          h("td", { style: "width:36%" }, h("div", { class: "meter" }, h("i", { class: who.length === 2 ? "both" : who[0] || "", style: `width:${Math.max(1, 100 * t.gap / widest)}%` }))),
          h("td", { class: "r" }, t.gap ? `+${t.gap.toFixed(2)}%` : "Fastest"));
      }))))), onCars(), installed());
}
function garage(who, mine, shared) {
  const g = S.garage[who];
  const open = mine && S.phase === "weekend";
  return h("section", { class: "panel stack" }, h("div", { class: "row", style: "justify-content:space-between" }, h("h2", { class: who }, S.seats[who].team_name),
    h("strong", { class: "num" }, `${g.points} resource points`)),
  shared && p(`You share these with ${S.players[S.friend]}.`, "soft"),
  p(`Your work is worth ${g.gain.toFixed(2)}% per lap${g.carry ? `, ${g.carry.toFixed(2)}% of it from last year` : ""}.`, "soft"),
  h("ul", { class: "rows" }, g.parts.map((x) => {
    const coming = g.queue.filter((q) => q.dept === x.id), full = x.cost === null, late = S.round + x.rounds > S.rounds;
    return h("li", {}, h("div", { class: "stack", style: "gap:5px" }, h("h3", {}, x.name),
      h("div", { class: "pips", role: "img", "aria-label": `Level ${x.level} of ${x.max}${coming.length ? `, ${coming.length} being built` : ""}` },
        Array.from({ length: x.max }, (_, i) => h("i", { class: i < x.level ? "on" : i < x.level + coming.length ? "coming" : "" }))),
      h("span", { class: "soft" }, coming.length ? `Arrives in round ${coming.map((q) => q.due).join(", ")}` : x.gain ? `${x.gain.toFixed(2)}% a lap per level` : "Fewer breakdowns when you simulate")),
    mine && button(full ? "Complete" : late ? "Too late this year" : `Build for ${x.cost}`, () => run("upgrade", { dept: x.id }), "",
      { disabled: ui.busy || !open || full || late || g.points < x.cost || g.queue.length >= 3 }));
  })), p("Orders take one to three rounds. About one in eight fails and returns half its points.", "soft"));
}
// Which of the game's own cars plays which team of the year.
function standIns() {
  const by = S.stand_ins, other_ = by === "pace" ? "name" : "pace", open = S.phase !== "weekend" || S.index === 0;
  return h("div", { class: "panel stack" }, h("h3", {}, by === "pace" ? "Fast teams get the game's fast cars" : "Every team keeps the car with its name"),
    p(by === "pace" ? `On track the order follows ${S.year}, but the liveries are other teams'. When your upgrades take your team past another one, you get the faster car from the next round. How fast the game's cars are compared with each other is an estimate.`
      : `The liveries look familiar, but the order on track is the game's own, not the one of ${S.year}. Your upgrades only count through the AI level.`, "soft"),
    h("div", { class: "scroll" }, h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, `${S.year} team`), h("th", {}, `Car in the game (${S.car_year})`))),
      h("tbody", {}, S.grid.map((t) => h("tr", { class: S.seats[S.me].team === t.id ? S.me : S.seats[S.friend].team === t.id ? S.friend : "" }, h("td", {}, t.name), h("td", {}, t.car)))))),
    h("div", { class: "row" }, button(other_ === "pace" ? "Give fast teams the fast cars" : "Go by team name instead", () => run("stand_ins", { by: other_ }), "", { disabled: ui.busy || !open }),
      p(open ? "Your friend has to agree." : "You can change this before the next weekend.", "soft")));
}
function onCars() {
  const up = S.upgrades;
  const choice = h("div", { class: "stack" },
    h("label", { class: "tick" }, h("input", { type: "radio", name: "cars", id: "u-game", checked: S.cars === "game", onchange: () => run("cars", { cars: "game" }) }),
      h("span", {}, "The game's own cars", h("span", { class: "soft", style: "display:block" }, S.stand_ins === "pace" ? "Free, together in a private lobby. Your upgrades can bring you a faster car, and count through the AI level on the Race weekend page." : "Free, together in a private lobby. Your upgrades count through the AI level on the Race weekend page."))),
    h("label", { class: "tick" }, h("input", { type: "radio", name: "cars", id: "u-swofty", checked: S.cars === "swofty", onchange: () => run("cars", { cars: "swofty" }) }),
      h("span", {}, S.pack.stock ? "Upgrades built into the cars, with Swofty Launcher" : `The real ${S.year} cars, with Swofty Launcher`,
        h("span", { class: "soft", style: "display:block" }, "Runs without EA's anti-cheat, which EA's terms don't cover. Racing together this way needs Swofty's paid Supporter access."))));
  const title = h("h2", {}, "Cars in the game");
  if (S.cars === "game") return h("section", { class: "stack" }, title, choice, S.stand_ins && standIns(),
    up.installed && h("div", { class: "row" }, p("Your upgrades are still in Swofty Launcher.", "soft"), button("Take them out", () => run("upgrades_off"))));
  if (!up.wanted) return h("section", { class: "stack" }, title, choice, p(`Your upgrades can't be put on the ${S.year} cars yet. They count in simulated sessions, team goals and offers.`));
  const done = up.installed === up.wanted;
  return h("section", { class: "stack" }, title, choice,
    p("Development becomes small weight differences on the cars. The lap time per kilogram is an estimate. Both of you do this each round, before you meet."),
    h("details", {}, h("summary", {}, "Weights this round"), h("table", {}, h("tbody", {}, S.grid.map((t) => h("tr", {}, h("td", {}, t.name),
      h("td", { class: "r" }, up.weights[t.id] ? `+${up.weights[t.id]} kg` : "Game's own weight")))))),
    h("div", { class: "row" }, button(done ? "Put them on again" : "Put upgrades on the cars", () => run("upgrades_on"), done ? "" : "main", { disabled: ui.busy || !V.pc.swofty || S.phase !== "weekend" }),
      up.installed && button("Take them out", () => run("upgrades_off")),
      p(!V.pc.swofty ? "Swofty Launcher isn't installed here." : done ? "They're in Swofty Launcher. Start the game there." : V.pc.running ? "Close F1 25 first." : "", "soft")));
}

// ------------------------------------------------------------ contracts

function contracts() {
  const m = S.market;
  const card = (w) => { const d = S.driver[w], r = d.record; return h("section", { class: "panel stack" }, h("h2", { class: w }, S.players[w]),
    p(d.deal.dropped ? `${S.seats[w].team_name} ended the contract` : `${S.seats[w].team_name} until ${d.deal.until}, ${money(d.deal.salary)} a year`),
    d.average !== null && p(`${Math.abs(d.average) < 0.05 ? "Exactly on the team's goal" : `${Math.abs(d.average).toFixed(1)} places ${d.average > 0 ? "better" : "worse"} than the team's goal`} on average this season`),
    d.at_risk && S.phase === "weekend" && p(`${S.seats[w].team_name} will drop ${S.players[w]} after the last race if it stays more than 2 places worse.`),
    h("div", {}, `Reputation ${Math.round(d.acclaim)} of 100`, h("div", { class: "meter" }, h("i", { class: w, style: `width:${d.acclaim}%` }))),
    p(`${money(d.money)} earned${r ? `. ${plural(r.wins, "win")}, ${plural(r.podiums, "podium")}, ${plural(r.titles, "title")} from ${plural(r.starts, "start")}` : ""}`, "soft"),
    m && m.signed[w] && p(`Signed for ${m.year}: ${m.signed[w].name} until ${m.signed[w].until}, ${money(m.signed[w].salary)} a year`)); };
  const out = [h("div", { class: "two" }, card(S.me), card(S.friend))];
  if (!m) out.push(p(S.phase === "finished" ? "The career is over." : `${S.year} is the last season of this career.`));
  else if (!m.open) out.push(p(`Talks for ${m.year} open at round ${m.opens}. Beat your team goal until then: it raises your reputation, and better teams will call.`));
  else if (!m.signed[S.me]) out.push(offers(m));
  return h("div", { class: "stack wide" }, out);
}
function offers(m) {
  const free = S.options.contracts === "free";
  return h("section", { class: "stack" }, h("h2", {}, `Your offers for ${m.year}`),
    S.driver[S.me].deal.dropped && p(`${S.seats[S.me].team_name} doesn't want you back. Pick one of these teams.`),
    !free && p("Sign for 1 year to choose again next season. When your friend has a team for next year, that team also talks to you, unless it dropped you or your talks broke down.", "soft"),
    m.keep && p(`Your contract with ${m.keep.name} runs until ${m.keep.until}. Do nothing to stay.`),
    !m.choices.length && p("No offers right now. More teams call after the last race."),
    h("ul", { class: "rows" }, m.choices.map((c) => {
      const seat = "o-seat-" + c.team, years = "o-years-" + c.team, ask = "o-ask-" + c.team, first = c.seats[0];
      const more = Math.max(c.salary * 1.1, c.salary + 0.1).toFixed(1);
      return h("li", {}, h("div", { style: "flex:1 1 230px" }, h("h3", {}, c.name), p(`${m.year} car: ${c.rank === 1 ? "fastest" : `number ${c.rank}`} on the grid`, "soft"),
        p(`${money(c.salary)} a year${c.agreed && !free ? ", agreed" : ""}${c.buyout ? `. Leaving early costs ${money(c.buyout)}` : ""}`)),
      !first ? p("No free seat", "soft") : h("div", { class: "row", style: "align-items:end" },
        h("div", { style: "width:190px" }, field(seat, "Take the seat of", { tag: "select", start: String(first.slot), kids: options(c.seats.map((s) => [String(s.slot), s.driver])) })),
        h("div", { style: "width:105px" }, field(years, "For", { tag: "select", start: "1", kids: options([["1", "1 year"], ["2", "2 years"], ["3", "3 years"]]) })),
        button("Sign", () => confirmBox(`Sign with ${c.name}?`, `${plural(+read(years, 1), "year")} at ${money(c.salary)} a year. You can't take this back.`, "Sign",
          () => run("sign", { team: c.team, slot: +read(seat, first.slot), years: +read(years, 1) })), "main"),
        !free && !c.agreed && c.patience > 0 && [h("div", { style: "width:110px" }, field(ask, "Ask for ($M)", { type: "number", step: "0.1", min: "0", start: more })),
          button("Negotiate", () => run("negotiate", { team: c.team, salary: +read(ask, more) }, () => { delete ui.draft[ask]; }), undefined, { id: "talk-" + c.team }),
          h("span", { class: "soft" }, `${plural(c.patience, "try", "tries")} left`)]));
    })));
}

// ------------------------------------------------------------ standings, season, settings

function driverTable(short) {
  return h("table", {}, !short && h("thead", {}, h("tr", {}, h("th", {}, "Pos"), h("th", {}, "Driver"), h("th", {}, "Team"), h("th", { class: "r" }, "Wins"), h("th", { class: "r" }, "Points"))),
    h("tbody", {}, S.drivers.map((d) => h("tr", { class: d.id === "host" || d.id === "guest" ? d.id : "" }, h("td", { class: "pos" }, d.level ? "1=" : d.place), h("td", {}, d.name),
      !short && [h("td", {}, (S.grid.find((t) => t.id === d.team) || {}).name || ""), h("td", { class: "r" }, d.wins)], h("td", { class: "r" }, d.points)))));
}
function standings() {
  if (!S.drivers.length) return p("The table fills up after the first session that gives points.");
  const [q, r] = [S.duel.qualifying, S.duel.race];
  return h("div", { class: "stack wide" }, h("div", { class: "two" }, h("section", { class: "stack" }, h("h2", {}, "Drivers"), driverTable(false)),
    h("div", { class: "stack wide" }, h("section", { class: "stack" }, h("h2", {}, "Teams"), h("table", {}, h("tbody", {}, S.teams.map((t) => {
      const who = ["host", "guest"].filter((w) => S.seats[w].team === t.id);
      return h("tr", { class: who.length === 1 ? who[0] : "" }, h("td", { class: "pos" }, t.level ? "1=" : t.place), h("td", {}, t.name), h("td", { class: "r" }, t.points));
    })))), h("section", { class: "stack" }, h("h2", {}, "Between the two of you"), h("table", {}, h("thead", {}, h("tr", {}, h("th"), h("th", { class: "r host" }, S.players.host), h("th", { class: "r guest" }, S.players.guest))),
      h("tbody", {}, [["Ahead in qualifying", q], ["Ahead in the race", r]].map(([t, x]) => h("tr", {}, h("td", {}, t), h("td", { class: "r" }, x[0]), h("td", { class: "r" }, x[1])))))))));
}
function season() {
  return h("div", { class: "two" }, h("section", { class: "stack" }, h("h2", {}, `${S.year} calendar`), h("table", {}, h("tbody", {}, S.calendar.map((r) =>
    h("tr", { "aria-current": r.round === S.round && S.phase === "weekend" ? "true" : null }, h("td", { class: "pos" }, r.round), h("td", {}, h("strong", {}, r.event), h("span", { class: "soft" }, ` ${r.venue}`)),
      h("td", { class: "soft" }, [r.sprint && "Sprint", r.missing && "Not in F1 25"].filter(Boolean).join(", ")),
      h("td", { class: "r" }, S.phase !== "weekend" || r.round < S.round ? "Done" : r.round === S.round ? "Now" : "")))))),
  h("div", { class: "stack wide" },
    S.years.length > 0 && h("section", { class: "stack" }, h("h2", {}, "Past seasons"), h("ul", { class: "rows" }, S.years.slice().reverse().map((y) => h("li", {}, h("div", {},
      h("h3", {}, `${y.year}: ${y.champion.join(" and ") || "no champion"}`), p(`Teams: ${y.constructor.join(" and ") || "none"}`, "soft"),
      ["host", "guest"].map((w) => p(`${S.players[w]}: ${y.players[w].place ? "P" + y.players[w].place + ", " : ""}${y.players[w].points} points, ${y.players[w].team}`, w))))))),
    h("section", { class: "stack" }, h("h2", {}, "Every session"), ui.log ? log() : h("div", {}, button("Show results", () => run("history", {}, (d) => { ui.log = d; })))),
    h("section", { class: "stack" }, h("h2", {}, "News"), S.news.length ? S.news.map((n) => p(`${n.year} round ${n.round}: ${n.text}`, "soft")) : p("Nothing yet.", "soft"))));
}
function log() {
  if (!ui.log.length) return p("No sessions have counted yet.", "soft");
  return ui.log.slice(0, 80).map((e) => h("details", {}, h("summary", {}, `${e.context.year} ${e.event}, ${e.source === "skipped" ? "left out" : kindName(e.context.session).toLowerCase()}`),
    e.source !== "skipped" && p({ simulated: "Simulated", typed: "Typed in", game: "From the game" }[e.source] + (e.notes.length ? ". " + e.notes.join(". ") : ""), "soft"),
    e.rows.length > 0 && h("table", {}, h("tbody", {}, e.rows.map((r) => h("tr", { class: r.driver in e.names ? r.driver : "" }, h("td", { class: "pos" }, r.position), h("td", {}, e.names[r.driver] || r.driver),
      h("td", {}, r.status === "finished" ? "" : OUT[r.status]), h("td", { class: "r" }, lap(r.best_ms)), h("td", { class: "r" }, r.points || "")))))));
}
function invite() {
  const copy = button("Copy code", () => navigator.clipboard.writeText(C.invite).then(() => toast("Code copied"), () => toast("Select the code and press Ctrl+C", "error")), V.can_zip ? "" : "main");
  return h("section", { class: "panel stack" }, h("h2", {}, "Invite your friend"),
    V.can_zip && p("Send your friend a zip with F1 Co-op and your invite in it. They unzip it, open F1 Co-op and choose Join career."),
    V.can_zip && h("div", {}, button("Make the zip for my friend", () => run("make_zip"), "main")),
    p(V.can_zip ? "Do they already have F1 Co-op? Then this code is enough." : "Your friend pastes this code under Join your friend."),
    h("div", { class: "code" }, C.invite), h("div", { class: "row" }, copy),
    p("Send it privately. Anyone who has the code or the zip can join your career.", "soft"),
    otherWays());
}
// For when the meeting points are down or a network blocks them.
function otherWays() {
  const on = V.settings.direct;
  return h("details", { open: on }, h("summary", {}, "Other ways to connect"), h("div", { class: "stack" },
    p("Normally you don't need this. Turn it on if your friend can't connect. Windows then asks if F1 Co-op may use the network. If the code below changes, send your friend the new one.", "soft"),
    h("div", {}, button(on ? "Back to the normal way" : "Turn on", () => run("direct", { on: !on }))),
    on && p(V.pc.vpn ? "Tailscale is on. Share this PC with your friend on Tailscale's admin page and send them the code above."
      : "In the same house, the code above is enough. Otherwise install Tailscale (free) on both PCs, share this PC with your friend there, and copy the code again.", "soft"),
    on && !C.public && h("div", { class: "row" }, p("Without Tailscale, your router may be able to let your friend in.", "soft"), button("Try my router", () => run("open_port"), "plain"))));
}
function settings() {
  const s = V.settings, pc = V.pc;
  const launch = (key, title, start, hint) => field("s-" + key, title, { start: start || "" }, hint);
  return h("div", { class: "two" }, h("div", { class: "stack wide" },
    h("section", { class: "panel stack" }, h("h2", {}, "Restart"), p(`The Restart race button${C.hotkey ? ", or Ctrl+Alt+R while you drive," : ""} asks your friend. When they agree, both PCs close F1 25 and start it again. The unfinished race doesn't count.`),
      p("Don't save in the middle of a session: the game would continue from that point.", "soft"),
      h("label", { class: "tick" }, h("input", { type: "checkbox", id: "s-auto", checked: s.auto_restart, onchange: (e) => run("settings", { auto_restart: e.target.checked }) }),
        h("span", {}, "Say yes to restarts automatically", h("span", { class: "soft", style: "display:block" }, "Your friend's button then restarts your game right away."))),
      !C.hotkey && p("Another program uses Ctrl+Alt+R, so only the button works.", "soft")),
    h("section", { class: "panel stack" }, h("h2", {}, "Results from the game"),
      !C.listener_error && p(pc.telemetry || C.heard ? "Telemetry is on. F1 Co-op reads results from the game." : pc.telemetry_known ? "Telemetry is off, so F1 Co-op can't read results." : pc.telemetry_locked || "F1 25's settings weren't found on this PC. Start the game once."),
      C.listener_error && p(C.listener_error),
      C.rivals.length > 0 && p(`${C.rivals.join(" and ")} also listens on port ${s.telemetry_port}. Only one program gets the game's data there. Give F1 Co-op another port and let that program forward the data to it.`, "soft"),
      field("s-port", "Telemetry port", { type: "number", min: "1024", max: "65535", start: String(s.telemetry_port) }, "20777 is the game's own. Use another one only when SimHub or a wheel app forwards the data."),
      h("div", {}, button("Save port", () => run("settings", { telemetry_port: +read("s-port", s.telemetry_port) }, () => { delete ui.draft["s-port"]; toast("Port saved"); }))),
      h("div", { class: "row" }, !pc.telemetry && !C.heard && pc.telemetry_known && button("Turn on telemetry", () => run("telemetry_on"), "main"),
        pc.telemetry_changed && button("Restore the game's own setting", () => run("telemetry_restore")))),
    h("section", { class: "panel stack" }, h("h2", {}, "This PC"), field("s-name", "Your name", { start: S.players[S.me], maxlength: 24 }),
      launch("launch", "Start F1 25 with", s.launch, 'Write "steam", or the full path of the game\'s .exe.'),
      launch("launch_mods", "Start Swofty's cars with", s.launch_mods, "Leave empty for Swofty Launcher."),
      h("div", {}, button("Save changes", async () => {
        const name = read("s-name", S.players[S.me]);
        if (name !== S.players[S.me]) await run("rename", { name });
        await run("settings", { name, launch: read("s-launch", s.launch).trim() || "steam", launch_mods: read("s-launch_mods", s.launch_mods || "").trim() || null },
          () => { for (const k of ["s-name", "s-launch", "s-launch_mods"]) delete ui.draft[k]; toast("Changes saved"); });
      }, "main")))),
  h("div", { class: "stack wide" }, C.role === "host" && invite(),
    h("section", { class: "panel stack" }, h("h2", {}, "Saves"), p("Every change saves itself and is copied to " + (C.role === "guest" ? "this PC" : "your friend's PC") + " within seconds, or within a minute when a public server passes it on. After every session the host's PC also makes a backup."),
      C.role === "host" && (ui.saves ? h("ul", { class: "rows" }, ui.saves.slice(1, 31).map((v) => h("li", {}, h("span", {}, `${v.year} round ${v.round}, ${ACTS[v.action] || v.action}`, h("span", { class: "soft", style: "display:block" }, new Date(v.at.replace(" ", "T") + "Z").toLocaleString("en-GB"))),
        button("Go back to this", () => confirmBox("Go back to this save?", "Everything after it is taken back for both of you. You can still return to the newest save from this list.", "Go back", () => run("restore", { version: v.version }, () => { ui.saves = null; }))))))
        : h("div", {}, button("Show saves", () => run("versions", {}, (d) => { ui.saves = d; }))))),
    h("section", { class: "panel stack" }, h("h2", {}, "Report"), p("A zip on your desktop with what this PC saw: the checks, the results and the game's own data of your last sessions. Without names or addresses. Two of them show whether you both saw the same race."),
      h("div", {}, button("Make a report", () => run("make_report")))),
    p(`F1 Co-op ${V.version}. Free software under the AGPL; the source is in the folder you got it in.`, "soft")));
}
const ACTS = { create: "career started", report: "result sent", accept: "result accepted", simulate: "simulated session", skip: "weekend left out", seat: "seat chosen", upgrade: "upgrade ordered",
  negotiate: "contract talks", sign: "contract signed", begin: "season started", rename: "name changed", restart: "restart", substitute: "circuit changed", undo: "result taken back", ai: "AI level changed", cars: "cars changed", stand_ins: "cars for older years changed",
  cancel: "request cancelled", decline: "request declined", restore: "older save restored" };

draw();
follow();
watchLive();
