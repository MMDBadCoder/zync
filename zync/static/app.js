"use strict";
const $ = (id) => document.getElementById(id);
const all = (q) => [...document.querySelectorAll(q)];
const node = (tag, text, cls = "") => {
  let n = document.createElement(tag);
  n.textContent = text;
  n.className = cls;
  return n;
};
if (location.hash) history.replaceState(null, "", "/");
let dictionary = [],
  ticket = null;
function drawWords() {
  const list = $("dictionary");
  list.replaceChildren();
  if (!dictionary.length) list.append(node("p", "No words saved yet."));
  dictionary.forEach((word, index) => {
    const row = node("div", "", "wordRow"),
      text = node("span", word),
      button = node("button", "Remove");
    text.dir = "auto";
    button.onclick = () => {
      dictionary.splice(index, 1);
      dirty = true;
      drawWords();
    };
    row.append(text, node("code", "*".repeat([...word].length)), button);
    list.append(row);
  });
}
function addWord() {
  const value = $("newWord").value.trim();
  if (!value) return;
  if (!dictionary.includes(value)) dictionary.push(value);
  $("newWord").value = "";
  dirty = true;
  drawWords();
}
$("addWord").onclick = addWord;
$("newWord").onkeydown = (e) => {
  if (e.key === "Enter" && !e.isComposing) addWord();
};
$("cancelCleanup").onclick = () => $("reviewBox").close();
$("confirmCleanup").onclick = () => {
  $("reviewBox").close();
  api("cleanup");
};
function showWindow() {
  try {
    const today = new Intl.DateTimeFormat("sv-SE", {
      timeZone: $("zone").value,
    }).format(new Date());
    $("windowLabel").textContent =
      shift(today, -$("past").valueAsNumber) +
      " through " +
      shift(today, $("future").valueAsNumber) +
      " · inclusive";
  } catch {
    $("windowLabel").textContent = "Check dates and time zone.";
  }
}
for (const id of ["past", "future", "zone"]) $(id).oninput = showWindow;
let config,
  events = [],
  mode = "week",
  full = false,
  busy = false,
  loaded = null,
  chosen = "",
  dirty = false;
const weekdays = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const opts = {
  title: "Event title (otherwise Busy)",
  location: "Location",
  description: "Description",
  guests: "Attendee addresses in description",
  skipDeclined: "Skip meetings I declined",
  organizer: "Organizer in description",
  link: "URL in description",
  allDay: "Include all-day events",
  availability: "Preserve free / busy",
};
function check(parent, id, text, value, checked = false) {
  const l = node("label", ""),
    i = node("input", "");
  i.type = "checkbox";
  i.id = id;
  i.value = value;
  i.checked = checked;
  l.append(i, " " + text);
  $(parent).append(l);
}
[5, 6, 0, 1, 2, 3, 4].forEach((i) => check("days", "d" + i, weekdays[i], i));
Object.entries(opts).forEach(([k, v]) => check("toggles", k, v, k));
for (let z of Intl.supportedValuesOf?.("timeZone") || [])
  $("zones").append(node("option", z));
