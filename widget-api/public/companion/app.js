/*
 * The tracker's phone version.
 *
 * Linking works like the widget: the tracker makes a link with a setup key that works once, and this
 * page trades it for its own device key. Changes show right away and wait in a queue until they're saved,
 * so checking something off works even without internet. It's often left open for days on a kiosk, so it
 * also notices when these files change and reloads itself.
 */
"use strict";

const API = "/api/widget";
const TRACKER = "https://assignmentracker.streamlit.app/";
const REFRESH_MINUTES = 30; // more often would keep the database awake all day
const IDLE_MINUTES = 5;
const LAPTOP = "ws://localhost:47800"; // the Moto Mouse program, over the USB cable (moto-mouse/README.md)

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
let addKind = "task"; // what the Add screen adds: "task" or "event"
let draft = null; // the event being edited, or {date} for a new one
let settingsOpen = false;
let pageFrom = 0; // the first row on this page of the Due or Plan screen
let deleting = null; // event id after the first tap on Delete
const NOT_LINKED = "This phone isn't linked yet.";
let unlinking = false; // true after the first tap on Unlink
let linkNote = "";
let blocked = ""; // why there's nothing to show
let busy = false;
let addMessage = null;
const finished = new Map(); // id -> the task as it was, while Undo is showing
const finishedSlots = new Set(); // the same for parts of the plan, by key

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
      if (saved.ok && data) data = { ...data, items: apply(data.items, [next]), events: applyEvents(data.events, [next]), plan: applyPlan(data.plan, [next]) };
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
  else if (!offline) checkForUpdate();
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
    else if (action === "status") out = out.map((t) => (t.id === body.id ? { ...t, status: body.status } : t));
  }
  return out;
}

function applyEvents(events, changes) {
  let out = events;
  for (const { action, body } of changes) {
    if (action === "event" || action === "event_delete") out = out.filter((ev) => ev.id !== body.id);
    if (action === "event") out = out.concat(body);
  }
  return out;
}

function applyPlan(plan, changes) {
  if (!plan) return plan;
  let done = plan.done;
  for (const { action, body } of changes) {
    if (action === "slot") done = done.filter((key) => key !== body.key).concat(body.done ? body.key : []);
  }
  return { ...plan, done };
}

function tasks() {
  // The server leaves finished work out, so ones that can still be undone come from our own copy
  const gone = Array.from(finished.values()).filter((t) => !data.items.some((x) => x.id === t.id));
  return apply(data.items.concat(gone), queue)
    .map((t) => (finished.has(t.id) ? { ...t, status: "Done" } : t))
    .filter((t) => t.status !== "Done" || finished.has(t.id))
    .sort((a, b) => (a.due || "9999").localeCompare(b.due || "9999") || b.priority - a.priority);
}
const eventsOn = (iso) =>
  applyEvents(data.events, queue)
    .filter((ev) => iso >= ev.date && iso <= (ev.end_date || ev.date))
    .sort((a, b) => clock24(a.start).localeCompare(clock24(b.start)));

// "6:30 PM" is how times are saved, and "18:30" is what a phone's time picker uses
function clock24(text) {
  const m = /^(\d+):(\d+) (AM|PM)$/.exec(text || "");
  return m ? pad((+m[1] % 12) + (m[3] === "PM" ? 12 : 0)) + ":" + m[2] : "";
}
const clock12 = (value) => (value ? clockText(+value.slice(0, 2) * 60 + +value.slice(3, 5)) + (+value.slice(0, 2) < 12 ? " AM" : " PM") : "");

