const $ = (id) => document.getElementById(id);
let state = null, skew = 0, loading = false, pinged = 0;

class HttpError extends Error { constructor(status, message) { super(message); this.status = status; } }

async function api(path, body) {
  const options = { headers: { "x-azan": "1" }, credentials: "same-origin" };
  if (body) {
    options.method = "POST";
    options.body = JSON.stringify(body);
    options.headers["content-type"] = "application/json";
    // CloudFront signs requests to the API and needs the body's hash to do it.
    const hash = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(options.body));
    options.headers["x-amz-content-sha256"] = [...new Uint8Array(hash)].map((b) => b.toString(16).padStart(2, "0")).join("");
  }
  let response;
  try { response = await fetch("/api/" + path, options); }
  catch { throw new HttpError(0, "Can't connect. Check your internet connection."); }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new HttpError(response.status, data.error || "Something went wrong. Try again in a minute.");
  return data;
}

const show = (id) => { for (const m of ["loading", "login", "home"]) $(m).hidden = m !== id; };
const now = () => Date.now() + skew;
const clock = (at) => new Intl.DateTimeFormat("en-CA", { timeZone: state.timezone, hour: "numeric", minute: "2-digit" }).format(new Date(at));
const names = (ids) => new Intl.ListFormat("en").format(ids.map((id) => state.speakers.find((s) => s.id === id)?.name || "a speaker"));
const el = (tag, text, cls) => { const e = document.createElement(tag); if (text) e.textContent = text; if (cls) e.className = cls; return e; };

function notice(text) { $("notice").textContent = text || ""; $("notice").hidden = !text; }

function describe(p) {
  const n = p.speakers.length, extra = p.extra.length ? `. Also sent to ${names(p.extra)}` : "";
  switch (p.status) {
    case "reached":
      // "Sent to all 2 speakers" would hide an unexpected one, so name it.
      if (p.extra.length) return [`Sent to ${names(p.speakers.filter((s) => !p.extra.includes(s)))}, and also ${names(p.extra)}`, "bad"];
      return [`Sent to ${n === 1 ? names(p.speakers) : `all ${n} speakers`}`, "good"];
    case "partial": return [`Didn't reach ${names(p.missing)}${extra}`, "bad"];
    case "silent": return ["No speaker responded", "bad"];
    case "failed": return ["Couldn't contact Alexa", "bad"];
    case "missed": return ["Didn't run", "bad"];
    case "skipped": return ["Skipped"];
    case "starting": return ["Starting now"];
    case "unscheduled": return ["Not scheduled yet", "bad"];
    default: return [p.on ? "" : "Switched off"];
  }
}

function makeSwitch(label, on, change) {
  const b = el("button", "", "switch");
  b.type = "button"; b.setAttribute("role", "switch"); b.setAttribute("aria-label", label); b.setAttribute("aria-checked", on);
  b.onclick = () => change(b);
  return b;
}

async function toggle(button, path, body) {
  const on = button.getAttribute("aria-checked") !== "true";
  button.setAttribute("aria-checked", on); button.disabled = true;
  try { await api(path, { ...body, on }); await load(); }
  catch (err) { button.setAttribute("aria-checked", !on); failed(err); }
  finally { button.disabled = false; }
}

function render() {
  $("next-name").textContent = state.next.name;
  $("next-time").textContent = clock(state.next.at) + (state.next.on ? "" : ", switched off");
  const past = state.prayers.filter((p) => Date.parse(p.at) <= now());
  $("sky").dataset.sky = past.length ? past.at(-1).name : "Isha";

  $("prayers").replaceChildren(...state.prayers.map((p) => {
    const li = el("li", "", p.on ? "" : "off"), text = el("div"), [note, tone] = describe(p);
    text.append(el("strong", p.name)); if (note) text.append(el("span", note, tone));
    const time = el("time", clock(p.at)); time.dateTime = p.at;
    li.append(text, time, makeSwitch(`${p.name} adhan`, p.on, (b) => toggle(b, "prayer", { prayer: p.name })));
    return li;
  }));

  const done = [...state.past, ...state.prayers.filter((p) => !["upcoming", "starting", "unscheduled"].includes(p.status)).map((p) => ({ ...p, date: "today" }))];
  const problems = done.filter((p) => ["partial", "silent", "failed", "missed"].includes(p.status) || p.extra.length);
  const played = done.filter((p) => p.status !== "skipped").length;
  $("week-summary").textContent = !played ? "Nothing to show yet." : !problems.length ? `All ${played} adhans went to the right speakers.`
    : `${played - problems.length} of ${played} adhans went to the right speakers.`;
  $("week").replaceChildren(...problems.map((p) => {
    const li = el("li"), text = el("div"), [note, tone] = describe(p);
    const day = p.date === "today" ? "Today" : new Intl.DateTimeFormat("en-CA", { weekday: "long", month: "short", day: "numeric", timeZone: "UTC" }).format(new Date(p.date + "T12:00Z"));
    text.append(el("strong", `${p.name}, ${day}`), el("span", note, tone)); li.append(text); return li;
  }));

  $("test-mode").setAttribute("aria-checked", state.test_until > 0);
  $("mode-note").textContent = state.test_until ? `On until ${clock(state.test_until * 1000)}` : "Routines you run by hand play the ping, for 10 minutes";
  const t = state.last_test;
  if (t && !pinged) $("test-result").textContent = `Last ping at ${clock(t.at * 1000)}: ${t.speakers.length ? "sent to " + names(t.speakers) : "no speaker responded"}.`;

  $("speakers").replaceChildren(...state.speakers.map((s) => {
    const li = el("li"), text = el("div"), rename = el("button", s.named ? "Rename" : "Name it", "link");
    text.append(el("strong", s.name), el("span", s.fajr && s.other ? "All prayers" : s.fajr ? "Fajr" : s.other ? "Dhuhr to Isha" : "Not used regularly"));
    rename.setAttribute("aria-label", `Rename ${s.name}`);
    rename.onclick = () => { $("rename-form").dataset.id = s.id; $("speaker-name").value = s.named ? s.name : ""; $("rename").showModal(); };
    li.append(text, rename); return li;
  }));
  $("updated").textContent = `${state.city}, updated ${clock(now())}`;
  tick();
}

