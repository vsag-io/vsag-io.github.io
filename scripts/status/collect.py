"""Collect verified public run measurements; atomically publish only a complete scan."""

import argparse
import base64
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import re
from zipfile import ZipFile
from zoneinfo import ZoneInfo

from github import cached, jobs, pages, request

ZONE = ZoneInfo("Asia/Shanghai")
SOURCES = [
    ("main", "main-ci.yml", "push"),
    ("night", "nightly-ci.yml", "schedule"),
    ("night", "170662248", "schedule"),
    ("replay", "nightly-ci.yml", "workflow_dispatch"),
    ("replay", "170662248", "workflow_dispatch"),
    ("pr", "pr-ci.yml", "pull_request"),
]
FAIL = {"failure", "timed_out", "startup_failure"}


def instant(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def day(value):
    return instant(value).astimezone(ZONE).date().isoformat()


def elapsed(start, end):
    return int((instant(end) - instant(start)).total_seconds())


def listing(spec):
    kind, workflow, event, start, end = spec
    params = {"event": event, "created": f"{start}..{end}"}
    if kind != "pr":
        params["branch"] = "main"
    try:
        return [
            (kind, r)
            for r in pages(
                f"actions/workflows/{workflow}/runs", params, "workflow_runs"
            )
        ]
    except ValueError:
        if start == end:
            raise
        mid = start + (end - start) // 2
        return listing((kind, workflow, event, start, mid)) + listing(
            (kind, workflow, event, mid + timedelta(days=1), end)
        )


def pr_index(start):
    by_branch = defaultdict(list)
    for pr in pages("pulls", {"state": "all", "sort": "updated", "direction": "desc"}):
        if pr["updated_at"][:10] < start:
            break
        head = pr["head"]
        repo = (head["repo"] or {}).get("full_name")
        by_branch[(repo, head["ref"])].append(
            (pr["created_at"], pr["closed_at"], pr["base"]["ref"], pr["number"])
        )
    return by_branch


def pr_scope(r, index):
    linked = {(p["base"]["ref"], p["number"]) for p in r["pull_requests"]}
    if not linked:
        repo = (r["head_repository"] or {}).get("full_name")
        linked = {
            (base, number)
            for opened, closed, base, number in index.get((repo, r["head_branch"]), [])
            if opened <= r["created_at"] and (not closed or r["created_at"] <= closed)
        }
    return next(iter(linked)) if len(linked) == 1 else ("unknown", None)


def measure_team(rows):
    by_name = {j["name"]: j for j in rows}
    build = by_name.get("Team ASan Build")
    if not build or build["conclusion"] == "skipped":
        return {"state": "skipped"}
    names = ["Team Format and Helper Checks", "Team Index Compatibility"] + [
        f"Team Test shard {i}" for i in range(4)
    ]
    required = [build] + [by_name.get(n) for n in names]
    known = {j["conclusion"] for j in required if j is not None}
    if known & FAIL:
        return {"state": "failed"}
    if "cancelled" in known:
        return {"state": "cancelled"}
    if None in known:
        return {"state": "pending"}
    if any(j is None or not j["started_at"] or not j["completed_at"] for j in required):
        return {"state": "incomplete"}
    if known != {"success"}:
        return {"state": "incomplete"}
    build_s = elapsed(build["started_at"], build["completed_at"])
    consumers = required[2:]
    parallel = elapsed(
        min(j["started_at"] for j in consumers),
        max(j["completed_at"] for j in consumers),
    )
    total = elapsed(build["started_at"], max(j["completed_at"] for j in required))
    tail = total - build_s - parallel
    if (
        min(build_s, parallel, tail) < 0
        or min(j["started_at"] for j in consumers) < build["completed_at"]
    ):
        return {"state": "incomplete"}
    return {
        "state": "success",
        "seconds": total,
        "build": build_s,
        "parallel": parallel,
        "handoff": tail,
    }


def slot_sample(rows):
    slot = next((j for j in rows if j["name"] == "Acquire Team CI slot"), None)
    if not slot or slot["conclusion"] == "skipped":
        return None
    step = next(
        (
            s
            for s in slot["steps"]
            if "github-script" in s["name"] and s["started_at"] and s["completed_at"]
        ),
        None,
    )
    if slot["conclusion"] == "success" and step:
        return {
            "state": "allocated",
            "seconds": elapsed(step["started_at"], step["completed_at"]),
        }
    if slot["conclusion"] == "timed_out":
        return {"state": "timeout"}
    if slot["conclusion"] == "failure":
        notes = cached(
            f"slot-note/{slot['id']}",
            lambda: request(f"check-runs/{slot['id']}/annotations"),
        )
        if any("slot wait expired" in (n.get("message") or "").lower() for n in notes):
            return {"state": "timeout"}
    return {"state": slot["conclusion"] or "pending"}


def artifact_json(run_id, pattern, filename):
    for a in pages(f"actions/runs/{run_id}/artifacts", {"name": pattern}, "artifacts"):
        if a["name"] != pattern or a["expired"] or a["size_in_bytes"] > 2_000_000:
            continue
        try:
            blob = request(f"actions/artifacts/{a['id']}/zip", binary=True)
        except RuntimeError as ex:
            if any(code in str(ex) for code in ("HTTP 403", "HTTP 404", "HTTP 410")):
                return None
            raise
        with ZipFile(io.BytesIO(blob)) as archive:
            if (
                filename in archive.namelist()
                and archive.getinfo(filename).file_size <= 2_000_000
            ):
                return json.loads(archive.read(filename))
    return None


def coverage_report(r, attempt):
    pattern = f"daily-job-full-coverage-coverage-0-{r['id']}"
    report = artifact_json(r["id"], pattern, "job-report.json")
    if report:
        cov = report.get("coverage", {})
        if (
            report.get("job") == "full-coverage-coverage"
            and report.get("source_sha") == r["head_sha"]
            and str(report.get("run_id")) == str(r["id"])
            and str(report.get("attempt")) == str(attempt)
            and cov.get("available")
            and 0 <= cov["lines_hit"] <= cov["lines_found"]
            and cov["lines_found"] > 0
        ):
            return round(100 * cov["lines_hit"] / cov["lines_found"], 4)
    return None


def badge_history(since):
    result = {}

    def file(sha, name):
        doc = request(f"contents/{name}.json?ref={sha}")
        return json.loads(base64.b64decode(doc["content"]))

    for c in pages(
        "commits",
        {"sha": "nightly-coverage-badge", "path": "source.json", "since": since},
    ):
        sha = c["sha"]

        def read():
            return [file(sha, "source"), file(sha, "badge")]

        source, badge = cached("badge/" + sha, read)
        match = re.fullmatch(r"(\d+(?:\.\d+)?)%", badge["message"])
        if match and 0 <= float(match[1]) <= 100:
            result[(source["run_id"], source["run_attempt"], source["source_sha"])] = (
                float(match[1])
            )
    return result


def read_run(kind, r, index, badges):
    latest = r["run_attempt"]
    rec = {
        "kind": kind,
        "id": r["id"],
        "created": r["created_at"],
        "updated": r["updated_at"],
        "sha": r["head_sha"],
        "attempt": latest,
        "result": r["conclusion"] or r["status"],
    }
    if kind == "pr":
        rec["base"], rec["pr"] = pr_scope(r, index)
        if rec["base"] != "main":
            return rec
    outcomes = []
    for attempt in range(1, latest + 1):
        if attempt == latest:
            outcomes.append(rec["result"])
        else:

            def read():
                old = request(f"actions/runs/{r['id']}/attempts/{attempt}")
                if old["head_sha"] != r["head_sha"]:
                    raise ValueError("Unexpected revision change across attempts")
                return old["conclusion"]

            outcomes.append(cached(f"outcome/{r['id']}/{attempt}", read))
    rec["outcomes"] = outcomes
    first_jobs = None
    if (
        kind == "pr"
        and r["created_at"] >= "2026-10-24"
        and outcomes[0] not in ("action_required", "cancelled", "skipped")
    ):
        first_jobs = jobs(r["id"], 1, latest > 1 or r["status"] == "completed")
        rec["team"] = measure_team(first_jobs)
    if kind == "pr" and r["created_at"] >= "2026-11-19":
        rec["slots"] = []
        for attempt, outcome in enumerate(outcomes, 1):
            if outcome in ("action_required", "skipped"):
                continue
            rows = (
                first_jobs
                if attempt == 1 and first_jobs is not None
                else jobs(
                    r["id"], attempt, attempt < latest or r["status"] == "completed"
                )
            )
            slot = slot_sample(rows)
            if slot:
                slot_job = next(j for j in rows if j["name"] == "Acquire Team CI slot")
                rec["slots"].append(
                    dict(
                        slot,
                        attempt=attempt,
                        started=slot_job["started_at"] or r["created_at"],
                    )
                )
    if kind in ("night", "replay"):
        if kind == "replay":
            # A dispatch may be a benchmark or replay a different logical day.
            # Only link an explicit, verified plan to a scheduled source revision.
            ctx = artifact_json(r["id"], f"daily-context-{r['id']}", "context.json")
            if (
                not ctx
                or ctx.get("source_sha") != r["head_sha"]
                or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", ctx.get("logical_date", ""))
            ):
                rec["kind"] = "other"
                return rec
            rec["logical_date"] = ctx["logical_date"]
        rows = jobs(r["id"], latest, r["status"] == "completed")
        active = [j for j in rows if j["conclusion"] != "skipped"]
        summary = next(
            (j for j in active if j["name"] in ("Nightly Summary", "Daily Summary")),
            None,
        )
        weekly = any("Build Performance X86" in j["name"] for j in active)
        # This workflow previously scheduled a job named Performance while all
        # daily tests were skipped. A workflow-level green result is insufficient.
        if not active and r["status"] == "completed":
            rec["kind"] = "other"
            return rec
        if weekly and not summary:
            rec["kind"] = "benchmark"
            return rec
        rec["result"] = (summary and summary["conclusion"]) or rec["result"]
        outcomes[-1] = rec["result"]
        rec["ended"] = (summary and summary["completed_at"]) or r["updated_at"]
        cov = badges.get((r["id"], latest, r["head_sha"]))
        if cov is None and any("Coverage" in j["name"] for j in active):
            cov = coverage_report(r, latest)
        if cov is not None:
            rec["coverage"] = cov
    return rec


def load(directory):
    records = {}
    for path in sorted(directory.glob("????-??.jsonl")):
        for line in path.read_text().splitlines():
            r = json.loads(line)
            records[r["id"]] = r
    return records


def scan(directory, now):
    old = load(directory)
    start = now.astimezone(ZONE).date() - timedelta(days=90)
    specs = []
    cursor = start
    while cursor <= now.date():
        end = min(cursor + timedelta(days=13), now.date())
        specs.extend((k, w, e, cursor, end) for k, w, e in SOURCES)
        cursor = end + timedelta(days=1)
    with ThreadPoolExecutor(4) as pool:
        listed = [pair for group in pool.map(listing, specs) for pair in group]
    badges = badge_history(start.isoformat() + "T00:00:00Z")
    changed = []
    for kind, r in listed:
        previous = old.get(r["id"], {})
        if (
            previous.get("updated") != r["updated_at"]
            or previous.get("attempt") != r["run_attempt"]
            or r["status"] != "completed"
        ):
            changed.append((kind, r))
        elif kind == "night" and (r["id"], r["run_attempt"], r["head_sha"]) in badges:
            if "coverage" not in previous:
                previous["coverage"] = badges[r["id"], r["run_attempt"], r["head_sha"]]
                previous["coverage_attempt"] = r["run_attempt"]
    unlinked_dates = [
        r["created_at"][:10] for k, r in changed if k == "pr" and not r["pull_requests"]
    ]
    index = pr_index(min(unlinked_dates)) if unlinked_dates else {}
    print(f"Scanned {len(listed)} runs; refreshing {len(changed)}", flush=True)
    with ThreadPoolExecutor(4) as pool:
        for rec in pool.map(lambda pair: read_run(*pair, index, badges), changed):
            previous = old.get(rec["id"], {})
            if (
                "coverage" not in rec
                and "coverage" in previous
                and previous["sha"] == rec["sha"]
            ):
                rec["coverage"] = previous["coverage"]
                rec["coverage_attempt"] = previous.get(
                    "coverage_attempt", previous["attempt"]
                )
            old[rec["id"]] = rec
    directory.mkdir(parents=True, exist_ok=True)
    months = defaultdict(list)
    for r in sorted(old.values(), key=lambda r: (r["created"], r["id"])):
        months[day(r["created"])[:7]].append(json.dumps(r, separators=(",", ":")))
    for month, lines in months.items():
        (directory / (month + ".jsonl")).write_text("\n".join(lines) + "\n")
    (directory / "checked.json").write_text(
        json.dumps({"checked": now.isoformat(timespec="seconds")}) + "\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    scan(parser.parse_args().archive, datetime.now(timezone.utc))
