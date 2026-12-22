// assignment-tracker-widget
// The real widget. Phones download this file from the widget server each time they refresh
// (see widget/starter.js), so merging a change here updates everyone's widget.
// The starter provides API, SETUP, TRACKER, config, Script, and args.
// Keep the first line and the last line: the starter uses them to spot a broken download.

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

function clock(mins) {
  return ((Math.floor(mins / 60) + 11) % 12) + 1 + ":" + String(mins % 60).padStart(2, "0");
}

function dayName(day) {
  const type = day.type.replace(/^X Day ?/, "");
  return day.letter + " Day" + (type && type !== "Daily" ? ", " + type : "");
}

// Which school day to show, and where we are in it
function schoolNow(data) {
  const days = data.schedule || [];
  const now = new Date();
  const mins = now.getHours() * 60 + now.getMinutes();
  const day = days.find((d) => {
    const away = daysUntil(d.date);
    return d.blocks.length && (away > 0 || (away === 0 && mins < d.blocks[d.blocks.length - 1].end));
  });
  if (!day) return null;
  const away = daysUntil(day.date);
  const today = away === 0;
  const left = today ? day.blocks.filter((b) => b.end > mins) : day.blocks;
  const current = today && left[0].start <= mins ? left[0] : null;
  const next = current ? left[1] : left[0];
  const started = today && mins >= day.blocks[0].start;
  return { day, today, left, current, next, started, when: today ? "Today" : dueLabel(day.date) };
}

