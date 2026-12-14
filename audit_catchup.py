"""One-off recovery rehearsal: no publication, no source writes."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import audit_public
import census
import full_runs
import runindex
import timeline

ARCHIVE = "https://github.com/Jasmetk0/squash-engine-archive.git"
BASELINE = "9df7b9448f8dbb9d2c419f453b154fb0c266b276"
FILES = ("SHA256SUMS", "refs.tsv", "runs.tsv", "timeline.tsv", "expiry.tsv",
         "commits.tsv", "census.json", "metrics.json", "index.html", "README.md")


def git(repo, *args):
    return subprocess.check_output(
        ["git", "-C", str(repo), "-c", "http.followRedirects=false",
         "-c", "protocol.allow=never", "-c", "protocol.https.allow=always", *args],
        stderr=subprocess.DEVNULL, timeout=120)


def load_baseline(home):
    repo = home / "repo.git"
    repo.mkdir()
    git(repo, "init", "--bare", "--template=")
    git(repo, "fetch", "--depth=1", "--no-tags", "--no-recurse-submodules", ARCHIVE, BASELINE)
    assert git(repo, "rev-parse", "FETCH_HEAD").decode().strip() == BASELINE
    entries = git(repo, "ls-tree", "-z", BASELINE).decode("ascii").split("\0")
    tree = {}
    for entry in filter(None, entries):
        metadata, name = entry.split("\t")
        mode, kind, oid = metadata.split()
        assert mode == "100644" and kind == "blob" and name not in tree
        tree[name] = oid
    assert set(tree) == set(FILES)
    projection = home / "prior"
    projection.mkdir()
    for name in FILES:
        assert int(git(repo, "cat-file", "-s", tree[name])) < 40 * 1024**2
        (projection / name).write_bytes(git(repo, "cat-file", "blob", tree[name]))
    audit_public.audit(projection)
    return projection / "runs.tsv"


def sample(client, original, historical):
    timeline.verify_source(client)
    seen = set()
    holes = set()
    totals = []

    def read(page):
        obj, _ = client.get(census.BASE + "/actions/runs", page=page, per_page=100,
                            exclude_pull_requests="true")
        totals.append(census.number(obj["total_count"]))
        return {runindex._project(raw)[0] for raw in obj["workflow_runs"]}

    seen.update(read(1))
    last = (totals[0] + 99) // 100
    for page in range(2, min(last, 5) + 1):
        seen.update(read(page))
    recent = set(seen)
    if historical:
        for page in sorted({max(6, last // 2), last - 1}):
            hits = read(page)
            seen.update(hits)
            choices = (hits & original.keys()) - holes
            assert choices, "no retained live candidate on historical page"
            holes.add(min(choices, key=int))
        assert len(holes) == 2, "expected two distinct historical holes"
    return recent, seen, holes, totals



class Interrupted:
    """Inject exactly one transient failure before a real third list-page request."""
    def __init__(self, client):
        self.client = client
        self.pages = 0
        self.injected = 0

    def __getattr__(self, name):
        return getattr(self.client, name)

    def get(self, path, **params):
        if path == census.BASE + "/actions/runs":
            self.pages += 1
            if self.pages == 3:
                self.injected += 1
                raise census.Gap(503)
        return self.client.get(path, **params)


def resume(home, token):
    prior = load_baseline(home)
    original, _, _ = runindex._load(prior)
    probe = census.Client(token)
    probe.limit = 8
    timeline.verify_source(probe)

    def read(page):
        obj, _ = probe.get(census.BASE + "/actions/runs", page=page, per_page=100)
        return census.number(obj["total_count"]), [runindex._project(raw)[0]
                                                  for raw in obj["workflow_runs"]]

    total, recent = read(1)
    last = (total + 99) // 100
    assert last >= 12
    start_page = last - 1
    holes = set()
    for page in (start_page, start_page - 4):
        _, keys = read(page)
        candidates = [k for k in keys[25:75] if k in original and k not in holes]
        assert candidates, "historical sample has no retained middle-page candidate"
        holes.add(candidates[len(candidates)//2])
    seed = home / "interrupted-seed.tsv"
    with seed.open("x", encoding="ascii", newline="\n") as f:
        f.write(f"#runs-v1\t{start_page}\t{total}\n{runindex.HEADER}\n")
        for key in sorted(original.keys() - holes, key=int):
            f.write("\t".join(original[key]) + "\n")
    first = census.Client(token)
    first.limit = 16
    interrupted = Interrupted(first)
    partial = home / "partial.tsv"
    started = time.monotonic()
    one = runindex.collect(interrupted, seed, partial, pages=8)
    partial_rows, cursor, _ = runindex._load(partial)
    assert interrupted.injected == 1 and one["failures"] == 1 and one["error_code"] == 503
    assert 0 < cursor < last and cursor == one["next_page"]
    assert original.keys() - holes <= partial_rows.keys()
    assert holes - partial_rows.keys(), "interruption must leave a real hole"
    second = census.Client(token)
    second.limit = 20
    output = home / "resumed.tsv"
    two = runindex.collect(second, partial, output, pages=12)
    restored, final_cursor, _ = runindex._load(output)
    regression = sum(runindex._version(restored[k]) < runindex._version(original[k])
                     for k in original.keys() & restored.keys())
    result = dict(mode="resume", original=len(original),
                  original_retained=len(original.keys() & restored.keys()),
                  missing_original=len(original.keys() - restored.keys()),
                  deliberately_removed=len(holes),
                  holes_recovered_before_resume=len(holes & partial_rows.keys()),
                  holes_recovered=len(holes & restored.keys()),
                  partial_retained=len(partial_rows.keys() & restored.keys()),
                  partial_rows=len(partial_rows), first_cursor=cursor, final_cursor=final_cursor,
                  injected_failures=interrupted.injected, injected_http_status=503,
                  resumed_failures=two["failures"], recent_sample_missing=len(set(recent)-restored.keys()),
                  new_distinct=len(restored.keys()-original.keys()), version_regressions=regression,
                  probe_requests=probe.requests, probe_response_bytes=probe.response_bytes,
                  sync_requests=first.requests+second.requests,
                  sync_response_bytes=first.response_bytes+second.response_bytes,
                  sync_elapsed_s=round(time.monotonic()-started,3),
                  first=one, second=two)
    print("CATCHUP_RESULT " + json.dumps(result, sort_keys=True), flush=True)
    assert not (original.keys()-restored.keys()) and not regression
    assert not (partial_rows.keys()-restored.keys()) and not two["failures"]
    assert holes <= restored.keys() and not (set(recent)-restored.keys())
    return result


def run(mode, home, token):
    prior = load_baseline(home)
    original, _, total = runindex._load(prior)
    assert original
    probe = census.Client(token)
    probe.limit = 12
    recent, sampled, holes, totals = sample(probe, original, mode == "full")
    initial_gap = recent - original.keys()
    seed = prior
    if holes:
        seed = home / "seed.tsv"
        with seed.open("x", encoding="ascii", newline="\n") as f:
            f.write(f"#runs-v1\t0\t{total}\n{runindex.HEADER}\n")
            for key in sorted(original.keys() - holes, key=int):
                f.write("\t".join(original[key]) + "\n")
    client = census.Client(token)
    client.limit = 525 if mode == "full" else 60
    client.deadline = time.monotonic() + (3600 if mode == "full" else 240)
    out = home / "recovered.tsv"
    start = time.monotonic()
    if mode == "full":
        stats = full_runs.snapshot(client, seed, out)
    else:
        stats = runindex.collect(client, seed, out, pages=48)
    elapsed = time.monotonic() - start
    recovered, _, _ = runindex._load(out)
    missing = original.keys() - recovered.keys()
    regression = sum(runindex._version(recovered[key]) < runindex._version(original[key])
                     for key in original.keys() & recovered.keys())
    result = dict(mode=mode, baseline=BASELINE, original=len(original),
                  original_retained=len(original) - len(missing),
                  new_distinct=len(recovered.keys() - original.keys()),
                  missing_original=len(missing), version_regressions=regression,
                  recent_probe_distinct=len(recent), recent_probe_new=len(initial_gap),
                  recent_probe_new_recovered=len(initial_gap & recovered.keys()),
                  sampled_ids_missing=len(sampled - recovered.keys()),
                  deliberately_removed=len(holes), holes_recovered=len(holes & recovered.keys()),
                  probe_min_total=min(totals), probe_max_total=max(totals),
                  probe_requests=probe.requests, probe_response_bytes=probe.response_bytes,
                  sync_requests=client.requests, sync_response_bytes=client.response_bytes,
                  sync_elapsed_s=round(elapsed, 3), output_tsv_bytes=out.stat().st_size,
                  stats=stats)
    print("CATCHUP_RESULT " + json.dumps(result, sort_keys=True), flush=True)
    assert not missing and not regression, "historical identity or version loss"
    assert not stats["failures"], "sync reported an API failure"
    if mode == "full":
        assert not (sampled - recovered.keys()), "independent sample not recovered"
    return result


if __name__ == "__main__":
    try:
        assert sys.argv[1:] in (["incremental"], ["full"], ["resume"])
        token = os.environ.pop("GITHUB_TOKEN")
        with tempfile.TemporaryDirectory() as work:
            if sys.argv[1] == "resume":
                resume(Path(work), token)
            else:
                run(sys.argv[1], Path(work), token)
    except Exception as exc:
        # Never emit response bodies, row content, environment, paths or credentials.
        import traceback
        print(json.dumps({"failure": type(exc).__name__,
                          "gap": exc.code if isinstance(exc, census.Gap) else 0,
                          "lines": [frame.lineno for frame in traceback.extract_tb(exc.__traceback__)]}))
        sys.exit(1)
