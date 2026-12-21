"use strict";
const $ = (id) => document.getElementById(id);
const all = (q) => [...document.querySelectorAll(q)];
const node = (tag, text, cls = "") => {
  let n = document.createElement(tag);
  n.textContent = text;
  n.className = cls;
  return n;
};
if (location.hash) {
  sessionStorage.zync = location.hash.slice(1);
  history.replaceState(null, "", "/");
}
let config,
  events = [],
  month,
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
weekdays.forEach((v, i) => check("days", "d" + i, v, i));
Object.entries(opts).forEach(([k, v]) => check("toggles", k, v, k));
for (let z of Intl.supportedValuesOf?.("timeZone") || [])
  $("zones").append(node("option", z));
function page(name) {
  all("section").forEach((s) => (s.hidden = s.id !== name));
  all("nav button").forEach((b) =>
    b.classList.toggle("active", b.dataset.page === name),
  );
  $("heading").textContent = name === "Fields" ? "Event fields" : name;
  window.scrollTo(0, 0);
}
all("[data-page]").forEach((b) => (b.onclick = () => page(b.dataset.page)));
function fill(c) {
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
  $("auto").textContent = c.enabled ? "Every " + c.interval + " min" : "Off";
  $("intro").hidden = !!c.selected.length;
  dirty = false;
}
function values() {
  let result = {};
  for (let k of [...Object.keys(config), "password", "secret"]) {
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
function key(d) {
  return d.toISOString().slice(0, 10);
}
function render() {
  let today = day(new Date());
  if (!month) month = new Date(today.slice(0, 7) + "-01T00:00:00Z");
  $("month").textContent = month.toLocaleDateString("en", {
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  });
  let grid = $("grid");
  grid.replaceChildren(...weekdays.map((w) => node("span", w)));
  let cursor = new Date(month);
  cursor.setUTCDate(1 - ((month.getUTCDay() + 6) % 7));
  const agenda = $("agenda");
  agenda.replaceChildren();
  const list = events.map((e) => {
    const time = e.start.dateTime;
    return {
      e,
      from: e.start.date || day(new Date(time)),
      to: day(
        new Date(Date.parse(e.end.dateTime || e.end.date + "T00:00Z") - 1),
      ),
      label: time
        ? new Date(time).toLocaleTimeString("en-GB", {
            hour: "2-digit",
            minute: "2-digit",
            timeZone: config.zone,
          })
        : "All day",
    };
  });
  for (let i = 0; i < 42; i++, cursor.setUTCDate(cursor.getUTCDate() + 1)) {
    let date = key(cursor),
      cell = node("button", cursor.getUTCDate());
    cell.classList.toggle(
      "other",
      cursor.getUTCMonth() !== month.getUTCMonth(),
    );
    cell.classList.toggle("now", date === today);
    cell.classList.toggle("chosen", date === chosen);
    let matches = list.filter(
      (x) =>
        x.from <= date && (x.e.end.date ? date < x.e.end.date : date <= x.to),
    );
    matches
      .slice(0, 2)
      .forEach((x) => cell.append(node("em", x.label + " " + x.e.summary)));
    if (matches.length > 2) cell.append("+" + (matches.length - 2) + " more");
    cell.onclick = () => {
      chosen = date;
      render();
      agenda.scrollIntoView({ block: "nearest" });
    };
    if (date === chosen) {
      agenda.append(node("h3", date + " · " + matches.length + " events"));
      matches.forEach((x) =>
        agenda.append(
          node(
            "div",
            [x.label + "  " + x.e.summary, x.e.location, x.e.description]
              .filter(Boolean)
              .join("\n"),
            "entry",
          ),
        ),
      );
    }
    grid.append(cell);
  }
}
$("back").onclick = () => {
  month.setUTCMonth(month.getUTCMonth() - 1);
  render();
};
$("next").onclick = () => {
  month.setUTCMonth(month.getUTCMonth() + 1);
  render();
};
$("today").onclick = () => {
  month = null;
  chosen = day(new Date());
  render();
};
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
  let saving = ["save", "discover", "connect"].includes(action);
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
  let body = saving ? values() : {};
  all("button,input,select").forEach((b) => (b.disabled = true));
  $("notice").textContent = "Working…";
  try {
    let response = await fetch("/api/" + action, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Zync": sessionStorage.zync || "",
      },
      body: JSON.stringify(body),
    });
    if (response.status === 403)
      throw Error("Open the private URL printed by zync dashboard.");
    let data = await response.json();
    if (data.error) throw Error(data.error);
    if (data.redirect) {
      location.href = data.redirect;
      return;
    }
    fill(data.config);
    $("history").replaceChildren(
      ...data.history.map(([t, msg]) =>
        node("div", new Date(t * 1000).toLocaleString() + "   " + msg, "entry"),
      ),
    );
    if (!data.history.length) $("history").textContent = "No syncs yet.";
    if (saving || action === "state") {
      events = [];
      $("info").textContent =
        "Load a preview to see events in your saved sync window.";
    }
    if (data.events) {
      events = data.events.sort((a, b) =>
        (a.start.date || a.start.dateTime).localeCompare(
          b.start.date || b.start.dateTime,
        ),
      );
      $("info").textContent =
        events.length +
        " events · " +
        config.zone +
        " · " +
        config.past +
        " days back, today and " +
        config.future +
        " days ahead";
    }
    render();
    $("notice").textContent = data.message || (saving ? "Settings saved." : "");
  } catch (e) {
    $("notice").textContent = e.message;
  } finally {
    all("button,input,select").forEach((b) => (b.disabled = false));
  }
}
all("[data-act]").forEach((b) => (b.onclick = () => api(b.dataset.act)));
page("Calendar");
api("state");
