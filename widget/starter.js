// Assignment Tracker widget for Scriptable (iPhone and iPad)
// Get your own copy from the Widget button in the tracker. A shared copy won't work.
// Paste this once. It downloads the newest widget by itself, so you never need to paste it again.

const API = __API_URL__;
const SETUP = __SETUP_KEY__;
const TRACKER = __TRACKER_URL__; // opens when you tap the widget

const files = FileManager.local();
const savedPath = files.joinPath(files.documentsDirectory(), "assignment_tracker_widget.js");

async function download() {
  const req = new Request(API + "/widget.js");
  req.timeoutInterval = 8;
  const code = await req.loadString();
  const whole = code.startsWith("// assignment-tracker-widget") && code.trimEnd().endsWith("// end-of-widget");
  if (req.response.statusCode !== 200 || !whole) throw new Error("bad download");
  return code;
}

async function run(code) {
  const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
  await new AsyncFunction("API", "SETUP", "TRACKER", "config", "Script", "args", code)(API, SETUP, TRACKER, config, Script, args);
}

const saved = files.fileExists(savedPath) ? files.readString(savedPath) : "";
let newest = "";
try {
  newest = await download();
} catch (e) {}

try {
  if (!newest && !saved) throw new Error("Can't connect. Check your internet, then try again.");
  await run(newest || saved);
  if (newest && newest !== saved) files.writeString(savedPath, newest);
} catch (e) {
  // If an update has a problem, go back to the last version that worked on this device
  if (newest && saved && newest !== saved) {
    await run(saved);
  } else if (config.runsInApp) {
    throw e;
  } else {
    const w = new ListWidget();
    w.addText(newest || saved ? "The widget had a problem. It will try again soon." : e.message);
    w.refreshAfterDate = new Date(Date.now() + 15 * 60 * 1000);
    Script.setWidget(w);
  }
}
Script.complete();
