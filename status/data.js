async function read(url) {
  const response = await fetch(url, {
    cache: "no-cache",
    signal: AbortSignal.timeout?.(8000),
  });
  if (!response.ok) throw Error("Status request failed");
  return response.json();
}

function validSummary(data, keys) {
  return (
    Number.isFinite(Date.parse(data.checked)) &&
    Array.isArray(data.nightly) &&
    Array.isArray(data.dates) &&
    data.dates.length === 90 &&
    data.dates.every((date) => /^\d{4}-\d{2}-\d{2}$/.test(date)) &&
    keys.every((key) => {
      const rows = data.history?.[key];
      return (
        data.headers?.[key] &&
        Array.isArray(rows) &&
        rows.length === data.dates.length &&
        rows.every(Array.isArray)
      );
    })
  );
}

// Render the first usable response, then only replace it with newer measurements.
export async function loadSummaries(sources, keys, current, render) {
  let checked = current ? Date.parse(current.checked) : -Infinity;
  async function load(source) {
    let next;
    try {
      next = await read(source + "summary.json");
    } catch {
      return;
    }
    if (
      !next ||
      !validSummary(next, keys) ||
      Date.parse(next.checked) <= checked
    )
      return;
    checked = Date.parse(next.checked);
    render({ ...next, source });
  }
  await Promise.all(sources.map(load));
}

export async function loadDay(sources, summary, date, key) {
  const version = summary.versions?.[date];
  const path = "days/" + date + ".json" + (version ? "?v=" + version : "");
  // Only use another source if its evidence matches the displayed snapshot.
  for (const source of new Set([summary.source, ...sources])) {
    if (!version && source !== summary.source) continue;
    try {
      const day = await read(source + path);
      if (day.version === version && Array.isArray(day[key])) return day[key];
    } catch {
      continue;
    }
  }
  throw Error("Matching run evidence unavailable");
}
