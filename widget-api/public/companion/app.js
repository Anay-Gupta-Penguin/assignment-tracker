/*
 * The tracker's phone version.
 *
 * Linking works like the widget: the tracker makes a link with a setup key that works once, and this
 * page trades it for its own device key. Changes show right away and wait in a queue until they're saved,
 * so checking something off works even without internet.
 */
"use strict";

const API = "/api/widget";
const TRACKER = "https://assignmentracker.streamlit.app/";
const REFRESH_MINUTES = 30; // more often would keep the database awake all day

// ---------- Saved on this phone ----------
const memory = {};
const store = {
  get(key, fallback) {
    try {
      const raw = localStorage.getItem("companion_" + key);
      return raw === null ? (key in memory ? memory[key] : fallback) : JSON.parse(raw);
    } catch (e) {
      return key in memory ? memory[key] : fallback;
    }
  },
  set(key, value) {
    memory[key] = value;
    try {
      localStorage.setItem("companion_" + key, JSON.stringify(value));
    } catch (e) {}
  },
};

function deviceKey() {
  let key = store.get("device", "");
  if (!key) {
    key = Array.from(crypto.getRandomValues(new Uint8Array(32)), (b) => b.toString(16).padStart(2, "0")).join("");
    store.set("device", key);
  }
  return key;
}

function newId() {
  const b = crypto.getRandomValues(new Uint8Array(16));
  b[6] = (b[6] & 15) | 64;
  b[8] = (b[8] & 63) | 128;
  return Array.from(b, (x) => x.toString(16).padStart(2, "0")).join("").replace(/^(.{8})(.{4})(.{4})(.{4})(.{12})$/, "$1-$2-$3-$4-$5");
}

// ---------- State ----------
let data = store.get("data", null);
let queue = store.get("queue", []); // changes not saved yet: {action, body}
let tab = "today";
let openId = null;
let month = null;
let day = null;
let offline = false;
const NOT_LINKED = "This phone isn't linked yet.";
let unlinking = false; // true after the first tap on Unlink
let linkNote = "";
let blocked = ""; // why there's nothing to show
let busy = false;
let addMessage = null;
const finished = new Map(); // id -> the task as it was, while Undo is showing

const pad = (n) => String(n).padStart(2, "0");
const isoOf = (d) => d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate());
const today = () => isoOf(new Date());
const asDate = (iso) => new Date(+iso.slice(0, 4), +iso.slice(5, 7) - 1, +iso.slice(8, 10));
const daysLeft = (iso) => (iso ? Math.round((asDate(iso) - asDate(today())) / 86400000) : null);
const longDate = (iso) => asDate(iso).toLocaleDateString("en-US", { weekday: "long", month: "long", day: "numeric" });

// ---------- Talking to the server ----------
async function call(action, body) {
  const stop = new AbortController();
  const timer = setTimeout(() => stop.abort(), 20000);
  try {
    const res = await fetch(API + "?action=" + action, {
      method: body ? "POST" : "GET",
      headers: { Authorization: "Bearer " + deviceKey(), "Content-Type": "application/json" },
      body: body ? JSON.stringify(body) : undefined,
      cache: "no-store",
      signal: stop.signal,
    });
    if (!res.ok) throw new Error("server");
    return await res.json();
  } finally {
    clearTimeout(timer);
  }
}

async function sync() {
  if (busy) return;
  busy = true;
  try {
    while (queue.length) {
      const next = queue[0];
      const saved = await call(next.action, next.body); // stays in the queue if this fails
      if (!saved.ok) console.warn("Not saved:", saved.error);
      // Keep what was just saved on screen until the fresh copy arrives
      if (saved.ok && data) data = { ...data, items: apply(data.items, [next]) };
      queue.shift();
      store.set("queue", queue);
    }
    const fresh = await call("companion");
    offline = false;
    if (fresh.linked) {
      data = { ...fresh, at: Date.now() };
      blocked = "";
      store.set("data", data);
    } else {
      data = null;
      store.set("data", null);
      blocked = fresh.error === "turned off" ? "The phone version is turned off right now." : NOT_LINKED;
    }
  } catch (e) {
    offline = true;
  }
  busy = false;
  render();
  if (queue.length && !offline) sync();
}

function change(action, body) {
  queue.push({ action, body });
  store.set("queue", queue);
  render();
  sync();
}

function apply(items, changes) {
  let out = items;
  for (const { action, body } of changes) {
    if (action === "add") out = out.some((t) => t.id === body.id) ? out : out.concat({ ...body, status: "Not Started", eta: "", notes: "" });
    else out = out.map((t) => (t.id === body.id ? { ...t, status: body.status } : t));
  }
  return out;
}