function page(name) {
  if (dirty && (name === "Words" || !$("Words").hidden)) {
    $("notice").textContent = "Save your changes before switching pages.";
    return;
  }
  all("section").forEach((s) => (s.hidden = s.id !== name));
  all("nav button").forEach((b) =>
    b.classList.toggle("active", b.dataset.page === name),
  );
  $("heading").textContent =
    name === "Fields"
      ? "Event fields"
      : name === "Words"
        ? "Secure words"
        : name;
  if (name === "Calendar" && config && config.selected.length && !dirty)
    navigate(chosen);
  window.scrollTo(0, 0);
}
all("[data-page]").forEach((b) => (b.onclick = () => page(b.dataset.page)));
function fill(c, worker) {
  dictionary = [...c.words];
  $("newWord").value = "";
  drawWords();
  $("worker").textContent = worker
    ? "Background worker running · " + c.zone
    : "Background worker stopped · " + c.zone;

  config = c;
  for (const [k, v] of Object.entries(c)) {
    let el = $(k);
    if (!el) continue;
    if (typeof v === "boolean") el.checked = v;
    else if (typeof v === "string" || typeof v === "number") el.value = v;
  }
  for (let k of ["password", "secret"]) {
    $(k).value = "";
    $(k).placeholder = c[k === "secret" ? "hasSecret" : "hasPassword"]
      ? "Saved ••••••"
      : "";
  }
  $("googleProxy").value = "";
  $("googleProxy").placeholder = c.hasProxy
    ? "Saved ••••••"
    : "socks5://127.0.0.1:1080";
  $("forgetProxy").checked = false;
  $("file").value = "";
  weekdays.forEach((_, i) => ($("d" + i).checked = c.days.includes(i)));
  $("choices").replaceChildren();
  Object.entries(c.calendars).forEach(([url, name], i) =>
    check("choices", "cal" + i, name, url, c.selected.includes(url)),
  );
  $("source").textContent = Object.keys(c.calendars).length
    ? c.selected.length + " of " + Object.keys(c.calendars).length + " selected"
    : "Not connected";
  $("google").textContent = c.target ? "Connected" : "Not connected";
  $("auto").textContent = c.enabled
    ? worker
      ? "Every " + c.interval + " min"
      : "Worker stopped"
    : "Off";
  showWindow();
  $("intro").hidden = !!c.selected.length;
  dirty = false;
}
function values() {
  let result = {};
  for (let k of [
    ...Object.keys(config),
    "password",
    "secret",
    "googleProxy",
    "forgetProxy",
  ]) {
    let el = $(k);
    if (!el || !["INPUT", "SELECT"].includes(el.tagName)) continue;
    result[k] =
      el.type === "checkbox"
        ? el.checked
        : el.type === "number"
          ? el.valueAsNumber
          : el.value;
  }
  result.selected = all("#choices input:checked").map((i) => i.value);
  result.days = all("#days input:checked").map((i) => Number(i.value));
  return result;
}
function day(d) {
  return new Intl.DateTimeFormat("sv-SE", { timeZone: config.zone }).format(d);
}
function shift(iso, n) {
  const d = new Date(iso + "T00:00Z");
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}
function saturday(iso) {
  return shift(iso, -((new Date(iso + "T00:00Z").getUTCDay() + 1) % 7));
}
function formatDate(iso, opts, persian = true) {
  return new Intl.DateTimeFormat(persian ? "en-u-ca-persian" : "en-GB", {
    timeZone: "UTC",
    ...opts,
  }).format(new Date(iso + "T00:00Z"));
}
const jalali = (d) =>
  formatDate(d, { month: "long", day: "numeric", year: "numeric" }).replace(
    / AP$/,
    "",
  );
const gregorian = (d) =>
  formatDate(d, { month: "short", day: "numeric" }, false);
const hhmm = (m) =>
  String(Math.floor(m / 60)).padStart(2, "0") +
  ":" +
  String(m % 60).padStart(2, "0");
