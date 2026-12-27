/*
 * The Assignments tab. Runs inside Streamlit as a component (see render_assignments_app in streamlit_app.py).
 *
 * Streamlit sends the tasks in. Every click shows up here right away, then is sent back to be saved.
 * Python answers with "ack", the newest change it has saved, and until then our own copy wins.
 */
"use strict";

// ---------- Talking to Streamlit ----------
const send = (type, data) => window.parent.postMessage({ isStreamlitMessage: true, type, ...data }, "*");
const fitHeight = () => send("streamlit:setFrameHeight", { height: Math.ceil(document.body.getBoundingClientRect().height) + 4 });

let changes = []; // sent but not saved yet: {n, action, id, status}
let lastN = 0;

function change(action, id, status) {
  lastN = Math.max(Date.now(), lastN + 1);
  changes.push({ n: lastN, action, id, status });
  send("streamlit:setComponentValue", { value: { changes }, dataType: "json" });
}

// ---------- State ----------
const $ = (id) => document.getElementById(id);
const STATUSES = ["Not Started", "In Progress", "Done"];
let data = { tasks: [], events: [], today: "", undated: 0 };
let filter = "";
let openId = null;
let month = null;
let day = null;
const finished = new Map(); // id -> status to go back to, while "Undo" is showing

let view = "list";
try {
  view = localStorage.getItem("assignments_view") || "list";
} catch (e) {}
if (!["list", "board", "calendar"].includes(view)) view = "list";

function tasks() {
  const mine = new Map(changes.filter((c) => c.action === "status").map((c) => [c.id, c.status]));
  return data.tasks.map((t) => (mine.has(t.id) ? { ...t, status: mine.get(t.id) } : t));
}

const toDays = (iso) => Date.UTC(+iso.slice(0, 4), +iso.slice(5, 7) - 1, +iso.slice(8, 10)) / 86400000;
const daysLeft = (t) => (t.due ? toDays(t.due) - toDays(data.today) : null);
const asDate = (iso) => new Date(+iso.slice(0, 4), +iso.slice(5, 7) - 1, +iso.slice(8, 10));
const isoOf = (y, m, d) => y + "-" + String(m + 1).padStart(2, "0") + "-" + String(d).padStart(2, "0");

const GROUPS = [
  ["Overdue", (d) => d !== null && d < 0],
  ["Due Today", (d) => d === 0],
  ["Due Tomorrow", (d) => d === 1],
  ["Next 7 Days", (d) => d !== null && d >= 2 && d <= 7],
  ["Later", (d) => d !== null && d > 7],
  ["No Due Date", (d) => d === null],
];

function dueText(t) {
  const d = daysLeft(t);
  if (d === null) return "No date";
  if (d < 0) return -d + (d === -1 ? " day late" : " days late");
  if (d === 0) return "Today";
  if (d === 1) return "Tomorrow";
  return asDate(t.due).toLocaleDateString("en-US", d < 7 ? { weekday: "long" } : { month: "short", day: "numeric" });
}

function matches(t) {
  const course = $("course").value;
  if (course && t.course !== course) return false;
  const words = $("search").value.toLowerCase().split(/\s+/).filter(Boolean);
  const text = (t.title + " " + t.notes + " " + t.course).toLowerCase();
  return words.every((w) => text.includes(w));
}

// ---------- Building the page ----------
// All student text goes in through textContent, so nothing typed into a title can run as code
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else if (k === "class") node.className = v;
    else if (k === "color") node.style.setProperty("--c", v);
    else node.setAttribute(k, v === true ? "" : v);
  }
  node.append(...children.filter((c) => c !== null && c !== undefined && c !== false && c !== 0));
  return node;
}

function setStatus(t, status) {
  if (status === t.status) return;
  if (status === "Done" && view !== "board") {
    finished.set(t.id, t.status);
    setTimeout(() => {
      if (finished.delete(t.id)) render();
    }, 6000);
  } else {
    finished.delete(t.id);
  }
  change("status", t.id, status);
  render();
}

