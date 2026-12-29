/*
 * The Deck: buttons on the phone that control the owner's laptop.
 *
 * Moto Mouse on the laptop says what buttons there are, and this shows them. Pressing one sends only its number
 * back. What each button does is a list on the laptop, which this page never sees and can't change.
 */
"use strict";

const LAPTOP = "ws://localhost:47800"; // the Moto Mouse program (moto-mouse/README.md)
const TRACKER = "/companion/index.html";
const NEWEST = 9; // Version in moto-mouse/MotoMouse.cs. Moto Mouse never goes online, so this page is what notices an old one
const QUIET_SECONDS = 6; // Moto Mouse says something every 2 seconds, so after this it's gone

// The phone version's storage, so both pages know the account and use the same colors
const store = {
  get(key, fallback) {
    try {
      const raw = localStorage.getItem("companion_" + key);
      return raw === null ? fallback : JSON.parse(raw);
    } catch (e) {
      return fallback;
    }
  },
  set(key, value) {
    try {
      localStorage.setItem("companion_" + key, JSON.stringify(value));
    } catch (e) {}
  },
};
const $ = (id) => document.getElementById(id);
const back = () => location.replace(TRACKER);
const isOwner = () => Boolean((store.get("data", null) || {}).laptop_mouse);

// ---------- Pictures ----------
const PICTURES = {
  play: '<path class="solid" d="M3 5.5v13L12.5 12z"/><path d="M17 6v12M21.5 6v12"/>',
  next: '<path class="solid" d="M5 5v14l10.5-7z"/><path d="M19 5v14"/>',
  last: '<path class="solid" d="M19 5v14L8.5 12z"/><path d="M5 5v14"/>',
  quieter: '<path class="solid" d="M11 5 6 9H2v6h4l5 4z"/><path d="M15.5 12h6.5"/>',
  louder: '<path class="solid" d="M11 5 6 9H2v6h4l5 4z"/><path d="M15.5 12h6.5M18.75 8.75v6.5"/>',
  mute: '<path class="solid" d="M11 5 6 9H2v6h4l5 4z"/><path d="m16 9.5 5.5 5.5M21.5 9.5 16 15"/>',
  picture: '<path d="M3 8V5a2 2 0 0 1 2-2h3M16 3h3a2 2 0 0 1 2 2v3M21 16v3a2 2 0 0 1-2 2h-3M8 21H5a2 2 0 0 1-2-2v-3"/><circle cx="12" cy="12" r="3.5"/>',
  lock: '<rect class="solid" x="4.5" y="11" width="15" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
  web: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c5 5 5 13 0 18M12 3c-5 5-5 13 0 18"/>',
  app: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18M6.5 6.5h.01M9.5 6.5h.01"/>',
  keys: '<rect x="2" y="6" width="20" height="12" rx="2"/><path d="M6 10h.01M10 10h.01M14 10h.01M18 10h.01M8 14h8"/>',
  game: '<path d="M7 7h10a5 5 0 0 1 4.9 4l.9 4.5a2.7 2.7 0 0 1-4.6 2.3L16 15.5H8l-2.2 2.3a2.7 2.7 0 0 1-4.6-2.3l.9-4.5A5 5 0 0 1 7 7z"/><path d="M8 9.5v3.5M6.2 11.2h3.6M15 12.5h.01M17.5 10h.01"/>',
  music: '<path d="M9 18V5l11-2v13"/><circle class="solid" cx="6" cy="18" r="3"/><circle class="solid" cx="17" cy="16" r="3"/>',
  chat: '<path d="M21 12a8 8 0 0 1-8 8H4l1.8-3.6A8 8 0 0 1 13 4a8 8 0 0 1 8 8z"/><path d="M9.5 12h.01M13 12h.01M16.5 12h.01"/>',
  mic: '<rect class="solid" x="9" y="2" width="6" height="12" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v4M8.5 22h7"/>',
  video: '<rect x="2" y="5" width="20" height="14" rx="3"/><path class="solid" d="M10 9v6l5-3z"/>',
  folder: '<path d="M3 6a2 2 0 0 1 2-2h4l2.5 3H19a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
  star: '<path class="solid" d="m12 3 2.8 5.7 6.2.9-4.5 4.4 1.1 6.2L12 17.3l-5.6 2.9 1.1-6.2L3 9.6l6.2-.9z"/>',
  home: '<path d="M3 11.5 12 4l9 7.5M5.5 9.5V20h13V9.5M10 20v-6h4v6"/>',
  book: '<path d="M12 6c-2-1.7-5-2-9-2v14c4 0 7 .3 9 2 2-1.7 5-2 9-2V4c-4 0-7 .3-9 2zM12 6v14"/>',
  bolt: '<path class="solid" d="M13 2 4 14h7l-1 8 9-12h-7z"/>',
  gear: '<path d="M10.4 5.0L10.6 2.3L13.4 2.3L13.6 5.0L15.8 5.9L17.9 4.2L19.8 6.1L18.1 8.2L19.0 10.4L21.7 10.6L21.7 13.4L19.0 13.6L18.1 15.8L19.8 17.9L17.9 19.8L15.8 18.1L13.6 19.0L13.4 21.7L10.6 21.7L10.4 19.0L8.2 18.1L6.1 19.8L4.2 17.9L5.9 15.8L5.0 13.6L2.3 13.4L2.3 10.6L5.0 10.4L5.9 8.2L4.2 6.1L6.1 4.2L8.2 5.9z"/><circle cx="12" cy="12" r="3"/>',
};