function localTime(instant) {
  const date = new Date(instant);
  const time = date.toLocaleTimeString("en-GB", {
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
    timeZone: config.zone,
  });
  return {
    iso: day(date),
    minute: Number(time.slice(0, 2)) * 60 + Number(time.slice(3)),
  };
}
function segments(d) {
  const result = [];
  events.forEach((event, index) => {
    if (event.start.date) {
      if (event.start.date <= d && d < event.end.date)
        result.push({ event, index, all: true, label: "All day", start: -1 });
      return;
    }
    const a = localTime(event.start.dateTime),
      b = localTime(event.end.dateTime);
    if (d < a.iso || d > b.iso || (d === b.iso && !b.minute)) return;
    const start = d === a.iso ? a.minute : 0,
      end = d === b.iso ? b.minute : 1440;
    result.push({
      event,
      index,
      start,
      end: Math.max(end, start + 1),
      label: hhmm(start) + "–" + hhmm(end),
    });
  });
  return result.sort((a, b) => a.start - b.start || b.end - a.end);
}
// Assign side-by-side lanes only within a connected group of overlapping blocks.
function arrange(items) {
  let active = [],
    group = [],
    max = 0;
  function flush() {
    for (const item of group) item.width = 100 / max;
    group = [];
    max = 0;
  }
  for (const item of items) {
    active = active.filter((x) => x.visualEnd > item.start);
    if (!active.length) flush();
    let lane = 0;
    while (active.some((x) => x.lane === lane)) lane++;
    item.lane = lane;
    item.visualEnd = Math.min(1440, Math.max(item.end, item.start + 25));
    active.push(item);
    group.push(item);
    max = Math.max(max, lane + 1);
  }
  flush();
}
function card(item, d, kind) {
  const { event: e, label, index } = item;
  const button = node("button", "", kind + " hue" + (index % 4));
  button.title = label + " · " + e.summary;
  button.setAttribute("aria-label", button.title);
  button.append(node("span", e.summary));
  if (!item.all || kind === "agendaItem") button.append(node("small", label));
  button.onclick = () => {
    $("eventTitle").textContent = e.summary;
    $("eventText").textContent = [
      jalali(d) + " · " + gregorian(d),
      label + " · " + config.zone,
      e.location,
      e.description,
    ]
      .filter(Boolean)
      .join("\n\n");
    $("detail").showModal();
  };
  return button;
}
function drawClock() {
  $("nowLine")?.remove();
  if (!config) return;
  const now = localTime(Date.now()),
    column = $("col-" + now.iso);
  if (!column) return;
  const start = Number(column.dataset.start),
    end = Number(column.dataset.end);
  if (now.minute < start || now.minute >= end) return;
  const line = node("div", "");
  line.id = "nowLine";
  line.style.top = ((now.minute - start) * 100) / (end - start) + "%";
  column.append(line);
}
setInterval(drawClock, 30000);
function render() {
  const today = day(new Date());
  if (!chosen) chosen = today;
  const first = mode === "week" ? saturday(chosen) : chosen;
  const dates = Array.from({ length: mode === "week" ? 7 : 1 }, (_, i) =>
    shift(first, i),
  );
  const groups = dates.map(segments);
  const timed = groups.flat().filter((x) => !x.all);
  const begin = full
    ? 0
    : Math.min(8, ...timed.map((x) => Math.floor(x.start / 60)));
  const finish = full
    ? 24
    : Math.max(18, ...timed.map((x) => Math.ceil(x.end / 60)));
  $("range").textContent =
    jalali(first) + (mode === "week" ? " – " + jalali(dates[6]) : "");
  $("info").textContent =
    config.zone +
    "   ·   " +
    (loaded === saturday(chosen)
      ? new Set(groups.flat().map((x) => x.index)).size +
        " events   ·   Zimbra preview"
      : "No preview loaded");
  for (const name of ["week", "day"])
    $(name).setAttribute("aria-pressed", mode === name);
  $("hours").textContent = full ? "Fit events" : "24 hours";
  const grid = $("grid"),
    agenda = $("agenda");
  grid.replaceChildren();
  agenda.replaceChildren();
  $("planner").classList.toggle("single", mode === "day");
  agenda.hidden = mode !== "day";
  if (mode === "day") {
    agenda.append(
      node("h3", "Day plan"),
      node("p", groups[0].length + " events"),
    );
    groups[0].forEach((x) => agenda.append(card(x, first, "agendaItem")));
  }
  grid.style.setProperty("--span", full ? 10 : finish - begin);
  grid.style.gridTemplateColumns =
    "54px repeat(" + dates.length + ",minmax(0,1fr))";
  grid.append(node("div", "Hour", "axis"));
  dates.forEach((d, i) => {
    const head = node(
      "button",
      "",
      "dayHead" + (d === today ? " current" : ""),
    );
    head.append(
      node(
        "span",
        formatDate(d, { weekday: "short" }) +
          " " +
          formatDate(d, { day: "numeric" }),
      ),
      node("small", gregorian(d)),
    );
    head.title = "View " + jalali(d);
    head.onclick = () => navigate(d, "day");
    grid.append(head);
  });
  grid.append(node("div", "All day", "axis"));
  dates.forEach((d, i) => {
    const row = node("div", "", "allDay");
    groups[i]
      .filter((x) => x.all)
      .forEach((x) => row.append(card(x, d, "banner")));
    grid.append(row);
  });
  const time = node("div", "", "ticks");
  for (let h = begin; h < finish; h++) time.append(node("div", hhmm(h * 60)));
  grid.append(time);
  dates.forEach((d, i) => {
    const col = node("div", "", "timeCol" + (d === today ? " current" : ""));
    col.id = "col-" + d;
    col.dataset.start = begin * 60;
    col.dataset.end = finish * 60;
    const blocks = groups[i].filter((x) => !x.all);
    arrange(blocks);
    for (const item of blocks) {
      const b = card(item, d, "block");
      b.style.left = "calc(" + item.lane * item.width + "% + 2px)";
      b.style.width = "calc(" + item.width + "% - 4px)";
      b.style.top =
        ((item.start - begin * 60) * 100) / ((finish - begin) * 60) + "%";
      b.style.height =
        "calc(" +
        ((item.visualEnd - item.start) * 100) / ((finish - begin) * 60) +
        "% - 1px)";
      col.append(b);
    }
    grid.append(col);
  });
  drawClock();
}
function navigate(date, view = mode) {
  if (!config || busy) return;
  if (dirty) {
    $("notice").textContent = "Save changes before navigating.";
    return;
  }
  mode = view;
  chosen = date;
  if (loaded !== saturday(date)) {
    events = [];
    loaded = null;
    render();
    if (config.selected.length) api("preview");
  } else render();
}
$("week").onclick = () => navigate(chosen, "week");
$("day").onclick = () => navigate(chosen, "day");
$("back").onclick = () => navigate(shift(chosen, mode === "week" ? -7 : -1));
$("next").onclick = () => navigate(shift(chosen, mode === "week" ? 7 : 1));
$("today").onclick = () => navigate(day(new Date()));
$("hours").onclick = () => {
  full = !full;
  render();
};
$("closeDetail").onclick = () => $("detail").close();
$("file").onchange = async () => {
  try {
    let json = JSON.parse(await $("file").files[0].text()).installed;
    if (!json?.client_id || !json.client_secret) throw Error();
    $("client").value = json.client_id;
    $("secret").value = json.client_secret;
  } catch {
    $("notice").textContent = "Choose a Google Desktop OAuth JSON file.";
  }
};
document.oninput = () => (dirty = true);
async function api(action) {
  let saving = ["save", "discover", "connect", "words"].includes(action);
  if (dirty && !saving) {
    $("notice").textContent = "Save your changes first.";
    return;
  }
  if (
    action === "disconnect" &&
    !confirm(
      "Forget Google credentials? Reconnecting will create a new calendar.",
    )
  )
    return;
  if (
    action === "sync" &&
    !confirm("Apply saved settings to the Zync Google calendar now?")
  )
    return;
  if (busy) return;
  busy = true;
  if (action === "words") addWord();
  let body =
    action === "words"
      ? { words: dictionary }
      : action === "cleanup"
        ? { ticket }
        : saving
          ? values()
          : action === "preview"
            ? { date: chosen }
            : {};
  all("button,input,select").forEach((b) => (b.disabled = true));
  $("notice").textContent = "Working…";
  try {
    let response = await fetch("/api/" + action, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Zync": "dashboard",
      },
      body: JSON.stringify(body),
    });
    if (response.status === 403)
      throw Error("Use the 127.0.0.1 dashboard URL and reload this page.");
    let data = await response.json();
    if (data.error) throw Error(data.error);
    if (data.redirect) {
      location.href = data.redirect;
      return;
    }
    fill(data.config, data.worker);
    if (data.cleanup) {
      const x = data.cleanup;
      ticket = x.ticket;
      $("cleanupList").replaceChildren(
        ...x.details.map((text) => node("div", text, "entry")),
      );
      $("cleanupText").textContent =
        x.count +
        " unchanged copies start between " +
        x.first +
        " and " +
        x.last +
        " inclusive (" +
        x.zone +
        "). " +
        x.skipped +
        " protected copies skipped.";
      $("confirmCleanup").hidden = !x.count;
      $("confirmCleanup").textContent = "Delete " + x.count + " copies";
      $("reviewBox").showModal();
    }
    $("history").replaceChildren(
      ...data.history.map(([t, msg]) =>
        node("div", new Date(t * 1000).toLocaleString() + "   " + msg, "entry"),
      ),
    );
    if (!data.history.length) $("history").textContent = "No syncs yet.";
    if (saving || action === "state") {
      events = [];
      loaded = null;
      chosen = day(new Date());
    }
    if (data.events) {
      events = data.events;
      loaded = data.week;
    }
    render();
    $("notice").textContent = data.message || (saving ? "Settings saved." : "");
  } catch (e) {
    $("notice").textContent = e.message;
    if (action === "cleanup")
      $("notice").textContent +=
        " Refresh the dashboard and check History before retrying.";
  } finally {
    busy = false;
    all("button,input,select").forEach((b) => (b.disabled = false));
  }
}
all("[data-act]").forEach((b) => (b.onclick = () => api(b.dataset.act)));
page("Calendar");
api("state").then(() => {
  if (config?.selected.length) navigate(chosen);
});