function tasks() {
  // The server leaves finished work out, so ones that can still be undone come from our own copy
  const gone = Array.from(finished.values()).filter((t) => !data.items.some((x) => x.id === t.id));
  return apply(data.items.concat(gone), queue)
    .map((t) => (finished.has(t.id) ? { ...t, status: "Done" } : t))
    .filter((t) => t.status !== "Done" || finished.has(t.id))
    .sort((a, b) => (a.due || "9999").localeCompare(b.due || "9999") || b.priority - a.priority);
}
const eventsOn = (iso) => data.events.filter((ev) => iso >= ev.date && iso <= (ev.end_date || ev.date));

// ---------- Building the page ----------
// Text always goes in as text, so nothing typed into a title can run as code
function el(tag, props, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else if (k === "class") node.className = v;
    else if (k === "color") node.style.setProperty("--c", v);
    else node.setAttribute(k, v === true ? "" : v);
  }
  node.append(...children.filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

// Same course colors as the tracker
const COURSE_COLORS = [
  [["MATH", "CALC", "STAT", "ALG", "GEO"], "#818cf8"],
  [["SCI", "BIO", "CHEM", "PHYS", "ENV"], "#34d399"],
  [["ENG", "LIT", "WRIT", "READ"], "#fb7185"],
  [["HIST", "CIV", "GOV", "SOC", "APUSH"], "#fbbf24"],
  [["SPAN", "ESP", "FRENCH", "LANG", "LATIN"], "#c084fc"],
  [["OTHER"], "#94a3b8"],
];
function courseColor(course) {
  const match = COURSE_COLORS.find(([words]) => words.some((w) => course.includes(w)));
  return match ? match[1] : "#38bdf8";
}

function dueText(iso) {
  const d = daysLeft(iso);
  if (d === null) return "No date";
  if (d < 0) return -d + (d === -1 ? " day late" : " days late");
  if (d < 2) return d ? "Tomorrow" : "Today";
  return asDate(iso).toLocaleDateString("en-US", d < 7 ? { weekday: "long" } : { month: "short", day: "numeric" });
}

function finish(t) {
  finished.set(t.id, t);
  setTimeout(() => {
    if (finished.delete(t.id)) render();
  }, 8000);
  change("status", { id: t.id, status: "Done" });
}

function undo(t) {
  const before = finished.get(t.id);
  finished.delete(t.id);
  if (!data.items.some((x) => x.id === t.id)) data = { ...data, items: data.items.concat(before) };
  change("status", { id: t.id, status: before.status });
}

function taskRow(t) {
  if (t.status === "Done") {
    return el("div", { class: "item", role: "status" }, el("div", { class: "title" }, "Finished " + t.title), el("button", { class: "btn", type: "button", onclick: () => undo(t) }, "Undo"));
  }
  const d = daysLeft(t.due);
  const open = openId === t.id;
  const more = [t.type, t.eta, t.due && "Due " + longDate(t.due), t.notes].filter(Boolean).join("\n");
  return el("div", { class: "item task", color: courseColor(t.course) },
    el("button", { class: "check", type: "button", "aria-label": "Mark " + t.title + " done", onclick: () => finish(t) }),
    el("button", { class: "open", type: "button", "data-focus": t.id, "aria-expanded": String(open), onclick: () => {
      openId = open ? null : t.id;
      render();
    } },
      el("div", { class: "title" }, t.title),
      el("div", { class: "meta" }, t.course + (t.status === "In Progress" ? ", in progress" : "")),
      open && el("div", { class: "meta" }, more)),
    el("div", { class: "when" + (d !== null && d < 0 ? " late" : d === 0 ? " today" : "") }, dueText(t.due)));
}

function eventRow(ev) {
  const short = (iso) => asDate(iso).toLocaleDateString("en-US", { month: "short", day: "numeric" });
  return el("div", { class: "item" },
    el("div", {}, el("div", { class: "title" }, ev.title), ev.notes && el("div", { class: "meta" }, ev.notes)),
    el("div", { class: "when" }, ev.start ? [ev.start, ev.end].filter(Boolean).join(" – ") : ev.end_date ? "Until " + short(ev.end_date) : "All day"));
}

const group = (name, rows) => rows.length ? el("section", {}, el("h2", {}, name), ...rows) : null;

// ---------- Today ----------
function clockText(minutes) {
  return ((Math.floor(minutes / 60) + 11) % 12) + 1 + ":" + pad(minutes % 60);
}

function schoolText() {
  const now = new Date();
  const minutes = now.getHours() * 60 + now.getMinutes();
  const info = (data.schedule || []).find((d) => d.date === today());
  if (!info) return { day: "", now: "", next: "" };
  if (!info.blocks.length) return { day: info.letter === "WEEKEND" ? "" : info.note || "No school", now: "", next: "" };
  const name = info.letter + " Day" + (["Daily", "X Day"].includes(info.type) ? "" : ", " + info.type);
  const current = info.blocks.find((b) => minutes >= b.start && minutes < b.end);
  const next = info.blocks.find((b) => b.start > minutes);
  const place = (b) => b.name + (b.room ? ", " + b.room : "");
  return {
    day: name,
    now: current ? place(current) + " until " + clockText(current.end) : next ? "Next: " + place(next) + " at " + clockText(next.start) : "",
    next: current && next ? "Then " + place(next) + " at " + clockText(next.start) : "",
  };
}

function renderToday() {
  const now = new Date();
  const list = tasks();
  const open = list.filter((t) => t.status !== "Done");
  const count = (test) => open.filter((t) => t.due && test(daysLeft(t.due))).length;
  const late = count((d) => d < 0);
  const school = schoolText();
  const soon = list.filter((t) => t.due && daysLeft(t.due) <= 1);
  const later = list.filter((t) => t.due && daysLeft(t.due) > 1).slice(0, Math.max(0, 4 - soon.length));
  return el("div", { class: "split" },
    el("div", { class: "hero" },
      el("div", { class: "clock" }, clockText(now.getHours() * 60 + now.getMinutes()), el("small", {}, now.getHours() < 12 ? "AM" : "PM")),
      el("p", {}, longDate(today()) + (school.day ? ", " + school.day : "")),
      school.now && el("div", { class: "now" }, school.now),
      school.next && el("p", {}, school.next)),
    el("div", {},
      el("div", { class: "counts" },
        el("div", { class: late ? "late" : "" }, el("b", {}, String(late)), el("span", {}, "Late")),
        el("div", {}, el("b", {}, String(count((d) => d === 0))), el("span", {}, "Due today")),
        el("div", {}, el("b", {}, String(count((d) => d > 0 && d <= 7))), el("span", {}, "Next 7 days"))),
      group("Events today", eventsOn(today()).map(eventRow)),
      group("Do first", soon.map(taskRow)),
      group("Coming up", later.map(taskRow)),
      !soon.length && !later.length && el("section", {}, el("p", { class: "none" }, "Nothing due. You're all caught up.")),
      renderFoot()));
}

function renderFoot() {
  const at = new Date(data.at).toLocaleString("en-US", isoOf(new Date(data.at)) === today() ? { hour: "numeric", minute: "2-digit" } : { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
  const waiting = queue.length ? " " + queue.length + (queue.length === 1 ? " change is" : " changes are") + " waiting to be saved." : "";
  return el("div", { class: "foot" },
    el("p", {}, (offline ? "Can't connect. Showing what was saved " : "Updated ") + at + "." + (offline ? waiting : "")),
    el("button", { class: "btn", type: "button", "data-focus": "refresh", onclick: sync }, "Refresh"),
    "wakeLock" in navigator && el("button", { class: "btn", type: "button", "data-focus": "awake", "aria-pressed": String(store.get("awake", false)), onclick: () => {
      store.set("awake", !store.get("awake", false));
      keepAwake();
      render();
    } }, "Screen on: " + (store.get("awake", false) ? "Yes" : "No")),
    el("a", { class: "btn", href: TRACKER, target: "_blank", rel: "noopener" }, "Full tracker"),
    el("button", { class: "btn", type: "button", "data-focus": "unlink", onclick: unlink }, unlinking ? "Tap again to unlink" : "Unlink phone"),
    el("p", {}, "Signed in as " + data.account + ". Unlink if this isn't your phone."));
}

async function unlink() {
  if (!unlinking) {
    unlinking = true;
    render();
    setTimeout(() => {
      unlinking = false;
      render();
    }, 5000);
    return;
  }
  try {
    await call("unlink", {});
  } catch (e) {
    offline = true;
    render();
    return;
  }
  forget();
  store.set("device", "");
  blocked = NOT_LINKED;
  render();
}

function forget() {
  data = null;
  queue = [];
  finished.clear();
  tab = "today";
  store.set("data", null);
  store.set("queue", queue);
}

// ---------- Due ----------
const GROUPS = [
  ["Late", (d) => d !== null && d < 0],
  ["Today", (d) => d === 0],
  ["Tomorrow", (d) => d === 1],
  ["Next 7 days", (d) => d !== null && d > 1 && d <= 7],
  ["Later", (d) => d !== null && d > 7],
  ["No due date", (d) => d === null],
];

function renderDue() {
  const list = tasks();
  return el("div", {}, el("h1", {}, "Due"),
    ...GROUPS.map(([name, test]) => group(name, list.filter((t) => test(daysLeft(t.due))).map(taskRow))),
    !list.length && el("section", {}, el("p", { class: "none" }, "You're all caught up.")));
}

// ---------- Calendar ----------
function renderCalendar() {
  if (!month) month = [+today().slice(0, 4), +today().slice(5, 7) - 1];
  if (!day) day = today();
  const [y, m] = month;
  const list = tasks();
  const move = (by) => () => {
    const next = new Date(y, m + by, 1);
    month = [next.getFullYear(), next.getMonth()];
    render();
  };
  const grid = el("div", { class: "cal" }, ...["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"].map((d) => el("div", { class: "dow" }, d)));
  for (let i = new Date(y, m, 1).getDay(); i > 0; i--) grid.append(el("div"));
  for (let d = 1; d <= new Date(y, m + 1, 0).getDate(); d++) {
    const iso = isoOf(new Date(y, m, d));
    const due = list.filter((t) => t.due === iso);
    const events = eventsOn(iso);
    const dots = events.map(() => el("span", { class: "dot event", color: "#ffffff" })).concat(due.map((t) => el("span", { class: "dot", color: courseColor(t.course) })));
    grid.append(el("button", {
      class: "day" + (iso === today() ? " is-today" : ""), type: "button", "data-focus": iso, "aria-pressed": String(iso === day),
      "aria-label": longDate(iso) + ", " + due.length + " due, " + events.length + (events.length === 1 ? " event" : " events"),
      onclick: () => {
        day = iso;
        render();
      },
    }, el("span", {}, String(d)), el("span", { class: "dots" }, ...dots.slice(0, 3))));
  }
  const rows = eventsOn(day).map(eventRow).concat(list.filter((t) => t.due === day).map(taskRow));
  return el("div", { class: "split" },
    el("div", {},
      el("div", { class: "month" },
        el("h1", {}, new Date(y, m, 1).toLocaleDateString("en-US", { month: "long", year: "numeric" })),
        el("button", { class: "btn", type: "button", "data-focus": "back", onclick: move(-1) }, "Back"),
        el("button", { class: "btn", type: "button", "data-focus": "next", onclick: move(1) }, "Next")),
      grid),
    el("section", {}, el("h2", {}, longDate(day)), ...(rows.length ? rows : [el("p", { class: "none" }, "Nothing on this day.")])));
}

// ---------- Add ----------
function renderAdd() {
  const pick = (id, options) => el("select", { id }, ...options.map(([value, text]) => el("option", { value }, text)));
  const courses = (data.courses.length ? data.courses : ["MATH", "SCIENCE", "ENGLISH", "HISTORY"]).filter((c) => c !== "OTHER").concat("OTHER");
  const title = el("input", { id: "title", type: "text", maxlength: 200, autocomplete: "off" });
  const course = pick("course", courses.map((c) => [c, c]));
  const due = el("input", { id: "due", type: "date" });
  const type = pick("type", ["Homework", "Essay", "Presentation", "Test & Quizzes", "Other"].map((t) => [t, t]));
  const priority = pick("priority", [["2", "Low"], ["5", "Medium"], ["9", "High"]]);
  due.value = isoOf(new Date(Date.now() + 86400000));
  priority.value = "5";
  const message = addMessage;
  addMessage = null;
  return el("form", { onsubmit: (e) => {
    e.preventDefault();
    if (!title.value.trim()) {
      const note = document.querySelector(".msg") || e.target.appendChild(el("p", { role: "status" }));
      note.className = "msg bad";
      note.textContent = "Give it a name first.";
      title.focus();
      return;
    }
    addMessage = "Added " + title.value.trim() + ".";
    formOpen = false;
    change("add", { id: newId(), title: title.value.trim(), course: course.value, due: due.value, type: type.value, priority: +priority.value });
  } },
    el("h1", {}, "Add an assignment"),
    el("label", { for: "title" }, "Name"), title,
    el("label", { for: "course" }, "Course"), course,
    el("label", { for: "due" }, "Due (clear it for no date)"), due,
    el("label", { for: "type" }, "Type"), type,
    el("label", { for: "priority" }, "Priority"), priority,
    el("button", { class: "btn main", type: "submit" }, "Add"),
    message && el("p", { class: "msg", role: "status" }, message));
}

function renderSetup() {
  const box = el("input", { id: "link", type: "text", autocomplete: "off", autocapitalize: "off" });
  return el("div", { class: "setup" }, el("h1", {}, "Assignment Tracker"),
    el("p", {}, blocked || (offline ? "Can't connect. Check the internet on this phone." : "Loading…")),
    linkNote && el("p", { class: "bad", role: "status" }, linkNote),
    blocked === NOT_LINKED && el("p", {}, "Open the full tracker, sign in, and tap Open Phone Version. Each link works once."),
    blocked === NOT_LINKED && el("p", {}, el("a", { class: "btn main", href: TRACKER, target: "_blank", rel: "noopener" }, "Open the full tracker")),
    blocked === NOT_LINKED && el("form", { onsubmit: (e) => {
      e.preventDefault();
      const key = (box.value.match(/#setup=([a-f0-9]{32})/) || [])[1];
      linkNote = key ? "" : "That doesn't look like a link from the tracker.";
      if (key) location.hash = "setup=" + key; // start() picks it up
      else render();
    } }, el("label", { for: "link" }, "Or paste a link from the tracker"), box, el("button", { class: "btn main", type: "submit" }, "Link this phone")),
    offline && el("p", {}, el("button", { class: "btn main", type: "button", onclick: start }, "Try again")));
}

let formOpen = false;
function render() {
  const screen = document.getElementById("screen");
  document.getElementById("tabs").hidden = !data;
  // Don't wipe out something half typed when a refresh finishes
  if (data && tab === "add" && formOpen) return;
  formOpen = Boolean(data) && tab === "add";
  const focus = document.activeElement && document.activeElement.dataset ? document.activeElement.dataset.focus : null;
  const top = screen.scrollTop;
  screen.textContent = "";
  screen.append(data ? { today: renderToday, due: renderDue, calendar: renderCalendar, add: renderAdd }[tab]() : renderSetup());
  screen.scrollTop = top;
  for (const b of document.querySelectorAll("#tabs button")) {
    if (b.dataset.tab === tab) b.setAttribute("aria-current", "page");
    else b.removeAttribute("aria-current");
  }
  const again = focus && Array.from(document.querySelectorAll("[data-focus]")).find((n) => n.dataset.focus === focus);
  if (again) again.focus({ preventScroll: true });
}

// ---------- Keeping the screen on ----------
let lock = null;
async function keepAwake() {
  const want = store.get("awake", false) && document.visibilityState === "visible";
  try {
    if (want && (!lock || lock.released)) lock = await navigator.wakeLock.request("screen");
    else if (!want && lock) {
      await lock.release();
      lock = null;
    }
  } catch (e) {} // the phone can say no, for example on low battery
}

// ---------- Start ----------
document.getElementById("tabs").addEventListener("click", (e) => {
  if (!e.target.dataset.tab) return;
  tab = e.target.dataset.tab;
  formOpen = false;
  render();
  document.getElementById("screen").scrollTop = 0;
});

document.addEventListener("visibilitychange", () => {
  keepAwake();
  if (document.visibilityState === "visible") {
    render();
    if (!data || Date.now() - data.at > 60000 || queue.length) sync();
  }
});
window.addEventListener("online", sync);

let shownMinute = "";
setInterval(() => {
  const now = new Date();
  const minute = now.toDateString() + now.getHours() + ":" + now.getMinutes();
  if (minute === shownMinute || document.visibilityState !== "visible") return;
  shownMinute = minute;
  if (tab === "today") render();
  // Rests overnight, so the database can too
  const awakeHours = now.getHours() >= 6 && now.getHours() < 23;
  if (data && (offline || (awakeHours && Date.now() - data.at > REFRESH_MINUTES * 60000))) sync();
}, 1000);

async function start() {
  const setup = (location.hash.match(/^#setup=([a-f0-9]{32})$/) || [])[1];
  render();
  if (setup) {
    try {
      if (queue.length) await sync(); // save what's waiting before the account can change
      const claim = await call("claim", { setup });
      history.replaceState(null, "", location.pathname);
      if (claim.ok) forget();
      linkNote = claim.ok ? "" : "That link was already used, or it ran out. Make a new one in the tracker.";
      if (claim.ok && navigator.storage && navigator.storage.persist) navigator.storage.persist();
    } catch (e) {
      offline = true; // the setup key stays in the address, so Try again can use it
      render();
      return;
    }
  }
  await sync();
}
window.addEventListener("hashchange", () => location.hash && start()); // a new link opened while this page is already open
start();
keepAwake();
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/companion/sw.js").catch(() => {});
