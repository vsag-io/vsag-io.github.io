import assert from "node:assert/strict";
import test from "node:test";
import { loadDay, loadSummaries } from "../status/data.js";

const sources = ["https://raw.example/", "./"];
const dates = Array.from({ length: 90 }, (_, i) =>
  new Date(Date.UTC(2026, 0, i + 1)).toISOString().slice(0, 10),
);
const date = dates.at(-1);
const snapshot = {
  checked: "2026-03-31T00:00:00Z",
  dates,
  nightly: [],
  headers: { main: { state: "ok" } },
  history: { main: dates.map(() => ["ok", "Passed"]) },
  versions: { [date]: "abc" },
};
const live = { ...snapshot, checked: "2026-03-31T00:30:00Z" };

function mockSources(t, raw, local) {
  return t.mock.method(globalThis, "fetch", async (url) => {
    const body = await (url.startsWith("./") ? local : raw);
    if (body instanceof Error) throw body;
    return body ? Response.json(body) : new Response(null, { status: 404 });
  });
}

test("show the snapshot while Raw is pending, then upgrade to newer data", async (t) => {
  let resolve;
  const pending = new Promise((done) => {
    resolve = done;
  });
  mockSources(t, pending, snapshot);
  const shown = [];
  await loadSummaries(sources, ["main"], null, (data) => {
    shown.push(data.source);
    resolve(live);
  });
  assert.deepEqual(shown, ["./", sources[0]]);
});

test("a newer Pages snapshot wins over cached Raw data", async (t) => {
  mockSources(t, snapshot, live);
  const shown = [];
  await loadSummaries(sources, ["main"], null, (data) =>
    shown.push(data.source),
  );
  assert.equal(shown.at(-1), "./");
});

test("a cached response cannot roll back live data", async (t) => {
  mockSources(t, snapshot, snapshot);
  await loadSummaries(sources, ["main"], live, assert.fail);
});

for (const [reason, failure] of [
  ["returns 404", null],
  ["times out", new Error("timeout")],
  ["returns an incomplete summary", { checked: live.checked }],
]) {
  test("fall back to Pages when Raw " + reason, async (t) => {
    mockSources(t, failure, snapshot);
    const shown = [];
    await loadSummaries(sources, ["main"], null, (data) =>
      shown.push(data.source),
    );
    assert.deepEqual(shown, ["./"]);
  });
}

test("load evidence from the summary source, falling back only on matching versions", async (t) => {
  const rows = [{ id: 42 }];
  const fetch = mockSources(
    t,
    { version: "old", main: [] },
    { version: "abc", main: rows },
  );
  const summary = { ...live, source: sources[0] };
  assert.deepEqual(await loadDay(sources, summary, date, "main"), rows);
  assert.deepEqual(
    fetch.mock.calls.map((call) => call.arguments[0]),
    sources.map((source) => source + "days/" + date + ".json?v=abc"),
  );
  await assert.rejects(
    loadDay(sources, { ...summary, versions: { [date]: "new" } }, date, "main"),
  );
});