const VOLUME = ["louder", "quieter"];
const COLORS = ["red", "orange", "yellow", "green", "blue", "purple", "pink"]; // in deck.css

let ownPictures = store.get("deck_pictures", {}); // the owner's uploaded ones, kept so they show while the laptop is off

function picture(name) {
  if (name.startsWith("own-")) {
    const img = document.createElement("img");
    img.alt = "";
    if (ownPictures[name]) img.src = "data:image/png;base64," + ownPictures[name];
    else img.className = "coming";
    return img;
  }
  const known = Object.prototype.hasOwnProperty.call(PICTURES, name) ? PICTURES[name] : PICTURES.keys;
  return new DOMParser().parseFromString('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" aria-hidden="true">' + known + "</svg>", "image/svg+xml").documentElement;
}

// ---------- The buttons ----------
let buttons = store.get("deck", []); // the last ones shown, so it looks right while the laptop is off
let title = store.get("deck_name", "") || "Moto Deck";
let arriving = null; // a new list on its way from the laptop
let state = "looking"; // "looking", "old" (a Moto Mouse from before the Deck), "off", or "on"
let outdated = false;
let trouble = ""; // a button that just didn't work

const SAY = { looking: "Looking for your laptop…", old: "Moto Mouse on your laptop needs the update", off: "Moto Mouse is off on your laptop", on: "Connected" };

function show() {
  document.title = title;
  $("name").textContent = title;
  $("status").textContent = trouble || (state === "on" && outdated ? "Connected. Moto Mouse has a new version" : SAY[state]);
  $("status").className = trouble || state === "old" ? "bad" : state === "on" ? "good" : "";
  $("deck").classList.toggle("asleep", state !== "on");
  $("mouse").textContent = "Mouse: " + (store.get("deck_mouse", true) ? "On" : "Off");
  $("mouse").setAttribute("aria-pressed", String(store.get("deck_mouse", true)));
  $("awake").hidden = !("wakeLock" in navigator);
  $("awake").textContent = "Screen on: " + (store.get("awake", false) ? "Yes" : "No");
}

function build() {
  const deck = $("deck");
  letUp();
  deck.textContent = "";
  buttons.forEach(({ name, icon, color, kind }, i) => {
    const button = document.createElement("button");
    const words = document.createElement("span");
    button.type = "button";
    if (COLORS.includes(color)) button.className = color;
    words.textContent = name;
    button.append(picture(icon), words);
    button.addEventListener("pointerdown", (e) => {
      e.preventDefault(); // fire on touch-down, and stop the click that would otherwise fire again on release
      press(i);
      if (VOLUME.includes(kind)) hold(i); // volume keeps going while it's held
    });
    deck.append(button);
  });
  if (!buttons.length) {
    const none = document.createElement("p");
    none.className = "none";
    none.textContent = state === "on" ? "No buttons yet. On your laptop, right-click the Moto Mouse icon and choose Customize." : "Your buttons show up here once your laptop is connected.";
    deck.append(none);
  }
  arrange();
}

