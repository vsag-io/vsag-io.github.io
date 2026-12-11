"use strict";
const metrics = {
  main: [
    "Main Branch CI",
    "Pushes to main. A failed first attempt stays visible after recovery.",
  ],
  night: [
    "Nightly Regression",
    "Scheduled daily regression, grouped by its Shanghai run date. Weekly benchmarks are excluded.",
  ],
  team: [
    "Team CI Execution",
    "Completed first attempts on main-targeted PRs. Target: 95% strictly under 15 minutes. The icon uses the last seven complete days.",
  ],
  slot: [
    "Team CI Slot Wait",
    "Allocation wait step, including polling, on main-targeted PRs. P95 uses successful allocations; confirmed timeouts are flagged.",
  ],
  coverage: [
    "C++ Line Coverage",
    "Nightly C++ line coverage. Target ≥90%. Each measurement links to its source revision.",
  ],
  retry: [
    "CI Retry Recovery",
    "Main, daily Nightly and main-targeted PR runs whose failed first attempt later passed on the same run and revision.",
  ],
};
const stateNames = {
  ok: "Healthy",
  warn: "Attention",
  bad: "Failed",
  pending: "Pending",
  none: "No verified data",
};
const symbols = { ok: "✓", warn: "!", bad: "×", pending: "…", none: "–" };
const hour = 3600000;
const dayLength = 24 * hour;
const scheduleHourUTC = 9,
  scheduleMinute = 1;
const actions = "https://github.com/antgroup/vsag/actions/runs/";
const $ = (id) => document.getElementById(id);
const localTime = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Asia/Shanghai",
  month: "short",
  day: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  hour12: false,
});
let data,
  selected,
  detailRequest = 0;
function element(tag, text, cls) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}
function age(ms) {
  const minutes = Math.max(0, Math.floor(ms / 60000));
  return minutes < 60
    ? minutes + "m"
    : Math.floor(minutes / 60) + "h " + (minutes % 60) + "m";
}
function freshness() {
  if (!data) return;
  const now = Date.now(),
    checked = Date.parse(data.checked);
  const stale = now - checked > 2 * hour;
  const observed = stale ? checked : now;
  const clock = new Date(observed);
  clock.setUTCHours(scheduleHourUTC, scheduleMinute, 0, 0);
  const tick = +clock > observed ? +clock - dayLength : +clock;
  const recent = data.nightly.at(-1);
  const created = recent ? Date.parse(recent.created) : -Infinity;
  const waiting = created < tick;
  const missed = checked >= tick && created < tick - dayLength;
  const running =
    recent &&
    ["queued", "in_progress", "requested", "pending", "waiting"].includes(
      recent.result,
    );
  let progress = "";
  if (running)
    progress =
      "Run in progress · " + age(observed - created) + " since creation";
  else if (missed)
    progress = "No scheduled regression observed in the last complete window";
  else if (waiting)
    progress =
      "Awaiting GitHub schedule · " + age(observed - tick) + " since 17:01";
  const note = $("note-night");
  if (note)
    note.textContent = [data.headers.night.note, progress]
      .filter(Boolean)
      .join(" · ");
  if (note && running) {
    const link = element("a", "View run");
    link.href = actions + recent.id;
    note.append(" · ", link);
  }
  const failed = ["main", "night"]
    .filter((k) => data.headers[k].state === "bad")
    .map((k) => metrics[k][0]);
  const verified = ["main", "night"].every(
    (k) => data.headers[k].state === "ok",
  );
  let state = "ok",
    message = "Latest verified Main CI and Nightly runs passed";
  if (failed.length) {
    state = "bad";
    message = failed.join(" and ") + " failed";
  } else if (!verified) {
    state = "none";
    message = "Awaiting verified CI results";
  }
  if (missed && !stale) {
    if (!failed.length) state = "warn";
    message += " · Nightly missing from the last schedule window";
  }
  if (stale) {
    state = "warn";
    message =
      "Status data delayed · last checked " +
      localTime.format(checked) +
      (failed.length ? " · last known failure: " + failed.join(", ") : "");
  }
  $("banner").className = "banner " + state;
  $("banner").textContent = symbols[state] + "  " + message;
  $("checked").textContent =
    "Last checked " + localTime.format(checked) + " · Asia/Shanghai";
}
function card(key) {
  const [name, help] = metrics[key],
    header = data.headers[key];
  const article = element("article", undefined, "cell");
  const heading = element("div", undefined, "name"),
    title = element("button", name);
  title.onclick = () => showDay(key, data.dates.at(-1), title);
  const hint = element("span", "?", "hint");
  hint.title = help;
  const icon = element("span", symbols[header.state], "icon " + header.state);
  icon.setAttribute("aria-label", stateNames[header.state]);
  icon.title = stateNames[header.state];
  heading.append(title, hint, icon);
  const bars = element("div", undefined, "bars");
  bars.setAttribute("role", "group");
  bars.setAttribute(
    "aria-label",
    name + " daily history. Use left and right arrows to select a day.",
  );
  for (const [i, [state, label]] of data.history[key].entries()) {
    const date = data.dates[i],
      b = element("button", undefined, "bar " + state);
    b.tabIndex = i === data.dates.length - 1 ? 0 : -1;
    b.title = date + " · " + stateNames[state] + " · " + label;
    b.setAttribute("aria-label", b.title);
    b.onclick = () => showDay(key, date, b);
    b.onkeydown = (e) => {
      let next = {
        ArrowLeft: i - 1,
        ArrowRight: i + 1,
        Home: 0,
        End: data.dates.length - 1,
      }[e.key];
      if (next === undefined) return;
      e.preventDefault();
      next = Math.max(0, Math.min(data.dates.length - 1, next));
      bars.querySelector('[tabindex="0"]').tabIndex = -1;
      bars.children[next].tabIndex = 0;
      bars.children[next].focus();
    };
    bars.append(b);
  }
  const axis = element("div", undefined, "axis");
  const lastDate = new Date(Date.now() + 8 * hour).toISOString().slice(0, 10);
  axis.append(
    element("span", "90 days"),
    element("i"),
    element("strong", header.value),
    element("i"),
    element(
      "span",
      data.dates.at(-1) === lastDate ? "Today" : data.dates.at(-1),
    ),
  );
  const note = element("div", header.note, "sub");
  note.id = "note-" + key;
  article.append(heading, bars, axis, note);
  return article;
}
async function showDay(key, date, trigger, focus = true) {
  selected = { key, date, trigger };
  const version = ++detailRequest;
  const index = data.dates.indexOf(date);
  const cardIndex = Object.keys(metrics).indexOf(key);
  document.querySelector(".bar.selected")?.classList.remove("selected");
  $("metrics")
    .children[cardIndex].querySelector(".bars")
    .children[index].classList.add("selected");
  $("detail").hidden = false;
  $("detail-title").textContent = metrics[key][0];
  $("day").value = date;
  $("description").textContent = metrics[key][1];
  $("day-value").textContent = data.history[key][index][1];
  $("runs").replaceChildren(element("li", "Loading run evidence…"));
  if (focus) $("detail-title").focus();
  try {
    const res = await fetch("./days/" + date + ".json", { cache: "no-cache" });
    if (!res.ok) throw Error();
    const entries = (await res.json())[key];
    if (version !== detailRequest) return;
    $("runs").replaceChildren();
    for (const r of entries) {
      const li = element("li"),
        link = element("a", r.text),
        sha = element("a", r.sha.slice(0, 7));
      link.href = actions + r.id + "/attempts/" + r.attempt;
      sha.href = "https://github.com/antgroup/vsag/commit/" + r.sha;
      li.append(link, " · ", sha);
      $("runs").append(li);
    }
  } catch {
    if (version === detailRequest)
      $("runs").replaceChildren(
        element("li", "Could not load run evidence. Select the day to retry."),
      );
  }
}
async function refresh() {
  try {
    const res = await fetch("./summary.json", { cache: "no-cache" });
    if (!res.ok) throw Error();
    const next = await res.json();
    if (next.checked !== data?.checked) {
      data = next;
      $("metrics").replaceChildren(...Object.keys(metrics).map(card));
      $("range").textContent =
        "Past 90 days · " + data.dates[0] + " – " + data.dates.at(-1);
      $("day").replaceChildren(
        ...[...data.dates].reverse().map((d) => new Option(d, d)),
      );
      if (selected && data.dates.includes(selected.date)) {
        const panel = $("metrics").children[Object.keys(metrics).indexOf(selected.key)];
        const trigger = panel.querySelector(".bars").children[data.dates.indexOf(selected.date)];
        showDay(selected.key, selected.date, trigger, false);
      } else {
        selected = null;
        detailRequest++;
        $("detail").hidden = true;
      }
    }
    freshness();
  } catch {
    if (data) freshness();
    else
      $("banner").textContent =
        "CI history could not be loaded. Refresh to retry.";
  }
}
$("day").onchange = () =>
  showDay(selected.key, $("day").value, selected.trigger, false);
