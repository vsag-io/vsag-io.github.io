"""Public VSAG Actions API. Keep a private local cache of immutable, completed attempts."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
import threading
from urllib.parse import urlencode

REPO = "repos/antgroup/vsag"


def request(path, *, binary=False):
    for retry in range(4):
        proc = subprocess.run(["gh", "api", f"{REPO}/{path}"], capture_output=True)
        if not proc.returncode:
            return proc.stdout if binary else json.loads(proc.stdout)
        message = proc.stderr.decode(errors="replace").strip()
        if retry == 3 or not any(
            s in message
            for s in ("502", "503", "504", "timeout", "EOF", "429", "secondary rate")
        ):
            raise RuntimeError(f"{path.split('?')[0]}: {message}")
        time.sleep(5 * 2**retry)


def pages(path, params, key=None, size=100):
    page = 1
    while True:
        result = request(path + "?" + urlencode(dict(params, page=page, per_page=size)))
        if key and key == "workflow_runs" and result["total_count"] > 1000:
            raise ValueError(
                "Split date range: GitHub caps filtered workflow queries at 1,000"
            )
        rows = result[key] if key else result
        yield from rows
        if len(rows) < size:
            return
        page += 1


def cached(key, read):
    root = os.environ.get("VSAG_STATUS_CACHE")
    if not root:
        return read()
    path = Path(root) / hashlib.sha256(key.encode()).hexdigest()
    if path.exists():
        return json.loads(path.read_text())
    value = read()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix("." + str(threading.get_ident()))
    tmp.write_text(json.dumps(value, separators=(",", ":")))
    tmp.replace(path)
    return value


def jobs(run_id, attempt, complete):
    def read():
        rows = []
        for job in pages(
            f"actions/runs/{run_id}/attempts/{attempt}/jobs", {}, "jobs", size=30
        ):
            # Store only measurements and public identifiers, never runner labels or logs.
            name = job["name"].split(" / ")[-1]
            if (
                name.startswith("Team")
                or name
                in (
                    "Acquire Team CI slot",
                    "Freeze Nightly plan",
                    "Nightly Summary",
                    "Daily Summary",
                    "Branch Summary",
                    "Build Performance X86 (not a PR check)",
                )
                or "Coverage" in name
                or name.startswith("Asan Build")
            ):
                item = {
                    k: job.get(k)
                    for k in ("id", "conclusion", "started_at", "completed_at")
                }
                item["name"] = name
                if name == "Acquire Team CI slot":
                    item["steps"] = [
                        {
                            k: step.get(k)
                            for k in (
                                "name",
                                "started_at",
                                "completed_at",
                                "conclusion",
                            )
                        }
                        for step in job.get("steps", [])
                    ]
                rows.append(item)
        return rows

    return cached(f"jobs-v1/{run_id}/{attempt}", read) if complete else read()
