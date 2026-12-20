from pathlib import Path
import json
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/status"))
import build
import collect


def sample(kind, ident, created, results, **extra):
    return dict(
        kind=kind,
        id=ident,
        sha="a" * 40,
        created=created,
        updated=created,
        result=results[-1],
        attempt=len(results),
        outcomes=results,
        **extra,
    )


class StatusTests(unittest.TestCase):
    def test_shanghai_dates_and_recovery(self):
        r = sample("night", 1, "2026-12-09T23:49:32Z", ["failure", "success"])
        self.assertEqual(collect.day(r["created"]), "2026-12-10")
        cell = build.ci_day([r], "regression")
        self.assertEqual(cell["state"], "warn")
        self.assertEqual([link["attempt"] for link in cell["detail"]], [2, 1])
        self.assertEqual(build.ci_state(r["result"]), "ok")
        self.assertEqual(
            build.retry_day([r])["label"], "1 recovered · 1 retried · 1 first failures"
        )

    def test_team_parallel_wall_clock_and_budget_boundary(self):
        def job(name, start, end):
            return {
                "name": name,
                "started_at": "2026-12-10T00:" + start + "Z",
                "completed_at": "2026-12-10T00:" + end + "Z",
                "conclusion": "success",
            }

        rows = [
            job("Team ASan Build", "00:00", "06:00"),
            job("Team Format and Helper Checks", "00:00", "02:00"),
            job("Team Index Compatibility", "06:30", "09:00"),
        ]
        rows.extend(job(f"Team Test shard {i}", "06:30", "15:00") for i in range(4))
        measured = collect.measure_team(rows)
        self.assertEqual(
            measured,
            {
                "state": "success",
                "seconds": 900,
                "build": 360,
                "parallel": 510,
                "handoff": 30,
            },
        )
        r = sample("pr", 2, "2026-12-10T00:00:00Z", ["success"], team=measured, pr=11)
        self.assertEqual(build.team_day([r], False)["label"], "0/1 under 15 min")
        rows.pop()
        self.assertEqual(collect.measure_team(rows)["state"], "incomplete")

    def test_thresholds_skips_and_missing_coverage(self):
        fast = sample(
            "pr",
            2,
            "2026-12-10T00:00:00Z",
            ["success"],
            pr=11,
            team=dict(
                state="success", seconds=899, build=400, parallel=450, handoff=49
            ),
        )
        slow = dict(fast, team=dict(fast["team"], seconds=900))
        skipped = dict(fast, team={"state": "skipped"})
        self.assertEqual(
            build.team_day([fast] * 19 + [slow, skipped], False)["state"], "ok"
        )
        self.assertEqual(
            build.team_day([fast] * 18 + [slow] * 2, False)["state"], "warn"
        )
        self.assertEqual(build.team_day([fast], True)["state"], "pending")
        self.assertEqual(build.coverage_day([fast])["state"], "none")
        self.assertEqual(
            build.coverage_day([dict(fast, coverage=89.99)])["state"], "bad"
        )

    def test_slot_timeout_and_failed_allocations_are_distinct(self):
        j = dict(name="Acquire Team CI slot", conclusion="failure", id=1, steps=[])
        with patch.object(
            collect,
            "request",
            return_value=[{"message": "workflow digest not approved"}],
        ):
            self.assertEqual(collect.slot_sample([j]), {"state": "failure"})
        with patch.object(
            collect, "request", return_value=[{"message": "Team CI slot wait expired."}]
        ):
            self.assertEqual(collect.slot_sample([j]), {"state": "timeout"})

    def test_running_retry_keeps_known_failure(self):
        run = sample("main", 123, "2026-12-09T10:00:00Z", ["failure", "in_progress"])
        self.assertEqual(build.last_result(run), "failure")
        self.assertEqual(build.ci_day([run], "push")["state"], "bad")

    def test_fork_pr_association_must_be_unique_and_open_at_creation(self):
        r = dict(
            pull_requests=[],
            head_repository={"full_name": "someone/vsag"},
            head_branch="fix",
            created_at="2026-12-09T10:00:00Z",
        )
        index = {
            ("someone/vsag", "fix"): [
                ("2026-12-09", None, "main", 12),
                ("2026-12-04", "2026-12-07", "1.0", 10),
            ]
        }
        self.assertEqual(collect.pr_scope(r, index), ("main", 12))
        index[("someone/vsag", "fix")].append(("2026-12-09", None, "release", 13))
        self.assertEqual(collect.pr_scope(r, index), ("unknown", None))

    def test_weekly_benchmark_is_excluded_even_on_mondays_with_daily_regression(self):
        run = dict(
            id=1,
            created_at="2026-12-07T09:00:00Z",
            updated_at="2026-12-07T09:05:00Z",
            head_sha="a" * 40,
            run_attempt=1,
            conclusion="success",
            status="completed",
        )
        with patch.object(
            collect,
            "jobs",
            return_value=[
                {
                    "name": "Build Performance X86 (not a PR check)",
                    "conclusion": "success",
                }
            ],
        ):
            self.assertEqual(
                collect.read_run("night", run, {}, {})["kind"], "benchmark"
            )

    def test_legacy_all_skipped_daily_jobs_never_turn_green(self):
        run = dict(
            id=1,
            created_at="2026-11-06T15:42:18Z",
            updated_at="2026-11-06T15:50:00Z",
            head_sha="a" * 40,
            run_attempt=1,
            conclusion="success",
            status="completed",
        )
        with patch.object(
            collect,
            "jobs",
            return_value=[{"name": "Asan Build X86", "conclusion": "skipped"}],
        ):
            self.assertEqual(collect.read_run("night", run, {}, {})["kind"], "other")

    def test_coverage_uses_only_same_attempt_and_revision(self):
        report = {
            "job": "full-coverage-coverage",
            "source_sha": "a" * 40,
            "attempt": "1",
            "run_id": "12",
            "coverage": {"available": True, "lines_hit": 89, "lines_found": 100},
        }
        with patch.object(collect, "artifact_json", return_value=report):
            self.assertEqual(
                collect.coverage_report({"id": 12, "head_sha": "a" * 40}, 1), 89
            )
            self.assertIsNone(
                collect.coverage_report({"id": 12, "head_sha": "b" * 40}, 1)
            )
            self.assertIsNone(
                collect.coverage_report({"id": 12, "head_sha": "a" * 40}, 2)
            )

    def test_static_build_rollup_and_complete_days(self):
        first = sample(
            "pr",
            1,
            "2026-12-09T23:00:00Z",
            ["success"],
            base="main",
            pr=1,
            team=dict(
                state="success", seconds=900, build=400, parallel=450, handoff=50
            ),
        )
        today = dict(
            first,
            id=2,
            created="2026-12-10T17:00:00Z",
            team=dict(first["team"], seconds=700),
        )
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp)
            (p / "2026-12.jsonl").write_text("\n".join(map(json.dumps, [first, today])))
            (p / "checked.json").write_text('{"checked":"2026-12-10T18:00:00+00:00"}')
            build.build(p, p / "site")
            index = json.loads((p / "site/summary.json").read_text())
            self.assertEqual(len(index["dates"]), 90)
            self.assertTrue((p / "site/data.js").is_file())
            for date in index["dates"]:
                evidence = json.loads((p / "site/days" / f"{date}.json").read_text())
                self.assertEqual(evidence["version"], index["versions"][date])
            self.assertEqual(index["headers"]["team"]["value"], "0.0% under 15 min")
            self.assertEqual(len(list((p / "site/days").glob("*.json"))), 90)
            self.assertEqual(index["history"]["team"][-1][0], "pending")
