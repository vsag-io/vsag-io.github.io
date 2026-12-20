"""Build a compact index and one lazy-loaded detail file per Shanghai calendar day."""

import argparse
from collections import defaultdict
from datetime import timedelta
import hashlib
import json
from math import ceil
from pathlib import Path
from shutil import copyfile

from collect import FAIL, ZONE, day, instant, load

METRICS = ("main", "night", "team", "slot", "coverage", "retry")
ROOT = Path(__file__).resolve().parents[2]


def rate(n, d):
    return f"{n/d:.1%}" if d else "—"


def p95(values):
    return sorted(values)[ceil(len(values) * 0.95) - 1] if values else None


def duration(seconds):
    return f"{seconds//60}m {seconds%60:02}s" if seconds >= 60 else f"{seconds}s"


def point(state, label, detail):
    return {"state": state, "label": label, "detail": detail}


def row(r, text, attempt=None):
    return {
        "id": r["id"],
        "attempt": attempt or r["attempt"],
        "text": text,
        "sha": r["sha"],
    }


def ci_state(result):
    if result in FAIL:
        return "bad"
    if result == "success":
        return "ok"
    if result in ("queued", "in_progress", "waiting", "pending", "requested"):
        return "pending"
    return "none"


def last_result(r):
    return next(
        (
            outcome
            for outcome in reversed(r["outcomes"])
            if ci_state(outcome) in ("ok", "bad")
        ),
        r["result"],
    )


def ci_day(records, label):
    valid = [r for r in records if ci_state(last_result(r)) in ("ok", "bad")]
    passed = sum(last_result(r) == "success" for r in valid)
    recovered = any(
        r.get("outcomes", [None])[0] in FAIL and r["result"] == "success" for r in valid
    )
    state = (
        ("warn" if recovered or 0 < passed < len(valid) else "ok" if passed else "bad")
        if valid
        else "none"
    )
    if any(ci_state(r["result"]) == "pending" for r in records) and not valid:
        state = "pending"
    note = (
        f"{passed}/{len(valid)} passed"
        if valid
        else ("No completed result" if records else f"No {label} observed")
    )
    entries = []
    for r in records:
        entries.append(row(r, r["result"].replace("_", " ")))
        if r["attempt"] > 1:
            entries.append(row(r, "First attempt · " + r["outcomes"][0], 1))
    return point(state, note, entries)


def team_counts(prs):
    return [
        r["team"]["seconds"] for r in prs if r.get("team", {}).get("state") == "success"
    ]


def team_day(prs, today):
    samples = team_counts(prs)
    passed = sum(v < 900 for v in samples)
    state = (
        ("pending" if today else "ok" if passed * 100 >= 95 * len(samples) else "warn")
        if samples
        else "none"
    )
    entries = []
    for r in sorted(
        prs, key=lambda r: r.get("team", {}).get("seconds", -1), reverse=True
    ):
        t = r.get("team", {})
        if t.get("state") == "success":
            msg = (
                f"PR #{r['pr']} · {duration(t['seconds'])} · build {duration(t['build'])} · "
                f"parallel validation {duration(t['parallel'])} · handoff/tail {duration(t['handoff'])}"
            )
        else:
            msg = f"PR #{r['pr']} · {t.get('state',r['outcomes'][0])} · excluded"
        entries.append(row(r, msg, 1))
    return point(
        state,
        (
            f"{passed}/{len(samples)} under 15 min"
            if samples
            else (
                "Incomplete timing evidence"
                if any(r.get("team", {}).get("state") == "incomplete" for r in prs)
                else "No eligible Team timing"
            )
        ),
        entries,
    )


def allocations(prs):
    return [(r, s) for r in prs for s in r.get("slots", [])]


def slot_day(records):
    waits = [s["seconds"] for r, s in records if s["state"] == "allocated"]
    timeout = any(s["state"] == "timeout" for r, s in records)
    label = (
        f"P95 {duration(p95(waits))} · {len(waits)} allocations"
        if waits
        else "No measured allocations"
    )
    if timeout:
        label += " · allocation timed out"
    return point(
        "warn" if timeout else "ok" if waits else "none",
        label,
        [
            row(
                r,
                f"PR #{r['pr']} · "
                + (duration(s["seconds"]) if "seconds" in s else s["state"]),
                s["attempt"],
            )
            for r, s in sorted(
                records, key=lambda pair: pair[1].get("seconds", -1), reverse=True
            )
        ],
    )


def coverage_day(nights):
    measured = [r for r in nights if "coverage" in r]
    if not measured:
        return point(
            "none",
            "Measurement unavailable" if nights else "No Nightly measurement",
            [],
        )
    v = measured[-1]["coverage"]
    return point(
        "ok" if v >= 90 else "bad",
        f"{v:.2f}% · target ≥90%",
        [
            row(r, f"{r['coverage']:.2f}% C++ line coverage", r.get("coverage_attempt"))
            for r in measured
        ],
    )


def retry_day(records):
    failed = [r for r in records if r["outcomes"][0] in FAIL]
    retried = [r for r in failed if r["attempt"] > 1]
    recovered = [r for r in retried if "success" in r["outcomes"][1:]]
    entries = []
    for r in failed:
        entries.append(
            row(r, f"{r['kind'].upper()} · first attempt {r['outcomes'][0]}", 1)
        )
        entries.extend(
            row(r, f"Retry · {outcome}", i)
            for i, outcome in enumerate(r["outcomes"][1:], 2)
        )
    return point(
        "warn" if recovered else "ok" if records else "none",
        (
            f"{len(recovered)} recovered · {len(retried)} retried · {len(failed)} first failures"
            if records
            else "No eligible runs"
        ),
        entries,
    )