$("close").onclick = () => {
  $("detail").hidden = true;
  document.querySelector(".bar.selected")?.classList.remove("selected");
  selected?.trigger.focus();
  selected = null;
  detailRequest++;
};
function drawNetwork() {
  const canvas = document.querySelector("canvas"),
    w = canvas.clientWidth,
    h = canvas.clientHeight;
  canvas.width = w * devicePixelRatio;
  canvas.height = h * devicePixelRatio;
  const ctx = canvas.getContext("2d");
  ctx.scale(devicePixelRatio, devicePixelRatio);
  const points = [];
  for (let i = 0; i < 12; i++)
    for (let j = 0; j < 4; j++)
      points.push([
        w * 0.44 + i * 73 + Math.sin(i * 13 + j * 7) * 21,
        -34 + j * 49 + Math.cos(i * 7 + j * 2) * 19,
      ]);
  for (const [i, [x, y]] of points.entries()) {
    for (const [a, b] of points.slice(i + 1))
      if (Math.hypot(a - x, b - y) < 99) {
        ctx.strokeStyle =
          "rgba(132,153,167," +
          (0.08 + 0.22 * Math.max(0, (x - w * 0.44) / (w * 0.6))) +
          ")";
        ctx.beginPath();
        ctx.moveTo(x, y);
        ctx.lineTo(a, b);
        ctx.stroke();
      }
    ctx.beginPath();
    ctx.arc(x, y, i % 9 === 0 ? 4 : 2.5, 0, 7);
    ctx.fillStyle = i % 9 === 0 ? "#e8c86f" : "#d8e0e5";
    ctx.fill();
  }
}
drawNetwork();
window.addEventListener("resize", drawNetwork);
refresh();
setInterval(freshness, 60000);
setInterval(refresh, 300000);