function checkButton(t) {
  const tick = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  tick.setAttribute("viewBox", "0 0 24 24");
  tick.setAttribute("aria-hidden", "true");
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", "M5 13l4 4L19 7");
  tick.append(path);
  return el("button", { class: "check", type: "button", "aria-label": "Mark " + t.title + " done", onclick: () => setStatus(t, "Done") }, tick);
}

function statusSelect(t) {
  const select = el("select", { class: "status", "aria-label": "Status of " + t.title, onchange: (e) => setStatus(t, e.target.value) }, ...STATUSES.map((s) => el("option", { value: s }, s)));
  select.value = t.status;
  return select;
}

function duePill(t) {
  const d = daysLeft(t);
  return el("span", { class: "pill" + (t.status !== "Done" && d !== null && d < 0 ? " late" : t.status !== "Done" && d === 0 ? " today" : "") }, dueText(t));
}

const editButton = (t) => el("button", { class: "btn edit", type: "button", "aria-label": "Edit " + t.title, onclick: () => change("edit", t.id) }, "Edit");

function listCard(t) {
  if (t.status === "Done") {
    return el("div", { class: "finished", "data-id": t.id, role: "status" }, el("span", {}, "Finished " + t.title), el("button", { class: "btn", type: "button", onclick: () => setStatus(t, finished.get(t.id)) }, "Undo"));
  }
  const open = openId === t.id;
  const toggle = () => {
    openId = open ? null : t.id;
    render();
  };
  return el(
    "article",
    { class: "card", "data-id": t.id, color: t.color },
    el("div", { class: "row" },
      checkButton(t),
      el("button", { class: "open", type: "button", "data-focus": "open-" + t.id, "aria-expanded": String(open), onclick: toggle },
        el("span", { class: "title" }, t.title),
        el("span", { class: "meta" }, [t.course, t.type, t.eta].filter(Boolean).join(", "))),
      duePill(t),
      statusSelect(t),
      editButton(t)),
    open && el("div", { class: "more" },
      t.notes && el("p", {}, t.notes),
      el("span", {}, "Priority: " + t.priority),
      t.due && el("span", {}, "Due " + asDate(t.due).toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" })))
  );
}

function empty(text) {
  return el("div", { class: "empty" }, text);
}

function renderList(all) {
  const shown = all.filter((t) => t.status !== "Done" || finished.has(t.id));
  const box = el("div", { class: "list" });
  for (const [name, test] of GROUPS) {
    if (filter && filter !== name) continue;
    const group = shown.filter((t) => test(daysLeft(t)));
    if (group.length) box.append(el("h2", {}, name, el("small", {}, String(group.filter((t) => t.status !== "Done").length))), ...group.map(listCard));
  }
  if (!box.children.length) box.append(empty(data.tasks.some((t) => t.status !== "Done") ? "No assignments match." : "You're all caught up. Add one with + Task."));
  return box;
}

function renderBoard(all) {
  const board = el("div", { class: "board" });
  for (const status of STATUSES) {
    const test = filter && GROUPS.find(([name]) => name === filter)[1];
    const cards = all.filter((t) => t.status === status && (!test || test(daysLeft(t))));
    const col = el("section", { class: "col" }, el("h2", {}, status, el("small", {}, String(cards.length))));
    col.addEventListener("dragover", (e) => {
      e.preventDefault();
      col.classList.add("over");
    });
    col.addEventListener("dragleave", (e) => {
      if (!col.contains(e.relatedTarget)) col.classList.remove("over");
    });
    col.addEventListener("drop", (e) => {
      e.preventDefault();
      col.classList.remove("over");
      const t = tasks().find((x) => x.id === e.dataTransfer.getData("text/plain"));
      if (t) setStatus(t, status);
    });
    for (const t of cards) {
      const card = el("article", { class: "card" + (status === "Done" ? " done-card" : ""), "data-id": t.id, color: t.color, draggable: "true" },
        el("span", { class: "title" }, t.title),
        el("span", { class: "meta" }, [t.course, t.eta].filter(Boolean).join(", ")),
        el("div", { class: "foot" }, duePill(t), statusSelect(t), editButton(t)));
      card.addEventListener("dragstart", (e) => {
        e.dataTransfer.setData("text/plain", t.id);
        e.dataTransfer.effectAllowed = "move";
        card.classList.add("dragging");
      });
      card.addEventListener("dragend", () => card.classList.remove("dragging"));
      col.append(card);
    }
    if (!cards.length) col.append(el("div", { class: "meta" }, status === "Done" ? "Drag finished work here." : "Nothing here."));
    board.append(col);
  }
  return board;
}

// ---------- Events ----------
// Events follow the search box, and step aside when one course is picked
function events() {
  if ($("course").value) return [];
  const words = $("search").value.toLowerCase().split(/\s+/).filter(Boolean);
  return (data.events || [])
    .filter((ev) => words.every((w) => (ev.title + " " + ev.notes).toLowerCase().includes(w)))
    .sort((a, b) => (a.sort < b.sort ? -1 : a.sort > b.sort ? 1 : 0));
}
const isOn = (ev, iso) => iso >= ev.date && iso <= (ev.end_date || ev.date);

function eventCard(ev) {
  const short = (iso) => asDate(iso).toLocaleDateString("en-US", { month: "short", day: "numeric" });
  const times = [ev.start, ev.end].filter(Boolean).join(" – ") || "All day";
  return el("article", { class: "card event", "data-id": "event-" + ev.id },
    el("div", { class: "row" },
      el("div", { class: "open" },
        el("span", { class: "title" }, ev.title),
        el("span", { class: "meta" }, (ev.end_date ? short(ev.date) + " – " + short(ev.end_date) + ", " : "") + times),
        ev.notes && el("span", { class: "meta notes" }, ev.notes)),
      el("button", { class: "btn edit", type: "button", "aria-label": "Edit event " + ev.title, onclick: () => change("edit_event", ev.id) }, "Edit")));
}

function renderCalendar(all) {
  const open = all.filter((t) => t.status !== "Done" || finished.has(t.id));
  if (!month) month = [+data.today.slice(0, 4), +data.today.slice(5, 7) - 1];
  if (!day) day = data.today;
  const [y, m] = month;
  const evs = events();
  const move = (by) => () => {
    const next = new Date(y, m + by, 1);
    month = [next.getFullYear(), next.getMonth()];
    render();
  };
  const grid = el("div", { class: "cal" }, ...["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"].map((d) => el("div", { class: "dow" }, d)));
  for (let i = new Date(y, m, 1).getDay(); i > 0; i--) grid.append(el("div", { class: "day blank" }));
  const total = new Date(y, m + 1, 0).getDate();
  for (let d = 1; d <= total; d++) {
    const iso = isoOf(y, m, d);
    const due = open.filter((t) => t.due === iso);
    const on = evs.filter((ev) => isOn(ev, iso));
    const chips = [
      ...on.map((ev) => el("span", { class: "chip event" }, ev.title)),
      ...due.map((t) => el("span", { class: "chip", color: t.color }, t.title)),
    ];
    grid.append(el("button", {
      class: "day" + (iso === data.today ? " is-today" : ""), type: "button", "data-focus": "day-" + iso, "aria-pressed": String(iso === day),
      "aria-label": asDate(iso).toLocaleDateString("en-US", { month: "long", day: "numeric" }) + ", " + due.length + " due" + (on.length ? ", " + on.length + (on.length === 1 ? " event" : " events") : ""),
      onclick: () => {
        day = iso;
        render();
      },
    }, el("span", { class: "num" }, String(d)), ...chips.slice(0, 2), chips.length > 2 && el("span", { class: "count" }, "+" + (chips.length - 2) + " more")));
  }
  const picked = open.filter((t) => t.due === day);
  const dayEvents = evs.filter((ev) => isOn(ev, day));
  const dayName = asDate(day).toLocaleDateString("en-US", { weekday: "long", month: "long", day: "numeric" });
  const undated = open.filter((t) => !t.due);
  return el("div", {},
    el("div", { class: "cal-head" },
      el("h2", {}, new Date(y, m, 1).toLocaleDateString("en-US", { month: "long", year: "numeric" })),
      el("div", {},
        el("button", { class: "btn add", type: "button", "data-focus": "add-event", title: "Add an event on " + dayName, onclick: () => change("add_event", day) }, "+ Event"),
        el("button", { class: "btn", type: "button", "data-focus": "prev", onclick: move(-1) }, "Previous"),
        el("button", { class: "btn", type: "button", "data-focus": "next", onclick: move(1) }, "Next"))),
    grid,
    dayEvents.length && el("div", { class: "list" }, el("h2", {}, "Events on " + dayName), ...dayEvents.map(eventCard)),
    el("div", { class: "list" },
      el("h2", {}, "Due " + dayName),
      ...(picked.length ? picked.map(listCard) : [el("div", { class: "meta" }, "Nothing due this day.")])),
    undated.length && el("div", { class: "list" }, el("h2", {}, "No Due Date", el("small", {}, String(undated.length))), ...undated.map(listCard)));
}

function renderStats(all) {
  const open = all.filter((t) => t.status !== "Done");
  $("stats").replaceChildren(...GROUPS.slice(0, 4).map(([name, test]) => {
    const count = open.filter((t) => test(daysLeft(t))).length;
    return el("button", {
      class: "stat" + (name === "Overdue" && count ? " late" : ""), type: "button", "data-focus": "stat-" + name, "aria-pressed": String(filter === name),
      onclick: () => {
        filter = filter === name ? "" : name;
        if (view === "calendar") setView("list");
        else render();
      },
    }, el("b", {}, String(count)), el("span", {}, name));
  }));
}

function renderCourses() {
  const select = $("course");
  const chosen = select.value;
  const names = [...new Set(tasks().filter((t) => t.status !== "Done").map((t) => t.course))].sort();
  select.replaceChildren(el("option", { value: "" }, "All courses"), ...names.map((n) => el("option", { value: n }, n)));
  select.value = names.includes(chosen) ? chosen : "";
}

function render() {
  if (!data.today) return;
  // Remember where each card was, so it can glide to its new place
  const before = new Map([...document.querySelectorAll("[data-id]")].map((n) => [n.dataset.id, n.getBoundingClientRect()]));
  const focus = document.activeElement && document.activeElement.dataset ? document.activeElement.dataset.focus : null;

  renderCourses();
  renderStats(tasks());
  const shown = tasks().filter(matches);
  $("content").replaceChildren({ list: renderList, board: renderBoard, calendar: renderCalendar }[view](shown));
  for (const b of $("views").children) b.setAttribute("aria-pressed", String(b.dataset.view === view));

  if (focus) {
    const again = [...document.querySelectorAll("[data-focus]")].find((n) => n.dataset.focus === focus);
    if (again) again.focus({ preventScroll: true });
  }
  if (!matchMedia("(prefers-reduced-motion: reduce)").matches) {
    for (const node of document.querySelectorAll("[data-id]")) {
      const old = before.get(node.dataset.id);
      if (!old) continue;
      const now = node.getBoundingClientRect();
      const dx = old.left - now.left;
      const dy = old.top - now.top;
      if (dx || dy) node.animate([{ transform: `translate(${dx}px, ${dy}px)` }, { transform: "none" }], { duration: 220, easing: "cubic-bezier(.2, .8, .2, 1)" });
    }
  }
  fitHeight();
}

function setView(name) {
  view = name;
  try {
    localStorage.setItem("assignments_view", name);
  } catch (e) {}
  render();
}

// ---------- Start ----------
$("search").addEventListener("input", render);
$("course").addEventListener("change", render);
$("views").addEventListener("click", (e) => {
  if (e.target.dataset.view) setView(e.target.dataset.view);
});

window.addEventListener("message", (e) => {
  if (e.source !== window.parent || !e.data || e.data.type !== "streamlit:render") return;
  data = e.data.args.data;
  changes = changes.filter((c) => c.n > data.ack);
  const root = document.documentElement;
  for (const [name, value] of Object.entries(data.theme)) root.style.setProperty("--" + name, value);
  root.dataset.mode = data.light ? "light" : "dark";
  // Must match the page around this one, or the browser paints a solid box behind it
  try {
    root.style.colorScheme = getComputedStyle(window.frameElement).colorScheme;
  } catch (err) {}
  $("app").hidden = false;
  render();
});
new ResizeObserver(fitHeight).observe(document.body);
send("streamlit:componentReady", { apiVersion: 1 });
