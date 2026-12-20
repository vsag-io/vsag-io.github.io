# VSAG Status

Run `make status` and serve `book/` with a static HTTP server. The page at
`/status/` reads a summary and loads the selected day's evidence on demand.
All calendar days and schedule windows use Asia/Shanghai.

## Collection and publishing

The **Refresh status** workflow checks the public `antgroup/vsag` Actions API at
minutes 13 and 43 each hour. A manual run on `main` does the same. Each successful
scan pushes one commit to `status-data` containing the monthly archive in
`history/`, the latest `summary.json` and the rolling 90 days of evidence in
`days/`. Failed scans leave the previous snapshot intact. These runs never write
to `gh-pages`.

The **Deploy** workflow publishes the website on pushes to `main`. It builds a
fallback snapshot from the latest archived history. If the archive branch does
not exist yet, both workflows bootstrap from the checked-in `status/history/`.

On vsag.io and vsag-io.github.io the browser requests both the Pages snapshot
and the public GitHub Raw files on `status-data` every five minutes. It displays
the first usable summary and only replaces it with a newer one. This also covers
the interval before the first scheduled refresh publishes JSON. Daily evidence
loads on demand and must match the content version in the displayed summary.
After two hours the browser flags stale data and retains any known Main or
Nightly failure. Local previews use only the locally built files.

To refresh a local copy with an authenticated GitHub CLI:

```sh
cp -R status/history /tmp/vsag-history
python3 scripts/status/collect.py /tmp/vsag-history
make status STATUS_ARCHIVE=/tmp/vsag-history
```

The scan rechecks run metadata across the window to catch older reruns,
paginates filtered queries in date slices, and fetches job evidence only for
changed runs. An optional local `VSAG_STATUS_CACHE` caches immutable attempt
responses. The archive key is the GitHub run ID; attempt outcomes are retained
in order. Unattributed PRs are excluded. For runs where GitHub omits the PR
link, association requires a unique head repository and branch matching a PR
open at run creation time.

## Metric definitions

- **Main Branch CI** follows push runs of Branch CI on main. The daily bar
  retains a failure after a successful rerun. Cancelled and skipped runs do
  not enter the pass rate.
- **Nightly Regression** includes the previous daily workflow and the current
  Nightly workflow. Weekly build performance is excluded. Scheduled regressions
  use the original Shanghai creation date. A manual replay must have a frozen
  context matching a scheduled revision and logical date. The newest verified
  result and the current scheduling window are displayed separately. A full
  17:01-to-17:01 window without an observed regression is flagged.
- **Team CI Execution** measures the first attempt from ASan build start through
  the last required build, format check, compatibility check or test shard.
  The four shards run in parallel. The strict budget is under 900 seconds and
  the target fraction is 95%. Today's provisional bar is marked pending.
  The headline groups individual samples from the last seven complete days.
- **Team CI Slot Wait** measures the allocation wait step, including polling.
  P95 uses allocated slots. Confirmed timeouts are shown separately from other
  failures; warmup and checkout on the hosted coordination runner are excluded.
- **C++ Line Coverage** uses the matching Nightly full-coverage job report or
  its source-matched public badge. The gate is 90%. Inaccessible or expired
  artifacts without a matching measurement leave gaps.
- **CI Retry Recovery** counts initially failed runs that subsequently passed
  on the same GitHub run and revision. The daily detail includes original and
  retry attempt links; unretried failures stay in the first-failure count.
