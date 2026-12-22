// Assignment Tracker widget for Scriptable (iPhone and iPad)
// Get your own copy from the Widget button in the tracker. A shared copy won't work.

const API = __API_URL__;
const SETUP = __SETUP_KEY__;
const TRACKER = __TRACKER_URL__; // opens when you tap the widget

const DEVICE_KEY = "assignment_tracker_device";
const SETUP_USED = "assignment_tracker_setup";
const files = FileManager.local();
const cachePath = files.joinPath(files.documentsDirectory(), "assignment_tracker.json");

const WHITE = new Color("#ffffff");
const SOFT = new Color("#c7d2fe");
const LATE = new Color("#fda4af");
const PILL = { late: ["#e11d48", "#ffffff"], today: ["#fbbf24", "#1e1b4b"], later: ["#4338ca", "#e0e7ff"] };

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
  return new Color(match ? match[1] : "#38bdf8");
}

function deviceKey() {
  if (!Keychain.contains(DEVICE_KEY)) {
    Keychain.set(DEVICE_KEY, (UUID.string() + UUID.string()).replace(/-/g, "").toLowerCase());
  }
  return Keychain.get(DEVICE_KEY);
}

async function call(action, body) {
  const req = new Request(API + "/api/widget" + (action ? "?action=" + action : ""));
  req.timeoutInterval = 12;
  req.headers = { Authorization: "Bearer " + deviceKey(), "Content-Type": "application/json" };
  if (action) {
    req.method = "POST";
    req.body = JSON.stringify(body);
  }
  const reply = await req.loadJSON();
  if (!req.response || req.response.statusCode !== 200) throw new Error("server");
  return reply;
}

async function load() {
  try {
    const used = Keychain.contains(SETUP_USED) ? Keychain.get(SETUP_USED) : "";
    if (used !== SETUP) {
      const claim = await call("claim", { setup: SETUP });
      if (claim.ok) Keychain.set(SETUP_USED, SETUP);
    }
    const data = await call();
    if (data.linked) files.writeString(cachePath, JSON.stringify(data));
    else if (files.fileExists(cachePath)) files.remove(cachePath);
    return data;
  } catch (e) {
    // No internet: show the last list this phone saw
    if (files.fileExists(cachePath)) return { ...JSON.parse(files.readString(cachePath)), offline: true };
    return { linked: false, offline: true };
  }
}

// Days until a "2026-12-24" date on this phone's calendar, or null with no date
function daysUntil(due) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(due || "");
  if (!m) return null;
  const now = new Date();
  return Math.round((Date.UTC(+m[1], +m[2] - 1, +m[3]) - Date.UTC(now.getFullYear(), now.getMonth(), now.getDate())) / 86400000);
}

function dueLabel(due) {
  const days = daysUntil(due);
  if (days === null) return "";
  if (days < 0) return -days + "d late";
  if (days === 0) return "Today";
  if (days === 1) return "Tomorrow";
  const [y, m, d] = due.split("-").map(Number);
  const when = new Date(y, m - 1, d);
  return days < 7
    ? when.toLocaleDateString("en-US", { weekday: "short" })
    : when.toLocaleDateString("en-US", { month: "short", day: "numeric" });
}

function summary(items) {
  const late = items.filter((i) => daysUntil(i.due) !== null && daysUntil(i.due) < 0).length;
  const today = items.filter((i) => daysUntil(i.due) === 0).length;
  if (late && today) return late + " late, " + today + " today";
  if (late) return late + " late";
  if (today) return today + " due today";
  return "Nothing due today";
}

// The big number: what needs attention first
function headline(items) {
  const count = (test) => items.filter((i) => daysUntil(i.due) !== null && test(daysUntil(i.due))).length;
  const late = count((d) => d < 0);
  const today = count((d) => d === 0);
  if (late) return { num: late, label: "late", color: LATE, extra: today ? today + " due today" : "" };
  if (today) return { num: today, label: "due today", color: WHITE, extra: "" };
  return { num: count((d) => d <= 7), label: "this week", color: WHITE, extra: "" };
}

function addText(parent, text, font, color) {
  const t = parent.addText(text);
  t.font = font;
  if (color) t.textColor = color;
  t.lineLimit = 1;
  return t;
}

function column(parent) {
  const c = parent.addStack();
  c.layoutVertically();
  return c;
}

function addIcon(parent, name, size, color) {
  const icon = parent.addImage(SFSymbol.named(name).image);
  icon.imageSize = new Size(size, size);
  icon.tintColor = color;
}