// ---------- Building the page ----------
// Text always goes in as text, so nothing typed into a title can run as code
function el(tag, props, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else if (k === "class") node.className = v;
    else if (k === "part" || k === "color") node.style.setProperty("--" + k, v);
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

// ---------- Theme ----------
// The backgrounds from THEME_PRESETS in streamlit_app.py: [base, top glow, bottom glow] or [start, end] for flat ones.
// A preset that isn't here gets the standard dark or light background with the student's own accent color.
const GLOWS = {
  "Midnight Indigo (Default Dark)": ["#070a12", "99, 102, 241, .14", "14, 165, 233, .10"],
  "Cyberpunk Neon (Dark)": ["#090414", "236, 72, 153, .18", "6, 182, 212, .18"],
  "Emerald Forest (Dark)": ["#04120e", "16, 185, 129, .16", "20, 184, 166, .12"],
  "Royal Amethyst (Dark)": ["#0d071a", "168, 85, 247, .18", "99, 102, 241, .14"],
  "Trojan Navy & Gold (Dark)": ["#060d1f", "234, 179, 8, .15", "37, 99, 235, .18"],
};
const FADES = {
  "Daylight Mist (Eye-Friendly Light)": ["#d8e1ed", "#cbd5e1"],
  "Warm Stone (Soft Light)": ["#e5e2dc", "#d2cec4"],
  "Sage Breeze (Muted Light)": ["#d8e7e2", "#bdd4cc"],
  "Nordic Slate (Cool Light)": ["#d7e2ec", "#bcccdc"],
  "Sunset Synthwave (Dark)": ["#1e0b2b", "#3b1236"],
};

function applyTheme(theme) {
  const t = theme || {};
  const color = (value, fallback) => (/^#[0-9a-f]{6}$/i.test(value || "") ? value : fallback);
  const light = t.mode === "Light";
  const accent = color(t.accent, "#6366f1");
  const rgb = [1, 3, 5].map((i) => parseInt(accent.slice(i, i + 2), 16));
  const [r, g, b] = rgb.map((c) => (c / 255 <= 0.03928 ? c / 255 / 12.92 : Math.pow((c / 255 + 0.055) / 1.055, 2.4)));
  const bright = 0.2126 * r + 0.7152 * g + 0.0722 * b;
  // The same rules as build_theme_css, so text in the accent color stays readable
  const readable = light && bright > 0.35 ? rgb.map((c) => Math.floor(c * 0.48)) : !light && bright < 0.15 ? rgb.map((c) => Math.min(255, c + 110)) : rgb;
  let base = light ? "#d6dfeb" : "#070a12";
  let picture = light ? "linear-gradient(135deg, #d8e1ed, #cbd5e1)" : "radial-gradient(at 15% 15%, rgba(" + rgb.join(", ") + ", .14), transparent 50%)";
  const glow = GLOWS[t.preset] || (t.preset ? null : GLOWS["Midnight Indigo (Default Dark)"]);
  const fade = FADES[t.preset];
  if (t.bg_type === "solid") {
    base = color(t.solid_bg, base);
    picture = "none";
  } else if (t.bg_type === "gradient") {
    base = color(t.grad_1, base);
    picture = "linear-gradient(135deg, " + base + ", " + color(t.grad_2, base) + ")";
  } else if (t.bg_type !== "photo" && glow && !light) {
    base = glow[0];
    picture = "radial-gradient(at 15% 15%, rgba(" + glow[1] + "), transparent 50%), radial-gradient(at 85% 85%, rgba(" + glow[2] + "), transparent 50%)";
  } else if (t.bg_type !== "photo" && fade) {
    base = fade[0];
    picture = "linear-gradient(135deg, " + fade[0] + ", " + fade[1] + ")";
  }
  const root = document.documentElement;
  root.classList.toggle("light", light);
  const values = {
    base, picture, accent, "on-accent": bright > 0.45 ? "#0f172a" : "#ffffff", readable: "rgb(" + readable.join(", ") + ")",
    "accent-soft": "rgba(" + rgb.join(", ") + ", .18)", "accent-line": "rgba(" + rgb.join(", ") + ", .5)",
  };
  for (const [name, value] of Object.entries(values)) root.style.setProperty("--" + name, value);
  if (data && data.laptop_mouse) store.set("look", { light, values }); // the Deck page uses the same colors
  document.querySelector("meta[name=theme-color]").content = base;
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
    return el("div", { class: "item finished", role: "status" }, el("div", { class: "title" }, "Finished " + t.title), el("button", { class: "btn", type: "button", onclick: () => undo(t) }, "Undo"));
  }
  const d = daysLeft(t.due);
  const open = openId === t.id;
  const more = [t.status, t.type, t.eta, t.due && "Due " + longDate(t.due), t.notes].filter(Boolean).join("\n");
  return el("div", { class: "item task" + (open ? " opened" : ""), color: courseColor(t.course) },
    el("button", { class: "check", type: "button", "aria-label": "Mark " + t.title + " done", onclick: () => finish(t) }),
    el("button", { class: "open", type: "button", "data-focus": t.id, "aria-expanded": String(open), onclick: () => {
      openId = open ? null : t.id;
      render();
    } },
      el("div", { class: "title" }, t.title, " ", el("small", {}, t.course)),
      open && el("div", { class: "meta" }, more)),
    el("div", { class: "when" + (d !== null && d < 0 ? " late" : d === 0 ? " today" : "") }, dueText(t.due)));
}

function eventRow(ev) {
  const short = (iso) => asDate(iso).toLocaleDateString("en-US", { month: "short", day: "numeric" });
  const open = Boolean(ev.id) && openId === ev.id;
  const days = ev.end_date ? short(ev.date) + " – " + short(ev.end_date) : "";
  return el("div", { class: "item event" + (open ? " opened" : "") },
    el("button", { class: "open", type: "button", "data-focus": ev.id, "aria-expanded": String(open), onclick: () => {
      openId = open || !ev.id ? null : ev.id;
      deleting = null;
      render();
    } },
      el("div", { class: "title" }, ev.title),
      open && (days || ev.notes) && el("div", { class: "meta" }, [days, ev.notes].filter(Boolean).join("\n"))),
    el("div", { class: "when" }, ev.start ? [ev.start, ev.end].filter(Boolean).join(" – ") : "All day"),
    open && el("div", { class: "actions" },
      el("button", { class: "btn", type: "button", onclick: () => openAdd("event", ev) }, "Edit"),
      el("button", { class: "btn", type: "button", "data-focus": "delete", onclick: () => {
        if (deleting !== ev.id) {
          deleting = ev.id;
          render();
          return;
        }
        deleting = openId = null;
        change("event_delete", { id: ev.id });
      } }, deleting === ev.id ? "Tap again to delete" : "Delete")));
}

// Sizes the list to the device: as many rows as it has room for, then rows as tall as the space left allows.
// Nobody has to scroll, and a button leads to anything that didn't fit
const SLIM_ROW = 38;
const TALLEST_ROW = { today: 60, due: 84, plan: 60, calendar: 52 }; // on a phone; taller screens go up from here
const TWO_LINES = 56; // from this height, the course gets its own line
const MOST_ROWS = 40;
const moreButton = (onclick) => el("button", { class: "btn more", type: "button", "data-focus": "more", hidden: true, onclick });

function fit(screen) {
  setRow(screen, SLIM_ROW);
  if (screen.querySelector(".more")) hideExtraRows(screen);
  if (screen.querySelector(".item") && screen.scrollHeight <= screen.clientHeight) {
    let low = SLIM_ROW;
    let high = Math.round((TALLEST_ROW[tab] || SLIM_ROW) * Math.max(1, Math.min(1.35, screen.clientHeight / 800)));
    while (low < high) {
      const middle = Math.ceil((low + high) / 2);
      setRow(screen, middle);
      if (screen.scrollHeight > screen.clientHeight) high = middle - 1;
      else low = middle;
    }
    setRow(screen, low);
  }
  // On one line, a course name that would be cut off is left out. The color still shows it, and so does opening the row
  const cut = Array.from(screen.querySelectorAll("#screen:not(.roomy) .item:not(.opened) .title")).filter((n) => n.scrollWidth > n.clientWidth);
  for (const title of cut) {
    const course = title.querySelector("small");
    if (course) course.hidden = true;
  }
}

function setRow(screen, height) {
  screen.style.setProperty("--row", height + "px");
  screen.classList.toggle("roomy", height >= TWO_LINES);
}

function hideExtraRows(screen) {
  const more = screen.querySelector(".more");
  const rows = Array.from(screen.querySelectorAll(".item"));
  const extra = +more.dataset.extra || 0;
  let shown = rows.length;
  const update = () => {
    const left = rows.length - shown + extra;
    more.hidden = !left && !more.dataset.last;
    more.textContent = left ? left + " more" : more.dataset.last || "";
    more.dataset.shown = shown;
  };
  update();
  while (screen.scrollHeight > screen.clientHeight && shown > 1 && !rows[shown - 1].classList.contains("opened")) {
    shown--;
    rows[shown].hidden = true;
    const section = rows[shown].closest("section");
    section.hidden = !section.querySelector(".item:not([hidden])");
    update();
  }
}

const group = (name, rows) => rows.length ? el("section", {}, el("h2", {}, name), ...rows) : null;

// ---------- Today ----------
function clockText(minutes) {
  return ((Math.floor(minutes / 60) + 11) % 12) + 1 + ":" + pad(minutes % 60);
}

function schoolNow() {
  const now = new Date();
  const minutes = now.getHours() * 60 + now.getMinutes();
  const info = (data.schedule || []).find((d) => d.date === today());
  if (!info) return { day: "" };
  if (!info.blocks.length) return { day: info.letter === "WEEKEND" ? "" : info.note || "No school" };
  const day = info.letter + " Day" + (["Daily", "X Day"].includes(info.type) ? "" : ", " + info.type);
  const current = info.blocks.find((b) => minutes >= b.start && minutes < b.end);
  const next = info.blocks.find((b) => b.start > minutes);
  const nextText = next ? next.name + (next.room ? ", " + next.room : "") + " at " + clockText(next.start) : "";
  if (current) {
    const left = current.end - minutes;
    return {
      day, name: current.name,
      detail: left + (left === 1 ? " minute left" : " minutes left") + (nextText ? ", then " + nextText : ""),
      part: ((minutes - current.start) / (current.end - current.start)) * 100 + "%",
    };
  }
  return next ? { day, name: "Next: " + next.name, detail: "Starts at " + clockText(next.start) + (next.room ? ", " + next.room : "") } : { day };
}

// Seven days from today. Each bar is something due, in its course color, and events are in the accent color
function weekStrip(open) {
  let tallest = 0;
  const days = Array.from({ length: 7 }, (_, i) => {
    const d = asDate(today());
    d.setDate(d.getDate() + i);
    const iso = isoOf(d);
    const dueTasks = open.filter((t) => t.due === iso);
    const due = dueTasks.length;
    const events = eventsOn(iso).length;
    const blocks = Array(events).fill(null).concat(dueTasks.map((t) => courseColor(t.course))).slice(0, 5);
    tallest = Math.max(tallest, blocks.length);
    return el("button", {
      class: "week-day" + (i ? "" : " is-today"), type: "button", "aria-label": longDate(iso) + ", " + due + " due, " + events + (events === 1 ? " event" : " events"),
      onclick: () => {
        day = iso;
        month = [d.getFullYear(), d.getMonth()];
        go("calendar");
      },
    }, el("span", { class: "blocks" }, ...blocks.map((color) => el("span", { class: color ? "block" : "block event", color }))),
      el("span", {}, d.toLocaleDateString("en-US", { weekday: "short" })), el("b", {}, String(d.getDate())));
  });
  return el("div", { class: "week", part: tallest * 10 + 4 + "px" }, ...days);
}

function renderToday() {
  const now = new Date();
  const list = tasks();
  const open = list.filter((t) => t.status !== "Done");
  const late = open.filter((t) => t.due && daysLeft(t.due) < 0).length;
  const dueToday = open.filter((t) => daysLeft(t.due) === 0).length;
  const school = schoolNow();
  const soon = list.filter((t) => t.due && daysLeft(t.due) <= 1);
  const later = list.filter((t) => t.due && daysLeft(t.due) > 1);
  const undated = list.filter((t) => !t.due);
  const events = eventsOn(today());
  const summary = [late && late + " late", dueToday && dueToday + " due today"].filter(Boolean).join(", ");
  const rows = soon.concat(later);
  const shown = rows.slice(0, MOST_ROWS);
  const more = moreButton(() => go("due"));
  more.dataset.extra = rows.length - shown.length + undated.length;
  return el("div", { class: "split" },
    el("div", { class: "face" },
      el("div", { class: "top" },
        el("div", { class: "clock" }, clockText(now.getHours() * 60 + now.getMinutes())),
        el("div", { class: "date" }, el("div", {}, now.toLocaleDateString("en-US", { weekday: "long" })), el("div", {}, now.toLocaleDateString("en-US", { month: "short", day: "numeric" })))),
      school.day && el("div", { class: "pill" }, school.day),
      school.name && el("div", { class: "period" },
        el("div", { class: "class" }, school.name),
        school.part && el("div", { class: "bar", part: school.part }),
        el("p", {}, school.detail))),
    el("div", {},
      weekStrip(open),
      group("Today's events", events.map(eventRow)),
      group(summary || "Due tomorrow", shown.slice(0, soon.length).map(taskRow)),
      group("Coming up", shown.slice(soon.length).map(taskRow)),
      more,
      !rows.length && !undated.length && el("section", {}, el("h2", {}, "Nothing due"), el("p", { class: "none" }, "You're all caught up.")),
      renderFoot()));
}

function renderFoot() {
  const at = new Date(data.at).toLocaleString("en-US", isoOf(new Date(data.at)) === today() ? { hour: "numeric", minute: "2-digit" } : { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
  const waiting = queue.length ? " " + queue.length + (queue.length === 1 ? " change is" : " changes are") + " waiting to be saved." : "";
  return el("div", { class: "foot" },
    el("p", {}, (offline ? "Can't connect. Showing " : "Updated ") + at + "." + (offline ? waiting : "")),
    el("button", { class: "btn", type: "button", "data-focus": "refresh", onclick: sync }, "Refresh"),
    el("button", { class: "btn", type: "button", "data-focus": "settings", onclick: () => {
      settingsOpen = true;
      render();
    } }, "Settings"));
}

function renderSettings() {
  const setting = (key, onclick, text) => el("button", { class: "btn", type: "button", "data-focus": key, onclick }, text);
  return el("div", { class: "settings" }, el("h1", {}, "Settings"),
    "wakeLock" in navigator && setting("awake", () => {
      store.set("awake", !store.get("awake", false));
      keepAwake();
      render();
    }, "Screen on: " + (store.get("awake", false) ? "Yes" : "No")),
    data.laptop_mouse && setting("mouse", () => {
      store.set("mouse", !store.get("mouse", false));
      laptopMouse();
      render();
    }, "Laptop mouse: " + (store.get("mouse", false) ? "On" : "Off")),
    data.laptop_mouse && setting("deck", () => location.assign("/companion/deck/index.html"), "Switch to " + (store.get("deck_name", "") || "Moto Deck")),
    el("a", { class: "btn", href: TRACKER, target: "_blank", rel: "noopener" }, "Full tracker"),
    setting("unlink", unlink, unlinking ? "Tap again to unlink" : "Unlink phone"),
    el("p", {}, "Signed in as " + data.account + ". Unlink if this isn't your phone."),
    el("button", { class: "btn main", type: "button", onclick: () => go("today") }, "Done"));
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
  finishedSlots.clear();
  tab = "today";
  draft = openId = null;
  settingsOpen = false;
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

// The rows that start this page, and the button that turns it
function pageOf(list) {
  if (pageFrom >= list.length) pageFrom = 0;
  const page = list.slice(pageFrom, pageFrom + MOST_ROWS);
  const more = moreButton(() => {
    const next = pageFrom + +more.dataset.shown;
    pageFrom = next < list.length ? next : 0;
    openId = null;
    render();
    document.getElementById("screen").scrollTop = 0;
  });
  more.dataset.extra = list.length - pageFrom - page.length;
  if (pageFrom) more.dataset.last = "Back to the start";
  return [page, more];
}

function renderDue() {
  const list = tasks();
  const [page, more] = pageOf(list);
  return el("div", {},
    ...GROUPS.map(([name, test]) => group(name, page.filter((t) => test(daysLeft(t.due))).map(taskRow))),
    more,
    !list.length && el("section", {}, el("p", { class: "none" }, "You're all caught up.")));
}

// ---------- Plan ----------
// The study plan from the tracker's Planner tab. Busy times and daily limits are set there
function duration(minutes) {
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  return [h && h + (h === 1 ? " hour" : " hours"), (m || !h) && m + " min"].filter(Boolean).join(" ");
}

function checkSlot(slot, done) {
  if (done) {
    finishedSlots.add(slot.key);
    setTimeout(() => {
      if (finishedSlots.delete(slot.key)) render();
    }, 8000);
  } else finishedSlots.delete(slot.key);
  change("slot", { key: slot.key, done, time: slot.time });
}

function slotRow(slot) {
  if (finishedSlots.has(slot.key)) {
    return el("div", { class: "item finished", role: "status" }, el("div", { class: "title" }, "Finished " + slot.title), el("button", { class: "btn", type: "button", onclick: () => checkSlot(slot, false) }, "Undo"));
  }
  const open = openId === slot.key;
  return el("div", { class: "item task" + (open ? " opened" : ""), color: courseColor(slot.course) },
    el("button", { class: "check", type: "button", "aria-label": "Mark " + slot.title + " done for " + longDate(slot.date), onclick: () => checkSlot(slot, true) }),
    el("button", { class: "open", type: "button", "data-focus": slot.key, "aria-expanded": String(open), onclick: () => {
      openId = open ? null : slot.key;
      render();
    } },
      el("div", { class: "title" }, slot.title, " ", el("small", {}, slot.course)),
      open && el("div", { class: "meta" }, duration(slot.minutes) + "\n" + slot.time.replace(" - ", " to "))),
    el("div", { class: "when" }, slot.time.replace(/ [AP]M/g, "").replace(" - ", " – ")));
}

function renderPlan() {
  const plan = applyPlan(data.plan, queue);
  const alive = new Set(tasks().filter((t) => t.status !== "Done").map((t) => t.id));
  const days = plan.days.filter((d) => d.date >= today()).map((d) => ({
    ...d, slots: d.slots.map((s) => ({ ...s, date: d.date })).filter((s) => finishedSlots.has(s.key) || (alive.has(s.task) && !plan.done.includes(s.key))),
  }));
  const [page, more] = pageOf([].concat(...days.map((d) => d.slots)));
  const left = days.length && days[0].date === today() ? days[0].slots.filter((s) => !finishedSlots.has(s.key)) : [];
  const done = plan.done.filter((key) => key.endsWith(today())).length;
  const total = left.length + done;
  const name = (iso) => (daysLeft(iso) === 0 ? "Today" : daysLeft(iso) === 1 ? "Tomorrow" : asDate(iso).toLocaleDateString("en-US", { weekday: "long", month: "short", day: "numeric" }));
  const minutes = (slots) => slots.reduce((sum, s) => sum + s.minutes, 0);
  return el("div", {},
    !pageFrom && el("div", { class: "period summary" },
      el("div", { class: "class" }, left.length ? left.length + (left.length === 1 ? " thing" : " things") + " to do today" : done ? "Today's plan is done" : alive.size ? "Nothing planned for today" : "You're all caught up"),
      total > 0 && el("div", { class: "bar", part: (done / total) * 100 + "%" }),
      total > 0 && el("p", {}, (left.length ? "About " + duration(minutes(left)) + " left. " : "") + done + " of " + total + " done.")),
    ...days.map((d) => {
      const slots = page.filter((s) => s.date === d.date);
      return slots.length ? el("section", {},
        el("h2", { class: "plan-day" }, el("span", {}, name(d.date)), el("small", {}, duration(minutes(d.slots)))),
        d.busy.length > 0 && el("p", { class: "busy" }, "Busy: " + d.busy.join(", ")),
        ...slots.map(slotRow)) : null;
    }),
    more,
    !pageFrom && plan.unplaced.length > 0 && el("p", { class: "busy unplaced" }, "Not enough free time for: " + plan.unplaced.join(", ")));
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
    const blocks = events.map(() => null).concat(due.map((t) => courseColor(t.course)));
    grid.append(el("button", {
      class: "day" + (iso === today() ? " is-today" : ""), type: "button", "data-focus": iso, "aria-pressed": String(iso === day),
      "aria-label": longDate(iso) + ", " + due.length + " due, " + events.length + (events.length === 1 ? " event" : " events"),
      onclick: () => {
        day = iso;
        render();
      },
    }, el("span", {}, String(d)), el("span", { class: "marks" }, ...blocks.slice(0, 3).map((color) => el("span", { class: color ? "block" : "block event", color })))));
  }
  const rows = eventsOn(day).map(eventRow).concat(list.filter((t) => t.due === day).map(taskRow));
  return el("div", { class: "split" },
    el("div", {},
      el("div", { class: "month" },
        el("h1", {}, new Date(y, m, 1).toLocaleDateString("en-US", { month: "long", year: "numeric" })),
        el("button", { class: "btn", type: "button", "data-focus": "back", onclick: move(-1) }, "Back"),
        el("button", { class: "btn", type: "button", "data-focus": "next", onclick: move(1) }, "Next")),
      grid),
    el("section", {}, el("h2", {}, longDate(day)), ...(rows.length ? rows : [el("p", { class: "none" }, "Nothing on this day.")]),
      el("div", { class: "pair" },
        el("button", { class: "btn", type: "button", "data-focus": "add-event", onclick: () => openAdd("event", { date: day }) }, "Add event"),
        el("button", { class: "btn", type: "button", onclick: () => openAdd("task", { date: day }) }, "Add assignment"))));
}

// ---------- Add ----------
function openAdd(kind, start) {
  addKind = kind;
  draft = start;
  go("add");
}

function renderAdd() {
  const event = addKind === "event";
  const editing = event && draft && draft.id;
  const message = addMessage;
  addMessage = null;
  const kind = (name, text) => el("button", { type: "button", "aria-pressed": String(addKind === name), "data-focus": "kind-" + name, onclick: () => openAdd(name, draft && !draft.id ? draft : null) }, text);
  const [fields, read] = event ? eventFields() : taskFields();
  return el("form", { onsubmit: (e) => {
    e.preventDefault();
    const result = read();
    if (typeof result === "string") {
      const note = document.querySelector(".msg") || e.target.appendChild(el("p", { role: "status" }));
      note.className = "msg bad";
      note.textContent = result;
      note.scrollIntoView({ block: "nearest" });
      return;
    }
    addMessage = (editing ? "Saved " : "Added ") + result.title + ".";
    draft = null;
    formOpen = false;
    if (event) {
      // Show it where it landed
      day = result.date;
      month = [+day.slice(0, 4), +day.slice(5, 7) - 1];
      addMessage = null;
      openId = null;
      tab = "calendar";
      document.getElementById("screen").scrollTop = 0;
    }
    change(event ? "event" : "add", result);
  } },
    editing ? el("h1", {}, "Edit event") : el("div", { class: "kinds", role: "group", "aria-label": "What to add" }, kind("task", "Assignment"), kind("event", "Event")),
    ...fields,
    el("button", { class: "btn main", type: "submit" }, editing ? "Save event" : event ? "Add event" : "Add assignment"),
    message && el("p", { class: "msg", role: "status" }, message));
}

const field = (id, name, input) => {
  input.id = id;
  return el("div", { class: "field" }, el("label", { for: id }, name), input);
};
const input = (props, value) => {
  const node = el("input", { autocomplete: "off", ...props });
  node.value = value || "";
  return node;
};

function taskFields() {
  const pick = (options, value) => {
    const node = el("select", {}, ...options.map(([v, text]) => el("option", { value: v }, text)));
    if (value) node.value = value;
    return node;
  };
  const courses = (data.courses.length ? data.courses : ["MATH", "SCIENCE", "ENGLISH", "HISTORY"]).filter((c) => c !== "OTHER").concat("OTHER");
  const tomorrow = asDate(today());
  tomorrow.setDate(tomorrow.getDate() + 1);
  const title = input({ type: "text", maxlength: 200 });
  const course = pick(courses.map((c) => [c, c]));
  const due = input({ type: "date" }, draft && draft.date ? draft.date : isoOf(tomorrow));
  const type = pick(["Homework", "Essay", "Presentation", "Test & Quizzes", "Other"].map((t) => [t, t]));
  const priority = pick([["2", "Low"], ["5", "Medium"], ["9", "High"]], "5");
  return [
    [field("title", "Name", title), field("course", "Course", course), field("due", "Due (clear it for no date)", due),
      el("div", { class: "pair" }, field("type", "Type", type), field("priority", "Priority", priority))],
    () => title.value.trim()
      ? { id: newId(), title: title.value.trim(), course: course.value, due: due.value, type: type.value, priority: +priority.value }
      : "Give it a name first.",
  ];
}

function eventFields() {
  const ev = draft || {};
  const title = input({ type: "text", maxlength: 100 }, ev.title);
  const date = input({ type: "date" }, ev.date || day || today());
  const last = input({ type: "date" }, ev.end_date);
  const start = input({ type: "time" }, clock24(ev.start));
  const end = input({ type: "time" }, clock24(ev.end));
  const notes = input({ type: "text", maxlength: 500 }, ev.notes);
  return [
    [field("title", "Name", title),
      el("div", { class: "pair" }, field("date", "Date", date), field("last", "Last day (optional)", last)),
      el("div", { class: "pair" }, field("start", "Starts (optional)", start), field("end", "Ends (optional)", end)),
      field("notes", "Notes (optional)", notes)],
    () => {
      const endDate = last.value && last.value !== date.value ? last.value : "";
      if (!title.value.trim()) return "Give it a name first.";
      if (!date.value) return "Pick a date first.";
      if (endDate && endDate < date.value) return "The last day needs to be after the first day.";
      if (end.value && !start.value) return "Add a start time too.";
      if (end.value && !endDate && end.value <= start.value) return "The end time needs to be after the start time.";
      return { id: ev.id || newId(), title: title.value.trim(), date: date.value, end_date: endDate, start: clock12(start.value), end: clock12(end.value), notes: notes.value.trim() };
    },
  ];
}

function renderSetup() {
  const box = input({ id: "link", type: "text", autocapitalize: "off" });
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
  applyTheme(data && data.theme);
  document.getElementById("tabs").hidden = !data;
  const planned = Boolean(data && data.plan); // it can be turned off in Releases
  document.querySelector("[data-tab=plan]").hidden = !planned;
  if (tab === "plan" && !planned) tab = "today";
  // Don't wipe out something half typed when a refresh finishes
  if (data && tab === "add" && formOpen) return;
  formOpen = Boolean(data) && tab === "add";
  const focus = document.activeElement && document.activeElement.dataset ? document.activeElement.dataset.focus : null;
  const top = screen.scrollTop;
  screen.textContent = "";
  screen.append(data ? { today: settingsOpen ? renderSettings : renderToday, due: renderDue, plan: renderPlan, calendar: renderCalendar, add: renderAdd }[tab]() : renderSetup());
  fit(screen);
  screen.scrollTop = top;
  for (const b of document.querySelectorAll("#tabs button")) {
    if (b.dataset.tab === tab) b.setAttribute("aria-current", "page");
    else b.removeAttribute("aria-current");
  }
  const again = focus && Array.from(document.querySelectorAll("[data-focus]")).find((n) => n.dataset.focus === focus);
  if (again) again.focus({ preventScroll: true });
}

function go(to) {
  tab = to;
  formOpen = false;
  openId = deleting = null;
  settingsOpen = false;
  pageFrom = 0;
  render();
  document.getElementById("screen").scrollTop = 0;
}

// ---------- Updating itself ----------
let running = null; // these files as they were when this page opened
let checking = false;
async function checkForUpdate() {
  if (checking) return;
  checking = true;
  try {
    const files = await Promise.all(["index.html", "app.js", "style.css"].map(async (name) => {
      const res = await fetch("/companion/" + name, { cache: "no-cache" });
      if (!res.ok) throw new Error("server");
      return res.text();
    }));
    const latest = files.join("\n");
    // Never while something is being typed, saved, or could still be undone
    if (running === null) running = latest;
    else if (latest !== running && tab !== "add" && !queue.length && !finished.size && !finishedSlots.size) location.reload();
  } catch (e) {}
  checking = false;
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
  draft = null;
  go(e.target.dataset.tab);
});

document.addEventListener("visibilitychange", () => {
  keepAwake();
  if (document.visibilityState === "visible") {
    render();
    if (!data || Date.now() - data.at > 60000 || queue.length) sync();
  }
});
window.addEventListener("online", sync);
window.addEventListener("resize", render);
if (document.fonts) document.fonts.ready.then(render); // the final font can change what fits

let lastTouch = Date.now();
for (const type of ["pointerdown", "keydown", "input"]) document.addEventListener(type, () => (lastTouch = Date.now()), true);

// ---------- Laptop mouse ----------
// Off unless it's turned on in Settings. The Moto Mouse program says where the pointer is, and this draws it
// and presses what's under it. Keys only come through while a box that was clicked with it is being typed in.
// Nothing is sent back but the screen size and whether something is being typed in.
let laptop = null;
let pointer = null;
const wantsMouse = () => Boolean(data && data.laptop_mouse && store.get("mouse", false) && document.visibilityState === "visible");

function laptopMouse() {
  if (!wantsMouse()) {
    if (laptop) laptop.close();
    return;
  }
  if (laptop) return;
  let link;
  try {
    link = new WebSocket(LAPTOP);
  } catch (e) {
    return;
  }
  laptop = link;
  link.onopen = sendSize;
  link.onmessage = (e) => laptop === link && laptopSays(String(e.data).split(" "));
  link.onclose = () => {
    if (laptop === link) laptop = null;
    hidePointer();
  };
}

function sendSize() {
  if (laptop && laptop.readyState === 1) laptop.send("size " + innerWidth + " " + innerHeight);
}

function hidePointer() {
  stopTyping();
  if (pointer) pointer.remove();
  pointer = null;
}

function laptopSays([what, a, b]) {
  if (what === "ping") {
    laptop.send("pong");
    if (typingIn && !typingIn.isConnected) stopTyping(); // that screen is gone
  } else if (what === "hide") hidePointer();
  else if (what === "move") {
    if (!pointer) {
      pointer = el("div", { id: "pointer", "aria-hidden": "true" }, el("div", { class: "arrow" }), el("p", { hidden: true }));
      pointer.at = [0, 0];
      document.body.append(pointer);
    }
    pointer.at = [+a, +b];
    pointer.style.transform = "translate(" + +a + "px, " + +b + "px)";
    pointer.lastChild.hidden = true;
    pointer.classList.toggle("high", +b > innerHeight / 2);
    lastTouch = Date.now();
  } else if (!pointer) return;
  else if (what === "text") type(a.replace(/..../g, (code) => String.fromCharCode(parseInt(code, 16))));
  else if (what === "press") pressKey(a);
  else if (what === "down") {
    pointer.pressedAt = pointer.at;
    pointer.classList.add("pressed");
  } else if (what === "up") {
    const from = pointer.pressedAt;
    pointer.pressedAt = null;
    pointer.classList.remove("pressed");
    if (from && Math.hypot(from[0] - pointer.at[0], from[1] - pointer.at[1]) < 12) pressAt(...pointer.at);
  } else if (what === "wheel") {
    const under = document.elementFromPoint(...pointer.at);
    if (typingIn && under === typingIn && typingIn.type !== "text") step(+a > 0 ? 1 : -1);
    else if (under && under.closest("#screen")) document.getElementById("screen").scrollTop += +a;
  }
}

function pressAt(x, y) {
  const under = document.elementFromPoint(x, y);
  let target = under && under.closest("button, a, input, select, label");
  if (target && target.tagName === "LABEL") target = document.getElementById(target.htmlFor);
  if (target && target.matches("input, select")) return startTyping(target);
  stopTyping();
  if (!target) return;
  if (target.tagName === "BUTTON") target.click();
  else hint("Use your finger here"); // Android only opens new windows for a real finger
}

function hint(words) {
  const note = pointer.lastChild;
  note.textContent = words;
  note.hidden = false;
  note.style.left = Math.min(22, innerWidth - pointer.at[0] - note.offsetWidth - 4) + "px"; // stays on the screen
}

// ---------- Laptop keyboard ----------
let typingIn = null;
let digits = ""; // the part of a date or time typed so far
const HOW_TO = { date: "Type it like 0104, or scroll", time: "Type it like 630p, or scroll", "select-one": "Scroll, or type the first letter" };

function startTyping(box) {
  if (typingIn !== box) stopTyping();
  typingIn = box;
  digits = "";
  box.setAttribute("inputmode", "none"); // the phone's own keyboard isn't needed
  box.focus({ preventScroll: true });
  box.scrollIntoView({ block: "nearest" });
  if (HOW_TO[box.type]) hint(HOW_TO[box.type]);
  laptop.send("type 1");
}

function stopTyping() {
  if (!typingIn) return;
  const box = typingIn;
  typingIn = null;
  box.removeAttribute("inputmode");
  box.blur();
  if (laptop && laptop.readyState === 1) laptop.send("type 0");
}

function changeBox(value) {
  typingIn.value = value;
  typingIn.dispatchEvent(new Event("input", { bubbles: true }));
}

function type(letters) {
  const box = typingIn;
  if (!box) return;
  if (box.type === "text") {
    const room = box.maxLength < 0 ? letters.length : box.maxLength - box.value.length + (box.selectionEnd - box.selectionStart);
    box.setRangeText(letters.slice(0, Math.max(0, room)), box.selectionStart, box.selectionEnd, "end");
    box.dispatchEvent(new Event("input", { bubbles: true }));
  } else if (box.type === "select-one") {
    // The next choice that starts with that letter
    const names = Array.from(box.options, (o) => o.text.toLowerCase());
    for (let i = 1; i <= names.length; i++) {
      const at = (box.selectedIndex + i) % names.length;
      if (names[at].startsWith(letters.toLowerCase())) {
        changeBox(box.options[at].value);
        break;
      }
    }
  } else if (/[0-9]/.test(letters)) {
    digits = digits.length < 4 ? digits + letters : letters;
    if (box.type === "date" && digits.length === 4) finishDate();
    else hint(digits + (box.type === "date" ? "…" : ", then a or p"));
  } else if (box.type === "time" && digits && /^[ap]$/i.test(letters)) finishTime(letters.toLowerCase() === "p");
}

function finishDate() {
  // Without a year, it means the one coming up, or a day up to two months ago
  const [y, m, d] = [new Date().getFullYear(), +digits.slice(0, 2), +digits.slice(2)];
  digits = "";
  const close = [y - 1, y, y + 1].map((year) => new Date(year, m - 1, d)).find((at) => at.getMonth() === m - 1 && at.getDate() === d && daysLeft(isoOf(at)) >= -60);
  if (!close) return hint("That's not a date. " + HOW_TO.date);
  changeBox(isoOf(close));
  hint(longDate(isoOf(close)));
}

function finishTime(evening) {
  const hour = +digits.slice(0, digits.length < 3 ? 2 : -2);
  const minute = digits.length < 3 ? 0 : +digits.slice(-2);
  digits = "";
  if (hour < 1 || hour > 12 || minute > 59) return hint("That's not a time. " + HOW_TO.time);
  changeBox(pad((hour % 12) + (evening ? 12 : 0)) + ":" + pad(minute));
  hint(clock12(typingIn.value));
}

// One day, 15 minutes, or one choice later (1) or earlier (-1)
function step(by) {
  const box = typingIn;
  digits = "";
  if (box.type === "select-one") {
    const next = box.options[box.selectedIndex + by];
    if (next) changeBox(next.value);
  } else if (box.type === "date") {
    const at = asDate(box.value || today());
    if (box.value) at.setDate(at.getDate() + by);
    changeBox(isoOf(at));
  } else if (box.type === "time") {
    const minutes = box.value ? (+box.value.slice(0, 2) * 60 + +box.value.slice(3) + by * 15 + 1440) % 1440 : 15 * 60;
    changeBox(pad(Math.floor(minutes / 60)) + ":" + pad(minutes % 60));
  }
}

function pressKey(name) {
  const box = typingIn;
  if (!box) return;
  if (name === "Escape") stopTyping();
  else if (name === "Enter") {
    const button = box.form.querySelector("[type=submit]");
    button.click(); // goes through the same checks as pressing it
    if (!box.isConnected) stopTyping();
  } else if (name === "Tab" || name === "BackTab") {
    const boxes = Array.from(box.form.querySelectorAll("input, select"));
    const next = boxes[boxes.indexOf(box) + (name === "Tab" ? 1 : -1)];
    if (next) startTyping(next);
  } else if (box.type !== "text") {
    if (name === "ArrowUp" || name === "ArrowDown") step((name === "ArrowDown") === (box.type === "select-one") ? 1 : -1);
    else if ((name === "Backspace" || name === "Delete") && box.type !== "select-one") {
      if (digits) hint((digits = digits.slice(0, -1)) || HOW_TO[box.type]);
      else changeBox("");
    }
  } else {
    let [from, to] = [box.selectionStart, box.selectionEnd];
    if (name === "Backspace" || name === "Delete") {
      if (from === to) name === "Delete" ? to++ : from--;
      box.setRangeText("", Math.max(0, from), Math.min(box.value.length, to), "end");
      box.dispatchEvent(new Event("input", { bubbles: true }));
    } else if (name === "SelectAll") box.setSelectionRange(0, box.value.length);
    else {
      const at = { ArrowLeft: from === to ? from - 1 : from, ArrowRight: from === to ? to + 1 : to, ArrowUp: 0, Home: 0 }[name];
      const spot = Math.max(0, Math.min(box.value.length, at === undefined ? box.value.length : at));
      box.setSelectionRange(spot, spot);
    }
  }
}

document.addEventListener("pointerdown", stopTyping, true); // a finger takes over, with the phone's own keyboard

window.addEventListener("resize", sendSize);
document.addEventListener("visibilitychange", laptopMouse);
setInterval(laptopMouse, 5000); // finds the laptop again after it was off or unplugged

let shownMinute = "";
setInterval(() => {
  const now = new Date();
  const minute = now.toDateString() + now.getHours() + ":" + now.getMinutes();
  if (minute === shownMinute || document.visibilityState !== "visible") return;
  shownMinute = minute;
  // Left alone for a few minutes, it goes back to the clock, unless something is half typed
  const typed = tab === "add" && Array.from(document.querySelectorAll("form input[type=text]")).some((n) => n.value);
  if (data && (tab !== "today" || settingsOpen || openId) && !typed && now - lastTouch > IDLE_MINUTES * 60000) go("today");
  else if (tab !== "add") render();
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
laptopMouse();
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/companion/sw.js").catch(() => {});