def write_json(path, data):
    path.write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False) + "\n")


def build(archive, out):
    checked = json.loads((archive / "checked.json").read_text())["checked"]
    today = instant(checked).astimezone(ZONE).date()
    dates = [(today - timedelta(days=i)).isoformat() for i in reversed(range(90))]
    all_runs = sorted(load(archive).values(), key=lambda r: (r["created"], r["id"]))
    by_day = defaultdict(list)
    scheduled = {
        (day(r["created"]), r["sha"]) for r in all_runs if r["kind"] == "night"
    }
    for r in all_runs:
        if r["kind"] == "replay" and (r["logical_date"], r["sha"]) not in scheduled:
            continue
        if r["kind"] not in ("benchmark", "other") and r.get("base", "main") == "main":
            by_day[r.get("logical_date") or day(r["created"])].append(r)
    out.mkdir(parents=True, exist_ok=True)
    details = out / "days"
    details.mkdir(exist_ok=True)
    history = {key: [] for key in METRICS}
    versions = {}
    slot_dates = defaultdict(list)
    for run, slot in allocations(all_runs):
        slot_dates[day(slot.get("started") or run["created"])].append((run, slot))
    for date in dates:
        records = by_day[date]
        nights = [r for r in records if r["kind"] in ("night", "replay")]
        mains = [r for r in records if r["kind"] == "main"]
        prs = [r for r in records if r["kind"] == "pr"]
        points = dict(
            main=ci_day(mains, "main push"),
            night=ci_day(nights, "scheduled regression"),
            team=team_day(prs, date == dates[-1]),
            slot=slot_day(slot_dates[date]),
            coverage=coverage_day(nights),
            retry=retry_day(records),
        )
        if date < "2026-11-02" and not mains:
            points["main"]["label"] = "Branch CI history unavailable"
        if date < "2026-10-25" and not team_counts(prs):
            points["team"]["label"] = "Team CI timing unavailable"
        # Summary and day files may be cached independently on Pages and GitHub Raw.
        evidence = {k: v["detail"] for k, v in points.items()}
        version = hashlib.sha256(
            json.dumps(evidence, sort_keys=True).encode()
        ).hexdigest()[:16]
        versions[date] = version
        write_json(details / (date + ".json"), {"version": version, **evidence})
        for key, p in points.items():
            history[key].append([p["state"], p["label"]])
    window = [r for date in dates for r in by_day[date]]
    headers = {}
    for kind in ("main", "night"):
        valid = [
            r
            for r in window
            if (r["kind"] == kind or kind == "night" and r["kind"] == "replay")
            and ci_state(last_result(r)) in ("ok", "bad")
        ]
        last = valid[-1] if valid else None
        passed = sum(last_result(r) == "success" for r in valid)
        headers[kind] = {
            "state": ci_state(last_result(last)) if last else "none",
            "value": f"{passed}/{len(valid)} passed",
            "note": (
                f"Latest verified: {last_result(last)} · {last.get('logical_date') or day(last['created'])}"
                if last
                else "No verified result"
            ),
        }
    week = [r for d in dates[-8:-1] for r in by_day[d] if r["kind"] == "pr"]
    samples = team_counts(week)
    fast = sum(n < 900 for n in samples)
    headers["team"] = {
        "state": (
            ("ok" if fast * 100 >= 95 * len(samples) else "warn") if samples else "none"
        ),
        "value": (
            f"{rate(fast,len(samples))} under 15 min"
            if samples
            else "No eligible timings"
        ),
        "note": f"Last 7 complete days · {fast}/{len(samples)}"
        + (f" · P95 {duration(p95(samples))}" if samples else ""),
    }
    slots = sorted(
        (pair for date in dates for pair in slot_dates[date]),
        key=lambda pair: pair[1].get("started") or pair[0]["created"],
    )
    waits = [s["seconds"] for r, s in slots if "seconds" in s]
    last_slot = slots[-1][1] if slots else {}
    headers["slot"] = {
        "state": {"allocated": "ok", "timeout": "warn"}.get(
            last_slot.get("state"), "none"
        ),
        "value": f"P95 wait: {duration(p95(waits))}" if waits else "No measured wait",
        "note": "Latest: "
        + (
            duration(last_slot["seconds"])
            if "seconds" in last_slot
            else last_slot.get("state", "no allocation")
        ),
    }
    cov = [r for r in window if "coverage" in r]
    headers["coverage"] = {
        "state": coverage_day(cov)["state"],
        "value": f"Latest: {cov[-1]['coverage']:.2f}%" if cov else "No measurement",
        "note": "Target ≥90%"
        + (
            f" · measured {cov[-1].get('logical_date') or day(cov[-1]['created'])}"
            if cov
            else ""
        ),
    }
    total = sum(
        r["outcomes"][0] in FAIL and "success" in r["outcomes"][1:] for r in window
    )
    headers["retry"] = {
        "state": history["retry"][-1][0],
        "value": f"{total} recovered on retry",
        "note": "First failures on the same run and revision",
    }
    recent = [r for r in window if r["kind"] == "night"]
    index = {
        "checked": checked,
        "dates": dates,
        "versions": versions,
        "history": history,
        "headers": headers,
        "nightly": [
            {k: r[k] for k in ("id", "created", "result")} for r in recent[-12:]
        ],
    }
    write_json(out / "summary.json", index)
    for name in ("index.html", "style.css", "status.js", "data.js"):
        copyfile(ROOT / "status" / name, out / name)
    copyfile(ROOT / "landing/favicon.svg", out / "favicon.svg")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.archive, args.output)