// iOS only allows about 40 to 70 refreshes a day. Use most of them after school, when homework
// changes, plus one at each bell, and none overnight.
function nextRefresh(data) {
  const now = new Date();
  const at = (h, m, s) => new Date(now.getFullYear(), now.getMonth(), now.getDate(), h, m, s);
  if (now.getHours() >= 23) return at(24, 0, 5);
  if (now.getHours() < 6) return at(6, 0, 0);
  const afterSchool = now.getHours() >= 14 && now.getHours() < 21;
  let next = new Date(now.getTime() + (afterSchool ? 15 : 30) * 60 * 1000);
  const school = schoolNow(data);
  if (school && school.today) {
    // Be ready right when a class starts or ends
    for (const b of school.left) {
      for (const mins of [b.start, b.end]) {
        const bell = at(0, mins, 5);
        if (bell > now && bell < next) next = bell;
      }
    }
  }
  return next;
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

function buildWidget(data, family, mode) {
  const w = new ListWidget();
  w.refreshAfterDate = nextRefresh(data);
  if (TRACKER) w.url = TRACKER;
  const items = data.items || [];

  if (family.startsWith("accessory")) {
    buildLockScreen(w, data, items, family, mode);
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
  const school = mode === "assignments" ? null : schoolNow(data);
  if (mode === "schedule") {
    buildSchedule(w, school, family, data.offline);
    return w;
  }
  if (!items.length) {
    addCaughtUp(w);
    if (school) addClassStrip(w, school, family === "small");
    return w;
  }

  const head = headline(items);
  if (family === "small") buildSmall(w, items, head, data.offline, school);
  else if (family === "medium") buildMedium(w, items, head, data.offline, school);
  else buildLarge(w, items, head, data.offline, school);
  return w;
}

// "Now" and "Next" classes in one line. Small widgets only have room for one of them.
function addClassStrip(w, school, small) {
  const parts = [];
  if (school.current) parts.push(["Now", school.current.name, "to " + clock(school.current.end)]);
  if (school.next) {
    const label = school.current || school.started ? "Next" : school.when;
    parts.push([label, school.next.name, clock(school.next.start)]);
  }
  const strip = w.addStack();
  strip.centerAlignContent();
  strip.backgroundColor = new Color("#ffffff", 0.12);
  strip.cornerRadius = 9;
  strip.setPadding(5, 9, 5, 9);
  parts.slice(0, small ? 1 : 2).forEach(([label, name, time], n) => {
    if (n) strip.addSpacer(12);
    if (!small) {
      addText(strip, label, Font.boldRoundedSystemFont(11), SOFT);
      strip.addSpacer(5);
    }
    addText(strip, name, Font.semiboldRoundedSystemFont(11), WHITE);
    strip.addSpacer(5);
    addText(strip, time, Font.mediumRoundedSystemFont(11), SOFT);
  });
  strip.addSpacer();
}

function addBlock(parent, block, isNow, size) {
  const row = parent.addStack();
  row.centerAlignContent();
  const bar = row.addStack();
  bar.size = new Size(4, size + 3);
  bar.cornerRadius = 2;
  bar.backgroundColor = block.lunch ? new Color("#94a3b8") : courseColor(block.name.toUpperCase());
  bar.addSpacer();
  row.addSpacer(7);
  addText(row, block.name, isNow ? Font.boldRoundedSystemFont(size) : Font.mediumRoundedSystemFont(size), isNow ? new Color("#fbbf24") : WHITE);
  row.addSpacer(6);
  row.addSpacer();
  addText(row, clock(block.start), Font.mediumRoundedSystemFont(size - 1), isNow ? new Color("#fbbf24") : SOFT);
}

// The whole widget is the class schedule (Parameter: schedule)
function buildSchedule(w, school, family, offline) {
  if (!school) {
    addText(w, "No classes", Font.boldRoundedSystemFont(16), WHITE);
    addText(w, "Nothing on the school calendar yet.", Font.mediumRoundedSystemFont(12), SOFT).lineLimit = 3;
    w.addSpacer();
    return;
  }
  const { day, current, next, left, when } = school;

  if (family === "small") {
    addText(w, when + ", " + day.letter + " Day", Font.semiboldRoundedSystemFont(12), SOFT);
    w.addSpacer();
    const main = current || next;
    const name = addText(w, main.name, Font.heavyRoundedSystemFont(20), WHITE);
    name.lineLimit = 2;
    name.minimumScaleFactor = 0.6;
    addText(w, (current ? "until " + clock(main.end) : "at " + clock(main.start)) + (main.room ? ", " + main.room : ""), Font.semiboldRoundedSystemFont(13), new Color("#fbbf24"));
    w.addSpacer();
    const after = current ? next : left[1];
    addText(w, after ? "Then " + after.name : "Last class", Font.semiboldRoundedSystemFont(12), WHITE);
    if (after) addText(w, "at " + clock(after.start), Font.mediumRoundedSystemFont(11), SOFT);
    return;
  }

  const top = w.addStack();
  top.centerAlignContent();
  addText(top, dayName(day), Font.boldRoundedSystemFont(16), WHITE);
  top.addSpacer(8);
  top.addSpacer();
  if (offline) addIcon(top, "wifi.slash", 13, SOFT);
  else addText(top, when, Font.semiboldRoundedSystemFont(13), SOFT);
  w.addSpacer(family === "medium" ? 7 : 12);

  if (family === "medium") {
    const half = Math.ceil(day.blocks.length / 2);
    // Equal, fixed columns, so one long class name can't squeeze the other side
    const screen = Device.screenSize();
    const width = Math.min(150, Math.floor((Math.min(screen.width, screen.height) - 112) / 2));
    const row = w.addStack();
    [day.blocks.slice(0, half), day.blocks.slice(half)].forEach((blocks, n) => {
      if (n) row.addSpacer(18);
      const list = column(row);
      list.size = new Size(width, 0);
      blocks.forEach((b, i) => {
        if (i) list.addSpacer(5);
        addBlock(list, b, b === current, 12);
      });
    });
  } else {
    day.blocks.forEach((b, i) => {
      if (i) w.addSpacer(10);
      addBlock(w, b, b === current, 14);
    });
  }
  w.addSpacer();
}

function buildSmall(w, items, head, offline, school) {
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
  if (school) {
    w.addSpacer(8);
    addClassStrip(w, school, true);
  } else if (items[1]) {
    w.addSpacer(8);
    addTask(w, items[1], false);
  }
}

function buildMedium(w, items, head, offline, school) {
  const max = school ? 2 : 3;
  const row = w.addStack();
  const left = column(row);
  left.size = new Size(84, 0);
  addHeadline(left, head, 44);
  if (head.extra) addText(left, head.extra, Font.mediumRoundedSystemFont(11), SOFT);
  left.addSpacer();
  if (offline) addIcon(left, "wifi.slash", 13, SOFT);
  else if (items.length > max) addText(left, "+" + (items.length - max) + " more", Font.mediumRoundedSystemFont(11), SOFT);
  row.addSpacer(12);
  const list = column(row);
  list.addSpacer();
  items.slice(0, max).forEach((item, n) => {
    if (n) list.addSpacer(11);
    addTask(list, item, true);
  });
  list.addSpacer();
  if (school) {
    w.addSpacer(6);
    addClassStrip(w, school, false);
  }
}

function buildLarge(w, items, head, offline, school) {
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
  const tall = Device.screenSize().height >= 800; // smaller iPhones have shorter widgets
  const max = school ? 3 : tall ? 6 : 5;
  items.slice(0, max).forEach((item, n) => {
    if (n) w.addSpacer(school ? 9 : 12);
    addTask(w, item, true);
  });
  if (school) {
    w.addSpacer();
    const title = w.addStack();
    addText(title, dayName(school.day), Font.boldRoundedSystemFont(13), WHITE);
    title.addSpacer(8);
    title.addSpacer();
    addText(title, school.when, Font.semiboldRoundedSystemFont(12), SOFT);
    for (const b of school.left.slice(0, tall ? 5 : 4)) {
      w.addSpacer(5);
      addBlock(w, b, b === school.current, 12);
    }
    return;
  }
  w.addSpacer();
  if (items.length > max) addText(w, "+" + (items.length - max) + " more", Font.mediumRoundedSystemFont(12), SOFT);
}

// Lock Screen widgets take their colors from the wallpaper, so only the text is set here
function buildLockScreen(w, data, items, family, mode) {
  if (!data.linked) {
    addText(w, family === "accessoryCircular" ? "?" : notReady(data), Font.systemFont(12)).lineLimit = 3;
    return;
  }
  if (mode === "schedule") {
    const school = schoolNow(data);
    const main = school && (school.current || school.next);
    if (!main) addText(w, "No classes", Font.systemFont(12));
    else if (family === "accessoryInline") addText(w, main.name + " " + (school.current ? "to " + clock(main.end) : clock(main.start)), Font.systemFont(12));
    else if (family === "accessoryCircular") {
      w.addAccessoryWidgetBackground = true;
      addText(w, school.day.letter, Font.heavyRoundedSystemFont(22)).centerAlignText();
      addText(w, "day", Font.mediumRoundedSystemFont(10)).centerAlignText();
    } else {
      addText(w, main.name, Font.boldRoundedSystemFont(13));
      addText(w, school.current ? "until " + clock(main.end) : school.when + " at " + clock(main.start), Font.regularRoundedSystemFont(12));
      if (school.current && school.next) addText(w, "Next: " + school.next.name, Font.regularRoundedSystemFont(12));
    }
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

// Running the script inside Scriptable shows the full list and the schedule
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
    const school = schoolNow(data);
    if (school) {
      const title = new UITableRow();
      title.isHeader = true;
      title.height = 60;
      title.addText(dayName(school.day), school.when);
      table.addRow(title);
      for (const b of school.day.blocks) {
        const row = new UITableRow();
        row.addText(b.name + (b === school.current ? " (now)" : ""), clock(b.start) + " to " + clock(b.end) + (b.room ? ", " + b.room : ""));
        table.addRow(row);
      }
    }
  }

  fill();
  await table.present();
}

const data = await load();
if (config.runsInWidget || config.runsInAccessoryWidget) {
  const mode = String(args.widgetParameter || "").trim().toLowerCase();
  Script.setWidget(buildWidget(data, config.widgetFamily || "small", mode));
} else {
  await showList(data);
}
// The starter calls Script.complete() after it has saved this version
// end-of-widget