// Picks the number of columns that gives the biggest buttons, so any number of them fits without scrolling
function arrange() {
  const deck = $("deck");
  const [w, h] = [deck.clientWidth - 28, deck.clientHeight - 20];
  const count = Math.max(1, buttons.length);
  let best = { size: 0, columns: 1 };
  for (let columns = 1; columns <= count; columns++) {
    const rows = Math.ceil(count / columns);
    const [wide, tall] = [(w - 10 * (columns - 1)) / columns, (h - 10 * (rows - 1)) / rows];
    const size = Math.min(wide, tall); // the biggest the keys can be while staying square
    if (size > best.size) best = { size, columns };
  }
  deck.style.setProperty("--columns", best.columns);
  deck.style.setProperty("--name", Math.max(12, Math.min(18, best.size / 8)) + "px");
}

const lastPress = {};
function press(i) {
  if (state !== "on") return;
  // A double tap by accident shouldn't open two windows
  const once = ["web", "app"].includes(buttons[i].kind);
  if (once && Date.now() - (lastPress[i] || 0) < 800) return;
  lastPress[i] = Date.now();
  flash(i, true); // light the key now, instead of waiting for the laptop to answer
  say("run " + i);
}

let holding = 0;
function hold(i) {
  letUp();
  holding = setTimeout(() => {
    holding = setInterval(() => press(i), 120);
  }, 450);
}
function letUp() {
  clearTimeout(holding); // stops either kind
  clearInterval(holding);
  holding = 0;
}
for (const type of ["pointerup", "pointercancel", "blur"]) window.addEventListener(type, letUp);
document.addEventListener("contextmenu", (e) => e.preventDefault()); // a long press is just a long press here

let flashTimer = 0;
function flash(i, worked) {
  const button = $("deck").children[i];
  if (!button || !buttons[i]) return;
  const look = worked ? "pressed" : "wrong";
  button.classList.add(look);
  clearTimeout(button.unlight); // so holding or quick taps don't flicker
  button.unlight = setTimeout(() => button.classList.remove(look), worked ? 150 : 3000);
  if (worked) return;
  trouble = buttons[i].name + " didn't work";
  show();
  clearTimeout(flashTimer);
  flashTimer = setTimeout(() => {
    trouble = "";
    show();
  }, 3000);
}

// ---------- Talking to the laptop ----------
let laptop = null;
let heard = 0;
let pointer = null;

function say(text) {
  if (laptop && laptop.readyState === 1) laptop.send(text);
}

function change(to) {
  if (state === to) return;
  state = to;
  if (to !== "on") letUp();
  if (!buttons.length) build();
  show();
}

function connect() {
  if (document.visibilityState !== "visible") {
    if (laptop) laptop.close();
    return;
  }
  if (laptop) {
    if (laptop.readyState === 1 && Date.now() - heard > QUIET_SECONDS * 1000) lose(laptop);
    return;
  }
  let link;
  try {
    link = new WebSocket(LAPTOP);
  } catch (e) {
    return;
  }
  laptop = link;
  link.onopen = () => {
    if (laptop !== link) return;
    heard = Date.now();
    sendSetup();
    say("deck");
    setTimeout(() => {
      if (laptop === link && state === "looking") change("old"); // it answers right away if it knows about the Deck
    }, 3000);
  };
  link.onmessage = (e) => laptop === link && laptopSays(String(e.data).split(" "));
  link.onclose = () => lose(link);
}

function lose(link) {
  if (laptop !== link) return;
  laptop = null;
  arriving = null;
  link.close();
  hidePointer();
  change("looking");
}

function sendSetup() {
  say("mouse " + (store.get("deck_mouse", true) ? 1 : 0));
  if (store.get("deck_mouse", true)) say("size " + innerWidth + " " + innerHeight); // it leaves a page with no size alone
}

const words = (hex) => (hex || "").replace(/..../g, (code) => String.fromCharCode(parseInt(code, 16)));