// Worked out on the phone, so the button is there the moment the app opens.
function playing() {
  if (state.manual_until * 1000 > now()) return state.manual_until - 250;
  const p = state.prayers.find((p) => p.on && p.status !== "skipped" && now() >= Date.parse(p.at) && now() < Date.parse(p.at) + state.play_window * 1000);
  return p ? Date.parse(p.at) / 1000 : 0;
}

function showStop() {
  const since = playing(), stopped = since && state.stopped_at >= since;
  $("stop-bar").hidden = !since;
  if ($("stop").disabled) return;
  $("stop").textContent = stopped ? "Stop again" : "Stop the azan";
  if (!stopped) $("stop-note").textContent = "";
}

function tick() {
  if (!state || $("home").hidden) return;
  showStop();
  const left = Math.max(0, Math.round((Date.parse(state.next.at) - now()) / 1000));
  const h = Math.floor(left / 3600), m = Math.floor(left / 60) % 60, s = left % 60;
  $("countdown").textContent = left ? `in ${h ? `${h} h ${m} min` : m ? `${m} min ${s} s` : `${s} s`}` : "Now";
  if (!left && !loading) load().catch(failed);
}

async function load() {
  loading = true;
  try { state = await api("state"); localStorage.setItem("state", JSON.stringify(state)); skew = Date.parse(state.now) - Date.now(); notice(""); show("home"); render(); }
  finally { setTimeout(() => { loading = false; }, 5000); }
}

function failed(err) {
  if (err.status === 401) { state = null; localStorage.removeItem("state"); show("login"); return; }
  if (state) notice(err.message);
  else { $("loading").replaceChildren(el("p", err.message)); const b = el("button", "Try again"); b.onclick = () => location.reload(); $("loading").append(b); show("loading"); }
}

$("login-form").onsubmit = async (e) => {
  e.preventDefault();
  const button = e.submitter || e.target.querySelector("button");
  button.disabled = true; $("login-error").textContent = "";
  try { await api("login", { passcode: $("passcode").value }); $("passcode").value = ""; await load(); }
  catch (err) { $("login-error").textContent = err.message; }
  finally { button.disabled = false; }
};
$("logout").onclick = async () => { try { await api("logout", {}); state = null; localStorage.removeItem("state"); show("login"); } catch (err) { failed(err); } };
$("stop").onclick = async () => {
  const b = $("stop");
  b.disabled = true; $("stop-note").textContent = "Stopping…";
  try {
    await api("stop", {});
    state.stopped_at = Math.round(now() / 1000);
    await new Promise((r) => setTimeout(r, 7000)); // the stop sensor has to close before it can fire again
    $("stop-note").textContent = "Stop sent to your speakers.";
  } catch (err) { $("stop-note").textContent = err.message; if (err.status === 401) failed(err); }
  finally { b.disabled = false; if (state) showStop(); }
};
$("test-mode").onclick = (e) => {
  const b = e.currentTarget, on = b.getAttribute("aria-checked") !== "true";
  b.disabled = true; b.setAttribute("aria-checked", on);
  // The switch is applied in the background, so give it a moment before reading it back.
  api("test-mode", { on }).then(() => new Promise((r) => setTimeout(r, 3500))).then(() => load())
    .catch((err) => { b.setAttribute("aria-checked", !on); failed(err); }).finally(() => { b.disabled = false; });
};
for (const b of document.querySelectorAll("[data-ping]")) b.onclick = async () => {
  const all = document.querySelectorAll("[data-ping]"), since = now() / 1000 - 2;
  all.forEach((x) => { x.disabled = true; }); pinged = since;
  $("test-result").textContent = "Pinging. Listen for a short sound…";
  try {
    await api("ping", { group: b.dataset.ping });
    await new Promise((r) => setTimeout(r, 14000)); // speakers answer in seconds; the log takes a little longer
    pinged = 0; await load();
    if (!state.last_test || state.last_test.at < since) $("test-result").textContent = "Ping sent. The result isn't in yet; reopen the app in a minute.";
  } catch (err) { $("test-result").textContent = err.message; if (err.status === 401) failed(err); }
  finally { pinged = 0; all.forEach((x) => { x.disabled = false; }); }
};
$("rename-cancel").onclick = () => $("rename").close();
$("rename-form").onsubmit = async (e) => {
  e.preventDefault();
  try { await api("speaker", { id: e.target.dataset.id, name: $("speaker-name").value }); $("rename").close(); await load(); }
  catch (err) { $("rename").close(); failed(err); }
};
document.addEventListener("visibilitychange", () => { if (!document.hidden && state) load().catch(failed); });
setInterval(tick, 1000);
setInterval(() => { if (!document.hidden && state) load().catch(failed); }, 60000);
// Show today's last known screen straight away, then refresh it.
try {
  const saved = JSON.parse(localStorage.getItem("state"));
  if (saved && new Date(saved.now).toDateString() === new Date().toDateString()) { state = saved; show("home"); render(); }
} catch { localStorage.removeItem("state"); state = null; }
load().catch(failed);