function addPill(parent, due) {
  const text = dueLabel(due);
  if (!text) return;
  const days = daysUntil(due);
  const [bg, ink] = PILL[days < 0 ? "late" : days === 0 ? "today" : "later"];
  const pill = parent.addStack();
  pill.backgroundColor = new Color(bg);
  pill.cornerRadius = 8;
  pill.setPadding(3, 7, 3, 7);
  addText(pill, text, Font.semiboldRoundedSystemFont(11), new Color(ink));
}

// One assignment: course color bar, title, and when it's due
function addTask(parent, item, wide) {
  const row = parent.addStack();
  row.centerAlignContent();
  const bar = row.addStack();
  bar.size = new Size(4, 28);
  bar.cornerRadius = 2;
  bar.backgroundColor = courseColor(item.course);
  bar.addSpacer();
  row.addSpacer(8);
  const words = column(row);
  addText(words, item.title, Font.semiboldRoundedSystemFont(13), WHITE);
  const late = (daysUntil(item.due) ?? 0) < 0;
  addText(words, wide ? item.course : dueLabel(item.due) || "No due date", Font.mediumRoundedSystemFont(11), late && !wide ? LATE : SOFT);
  if (wide) {
    row.addSpacer(8);
    row.addSpacer();
    addPill(row, item.due);
  }
}

function addHeadline(parent, head, size) {
  addText(parent, String(head.num), Font.heavyRoundedSystemFont(size), head.color);
  addText(parent, head.label, Font.semiboldRoundedSystemFont(13), head.color);
}

function addCaughtUp(w) {
  w.addSpacer();
  const row = w.addStack();
  row.centerAlignContent();
  addIcon(row, "checkmark.circle.fill", 30, new Color("#34d399"));
  row.addSpacer(9);
  const words = column(row);
  addText(words, "All done", Font.boldRoundedSystemFont(16), WHITE);
  addText(words, "Nothing due", Font.mediumRoundedSystemFont(12), SOFT);
  w.addSpacer();
}

function notReady(data) {
  return data.offline ? "Can't connect. Check your internet." : "Get a new script from the Widget button in the tracker.";
}

function buildWidget(data, family) {
  const w = new ListWidget();
  w.refreshAfterDate = new Date(Date.now() + 30 * 60 * 1000);
  if (TRACKER) w.url = TRACKER;
  const items = data.items || [];

  if (family.startsWith("accessory")) {
    buildLockScreen(w, data, items, family);
    return w;
  }

  const glow = new LinearGradient();
  glow.colors = [new Color("#4f46e5"), new Color("#312e81"), new Color("#111433")];
  glow.locations = [0, 0.45, 1];
  glow.startPoint = new Point(0, 0);
  glow.endPoint = new Point(1, 1);
  w.backgroundGradient = glow;
  w.setPadding(14, 15, 14, 15);

  if (!data.linked) {
    addIcon(w, data.offline ? "wifi.slash" : "link", 24, WHITE);
    w.addSpacer(8);
    addText(w, notReady(data), Font.semiboldRoundedSystemFont(13), WHITE).lineLimit = 5;
    return w;
  }
  if (!items.length) {
    addCaughtUp(w);
    return w;
  }

  const head = headline(items);
  if (family === "small") buildSmall(w, items, head, data.offline);
  else if (family === "medium") buildMedium(w, items, head, data.offline);
  else buildLarge(w, items, head, data.offline);
  return w;
}

function buildSmall(w, items, head, offline) {
  const top = w.addStack();
  top.centerAlignContent();
  addText(top, String(head.num), Font.heavyRoundedSystemFont(38), head.color);
  top.addSpacer(7);
  const words = column(top);
  addText(words, head.label, Font.boldRoundedSystemFont(14), head.color).minimumScaleFactor = 0.7;
  if (head.extra) addText(words, head.extra, Font.mediumRoundedSystemFont(11), SOFT).minimumScaleFactor = 0.7;
  top.addSpacer();
  if (offline) addIcon(top, "wifi.slash", 12, SOFT);
  w.addSpacer();
  addTask(w, items[0], false);
  if (items[1]) {
    w.addSpacer(8);
    addTask(w, items[1], false);
  }
}