function laptopSays([what, a, b, c, d, e]) {
  heard = Date.now();
  if (what === "ping") say("pong");
  else if (what === "version") outdated = +a < NEWEST;
  else if (what === "name") {
    title = words(a);
    store.set("deck_name", title);
    show();
  } else if (what === "buttons") {
    arriving = { count: +a, list: [] };
    if (!+a) finishList();
  } else if (what === "button" && arriving) {
    arriving.list[+a] = { icon: b, name: words(c), color: d, kind: e || b };
    if (+a === arriving.count - 1) finishList();
  } else if (what === "image") {
    ownPictures[a] = b;
    store.set("deck_pictures", ownPictures);
    build();
  } else if (what === "on" || what === "off") change(what);
  else if (what === "ran") return; // the key already lit up when it was tapped
  else if (what === "failed") flash(+a, false);
  else if (what === "hide") hidePointer();
  else if (what === "move") movePointer(+a, +b);
  else if (!pointer) return;
  else if (what === "down") {
    pointer.pressedAt = pointer.at;
    pointer.classList.add("pressed");
    const under = buttonAt(pointer.at);
    const i = Array.from($("deck").children).indexOf(under);
    if (buttons[i] && VOLUME.includes(buttons[i].kind)) hold(i);
  } else if (what === "up") {
    letUp();
    const from = pointer.pressedAt;
    pointer.pressedAt = null;
    pointer.classList.remove("pressed");
    const under = buttonAt(pointer.at);
    const i = Array.prototype.indexOf.call($("deck").children, under);
    if (from && under && buttonAt(from) === under && i >= 0) press(i);
  }
}

function finishList() {
  buttons = arriving.list;
  arriving = null;
  store.set("deck", buttons);
  // Keeps the pictures still in use, and asks for the new ones
  const used = new Set(buttons.map(({ icon }) => icon).filter((icon) => icon.startsWith("own-")));
  ownPictures = Object.fromEntries(Object.entries(ownPictures).filter(([icon]) => used.has(icon)));
  store.set("deck_pictures", ownPictures);
  for (const icon of used) if (!ownPictures[icon]) say("picture " + icon);
  build();
}

// ---------- The laptop's pointer ----------
function buttonAt([x, y]) {
  const under = document.elementFromPoint(x, y);
  return under && under.closest("button");
}

let pointerFrame = 0;
function movePointer(x, y) {
  if (!pointer) {
    pointer = document.createElement("div");
    pointer.id = "pointer";
    pointer.append(document.createElement("div"));
    pointer.firstChild.className = "arrow";
    document.body.append(pointer);
  }
  pointer.at = [x, y]; // set now, so a click lands in the right place even before the next frame
  if (pointerFrame) return;
  pointerFrame = requestAnimationFrame(() => {
    pointerFrame = 0;
    if (pointer) pointer.style.transform = "translate(" + pointer.at[0] + "px, " + pointer.at[1] + "px)";
  });
}

function hidePointer() {
  letUp();
  if (pointerFrame) cancelAnimationFrame(pointerFrame);
  pointerFrame = 0;
  if (pointer) pointer.remove();
  pointer = null;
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

// ---------- Updating itself ----------
let running = null; // these files as they were when this page opened
async function checkForUpdate() {
  try {
    const files = await Promise.all(["deck/index.html", "deck/deck.js", "deck/deck.css", "style.css"].map(async (name) => {
      const res = await fetch("/companion/" + name, { cache: "no-cache" });
      if (!res.ok) throw new Error("server");
      return res.text();
    }));
    const latest = files.join("\n");
    if (running === null) running = latest;
    else if (latest !== running) location.reload();
  } catch (e) {}
}

// ---------- Start ----------
function start() {
  const look = store.get("look", null);
  if (look) {
    document.documentElement.classList.toggle("light", look.light);
    for (const [name, value] of Object.entries(look.values)) document.documentElement.style.setProperty("--" + name, value);
    document.querySelector("meta[name=theme-color]").content = look.values.base;
  }
  $("mouse").addEventListener("click", () => {
    store.set("deck_mouse", !store.get("deck_mouse", true));
    sendSetup();
    show();
  });
  $("awake").addEventListener("click", () => {
    store.set("awake", !store.get("awake", false));
    keepAwake();
    show();
  });
  $("back").addEventListener("click", back);
  window.addEventListener("resize", () => {
    arrange();
    sendSetup();
  });
  document.addEventListener("visibilitychange", () => {
    keepAwake();
    connect();
  });
  const tick = () => {
    const now = new Date();
    const time = (now.getHours() % 12 || 12) + ":" + String(now.getMinutes()).padStart(2, "0");
    if ($("clock").textContent !== time) $("clock").textContent = time;
  };
  tick();
  show();
  build();
  connect();
  keepAwake();
  checkForUpdate();
  setInterval(tick, 1000);
  setInterval(connect, 1500); // finds the laptop again after it was off or unplugged
  setInterval(checkForUpdate, 30 * 60000);
  if (document.fonts) document.fonts.ready.then(arrange);
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("/companion/sw.js").catch(() => {});
}

if (isOwner()) start();
else back();
