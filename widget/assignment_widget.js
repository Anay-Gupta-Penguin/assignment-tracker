// Assignment Tracker widget for Scriptable (iPhone and iPad)
// Get your own copy from the Widget button in the tracker. A shared copy won't work.

const API = __API_URL__;
const SETUP = __SETUP_KEY__;

const DEVICE_KEY = "assignment_tracker_device";
const SETUP_USED = "assignment_tracker_setup";
const files = FileManager.local();
const cachePath = files.joinPath(files.documentsDirectory(), "assignment_tracker.json");

const BG = Color.dynamic(new Color("#eef2f7"), new Color("#0f172a"));
const INK = Color.dynamic(new Color("#0f172a"), new Color("#f8fafc"));
const MUTED = Color.dynamic(new Color("#475569"), new Color("#94a3b8"));
const LATE = Color.dynamic(new Color("#be123c"), new Color("#fb7185"));
const ACCENT = Color.dynamic(new Color("#4338ca"), new Color("#a5b4fc"));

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

function addText(parent, text, font, color) {
  const t = parent.addText(text);
  t.font = font;
  if (color) t.textColor = color;
  t.lineLimit = 1;
  return t;
}

function notReady(data) {
  return data.offline ? "Can't connect. Check your internet." : "Get a new script from the Widget button in the tracker.";
}

function buildWidget(data, family) {
  const w = new ListWidget();
  w.refreshAfterDate = new Date(Date.now() + 30 * 60 * 1000);
  const lock = family.startsWith("accessory");
  const items = data.items || [];

  if (!data.linked) {
    if (!lock) w.backgroundColor = BG;
    addText(w, "Assignments", Font.boldSystemFont(13), lock ? null : INK);
    addText(w, notReady(data), Font.systemFont(12), lock ? null : MUTED).lineLimit = 4;
    return w;
  }

  if (family === "accessoryInline") {
    addText(w, summary(items), Font.systemFont(12));
    return w;
  }
  if (family === "accessoryCircular") {
    const soon = items.filter((i) => daysUntil(i.due) !== null && daysUntil(i.due) <= 0).length;
    addText(w, String(soon), Font.boldSystemFont(22)).centerAlignText();
    addText(w, "due", Font.systemFont(10)).centerAlignText();
    return w;
  }
  if (family === "accessoryRectangular") {
    addText(w, summary(items), Font.boldSystemFont(13));
    for (const i of items.slice(0, 2)) addText(w, i.title, Font.systemFont(12));
    return w;
  }

  const small = family === "small";
  const max = small ? 3 : family === "medium" ? 4 : 10;
  w.backgroundColor = BG;
  w.setPadding(14, 14, 12, 14);

  const late = items.some((i) => daysUntil(i.due) !== null && daysUntil(i.due) < 0);
  addText(w, summary(items) + (data.offline ? " (offline)" : ""), Font.boldSystemFont(small ? 13 : 15), late ? LATE : ACCENT).minimumScaleFactor = 0.7;
  w.addSpacer(7);

  for (const i of items.slice(0, max)) {
    const color = (daysUntil(i.due) ?? 0) < 0 ? LATE : MUTED;
    if (small) {
      addText(w, i.title, Font.semiboldSystemFont(12), INK);
      addText(w, dueLabel(i.due) || "No due date", Font.systemFont(10), color);
    } else {
      const row = w.addStack();
      row.centerAlignContent();
      addText(row, i.title, Font.semiboldSystemFont(13), INK);
      row.addSpacer();
      addText(row, dueLabel(i.due), Font.mediumSystemFont(12), color);
    }
    w.addSpacer(small ? 3 : 6);
  }
  if (!items.length) addText(w, "You're all caught up.", Font.systemFont(13), MUTED);
  w.addSpacer();
  if (!small && items.length > max) addText(w, "+" + (items.length - max) + " more", Font.systemFont(11), MUTED);
  return w;
}

// Opening the script (or tapping the widget) shows the full list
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