function buildMedium(w, items, head, offline) {
  const row = w.addStack();
  const left = column(row);
  left.size = new Size(84, 0);
  addHeadline(left, head, 44);
  if (head.extra) addText(left, head.extra, Font.mediumRoundedSystemFont(11), SOFT);
  left.addSpacer();
  if (offline) addIcon(left, "wifi.slash", 13, SOFT);
  else if (items.length > 3) addText(left, "+" + (items.length - 3) + " more", Font.mediumRoundedSystemFont(11), SOFT);
  row.addSpacer(12);
  const list = column(row);
  list.addSpacer();
  items.slice(0, 3).forEach((item, n) => {
    if (n) list.addSpacer(11);
    addTask(list, item, true);
  });
  list.addSpacer();
}

function buildLarge(w, items, head, offline) {
  const top = w.addStack();
  top.centerAlignContent();
  addText(top, String(head.num), Font.heavyRoundedSystemFont(44), head.color);
  top.addSpacer(9);
  const words = column(top);
  addText(words, head.label, Font.boldRoundedSystemFont(17), head.color);
  if (head.extra) addText(words, head.extra, Font.mediumRoundedSystemFont(12), SOFT);
  top.addSpacer();
  if (offline) addIcon(top, "wifi.slash", 15, SOFT);
  else addText(top, new Date().toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" }), Font.semiboldRoundedSystemFont(13), SOFT);
  w.addSpacer(12);
  const max = Device.screenSize().height < 800 ? 5 : 6; // smaller iPhones have shorter widgets
  items.slice(0, max).forEach((item, n) => {
    if (n) w.addSpacer(12);
    addTask(w, item, true);
  });
  w.addSpacer();
  if (items.length > max) addText(w, "+" + (items.length - max) + " more", Font.mediumRoundedSystemFont(12), SOFT);
}

// Lock Screen widgets take their colors from the wallpaper, so only the text is set here
function buildLockScreen(w, data, items, family) {
  if (!data.linked) {
    addText(w, family === "accessoryCircular" ? "?" : notReady(data), Font.systemFont(12)).lineLimit = 3;
    return;
  }
  if (family === "accessoryInline") {
    addText(w, summary(items), Font.systemFont(12));
  } else if (family === "accessoryCircular") {
    w.addAccessoryWidgetBackground = true;
    const soon = items.filter((i) => daysUntil(i.due) !== null && daysUntil(i.due) <= 0).length;
    addText(w, String(soon), Font.heavyRoundedSystemFont(22)).centerAlignText();
    addText(w, "due", Font.mediumRoundedSystemFont(10)).centerAlignText();
  } else {
    addText(w, summary(items), Font.boldRoundedSystemFont(13));
    for (const i of items.slice(0, 2)) addText(w, i.title, Font.regularRoundedSystemFont(12));
  }
}

// Running the script inside Scriptable shows the full list
async function showList(data) {
  const table = new UITable();
  table.showSeparators = true;

  function fill() {
    table.removeAllRows();
    const head = new UITableRow();
    head.isHeader = true;
    head.addText(data.linked ? "Assignments" : "Not connected yet", data.linked ? data.account + (data.offline ? " (offline)" : "") : notReady(data));
    head.height = data.linked ? 60 : 90;
    table.addRow(head);
    if (data.linked && !data.items.length) {
      const none = new UITableRow();
      none.addText("You're all caught up.");
      table.addRow(none);
    }
    for (const item of data.items || []) {
      const row = new UITableRow();
      row.height = 56;
      row.dismissOnSelect = false;
      row.addText(item.title, [item.course, dueLabel(item.due) || "No due date"].join(", "));
      row.onSelect = async () => {
        const ask = new Alert();
        ask.title = item.title;
        ask.message = (daysUntil(item.due) ?? 0) < 0
          ? "Mark this as done? It's past due, so it can't be restored later."
          : "Mark this as done? You can restore it in the tracker until its due date passes.";
        ask.addAction("Mark Done");
        ask.addCancelAction("Cancel");
        if ((await ask.presentAlert()) !== 0) return;
        let saved = false;
        try {
          saved = (await call("done", { id: item.id })).ok;
        } catch (e) {}
        if (saved) {
          data.items = data.items.filter((x) => x.id !== item.id);
          files.writeString(cachePath, JSON.stringify(data));
          fill();
          table.reload();
        } else {
          const oops = new Alert();
          oops.title = "That didn't save";
          oops.message = "Check your internet and try again.";
          oops.addCancelAction("OK");
          await oops.presentAlert();
        }
      };
      table.addRow(row);
    }
  }

  fill();
  await table.present();
}

const data = await load();
if (config.runsInWidget || config.runsInAccessoryWidget) {
  Script.setWidget(buildWidget(data, config.widgetFamily || "small"));
} else {
  await showList(data);
}
Script.complete();
