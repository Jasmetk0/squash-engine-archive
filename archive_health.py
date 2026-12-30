"""Read-only health check of the public archive, never of private originals."""
import csv
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
from urllib.request import HTTPRedirectHandler, Request, build_opener

import census
import runindex
import timeline

URL = 'https://github.com/Jasmetk0/squash-engine-archive.git'
FILES = {
    'history': 'commits.tsv refs.tsv runs.tsv timeline.tsv expiry.tsv census.json index.html',
    'statistics': 'daily.tsv benchmarks.tsv timeline.tsv reports.tsv',
    'conversations': 'conversations.tsv', 'events': 'events.tsv', 'attempts': 'attempts.tsv',
}
LIMIT = 40 * 1024**2
SCHEDULE_API = 'https://api.github.com/repos/Jasmetk0/squash-engine-archive/actions/runs?event=schedule&per_page=100'
PERIODS = {'history.yml': 9, 'evidence.yml': 30, 'reconcile.yml': 192}
PUBLISHERS = {'history.yml': ('history',), 'reconcile.yml': ('history',),
              'evidence.yml': ('statistics', 'conversations', 'events', 'attempts')}
PUBLICATION_DEPTH = dict(history=40, statistics=16, conversations=16, events=16, attempts=16)
ATTEMPTS_GENESIS = 'c93837e663d42583b6ed48844f201ca9d5e8252b'


def require(ok):
    if not ok:
        raise ValueError('invalid public snapshot')


def names(dataset):
    return set(FILES[dataset].split()) | {'README.md', 'metrics.json'}


def checked(dataset, files):
    expected = names(dataset)
    require(set(files) == expected | {'SHA256SUMS'})
    require(all(len(value) < LIMIT for value in files.values()))
    manifest = ''.join(hashlib.sha256(files[n]).hexdigest() + '  ' + n + '\n'
                       for n in sorted(expected)).encode('ascii')
    require(files['SHA256SUMS'] == manifest)
    return json.loads(files['metrics.json'])


def rows(files, name, skip=0):
    stream = io.StringIO(files[name].decode('ascii'), newline='')
    for _ in range(skip):
        next(stream)
    return csv.DictReader(stream, delimiter='\t')


def identities(dataset, files):
    def keys(name, *fields, skip=0):
        return {tuple(row[f] for f in fields) for row in rows(files, name, skip)}
    if dataset == 'history':
        return {'runs': keys('runs.tsv', 'id', skip=1),
                'commits': keys('commits.tsv', 'commit_sha')}
    if dataset == 'statistics':
        return {'reports': keys('reports.tsv', 'blob_sha'),
                'roots': keys('timeline.tsv', 'number', 'kind'), 'days': keys('daily.tsv', 'date')}
    if dataset == 'conversations':
        return {'roots': {(r['number'], r['kind']) for r in rows(files, 'conversations.tsv')
                          if r['kind'] in ('pr', 'issue')},
                'identified': {(r['number'], r['kind'], r['id']) for r in rows(files, 'conversations.tsv')
                               if r['kind'] not in ('pr', 'issue') and r['id'] != '0'}}
    if dataset == 'events':
        return {g: {(r['id'],) for r in rows(files, 'events.tsv') if r['group'] == g}
                for g in ('activity', 'issues', 'feed')}
    return {'attempts': keys('attempts.tsv', 'id', 'run_attempt')}


def assess(dataset, files, previous, now):
    m = checked(dataset, files)
    current = identities(dataset, files)
    issues, observations = {}, {}
    def age(label, stamp, hours):
        t = datetime.fromisoformat(stamp.replace('Z', '+00:00'))
        require(t.utcoffset() == timedelta(0))
        delta = (now - t).total_seconds()
        observations[label + '_age_s'] = round(delta)
        if delta < -300 or delta > hours * 3600:
            issues[label + '_freshness'] = round(delta)
    def flags(prefix, record, fields):
        for field in fields:
            value = record[field]
            require(type(value) is int and value >= 0)
            if value:
                issues[prefix + field] = value
    if dataset == 'history':
        age('graph', m['finished_at'], 9)
        age('runs', m.get('runs_finished_at', m['finished_at']), 9)
        flags('runs_', m['runs'], ('failures', 'unknown_min'))
        require(len(current['runs']) == m['runs']['row_count'])
    else:
        age(dataset, m['finish'], 30)
    if dataset == 'events':
        for group in ('activity', 'issues', 'feed'):
            flags(group + '_', m['sources'][group], ('gaps', 'more'))
    elif dataset == 'conversations':
        flags('discussion_', m['observed'], ('gaps', 'stopped', 'denied', 'errors', 'unvisited'))
    elif dataset == 'attempts':
        flags('attempts_', m, ('unresolved',))
        require(len(current['attempts']) == m['records'])
        for code, count in m.get('errors', {}).items():
            require(str(code).isdigit() and type(count) is int and count >= 0)
            if count:
                issues['attempt_error_' + str(code)] = count
    elif dataset == 'statistics':
        flags('reports_', m['benchmark'], ('skipped_budget',))
    if previous is not None:
        checked(dataset, previous)
        old = identities(dataset, previous)
        for key in old:
            missing = len(old[key] - current[key])
            observations[key + '_not_in_latest'] = missing
            # Visibility can change. Only union indexes promise immutable identity retention.
            if missing and (dataset, key) in (('history', 'runs'), ('attempts', 'attempts')):
                issues[key + '_identity_loss'] = missing
    return {'issues': issues, 'observations': observations,
            'identities': {k: len(v) for k, v in current.items()},
            'checksums': len(files) - 1, 'public_bytes': sum(map(len, files.values()))}


def git(repo, *args):
    return subprocess.check_output(['git', '-C', str(repo), '-c', 'http.followRedirects=false',
                                    '-c', 'protocol.allow=never', '-c', 'protocol.https.allow=always',
                                    *args], stderr=subprocess.DEVNULL, timeout=180)


def tree(repo, ref):
    result = {}
    for line in git(repo, 'ls-tree', '-z', ref).decode('ascii').split('\0'):
        if line:
            mode, kind, oid, name = line.replace('\t', ' ', 1).split(' ', 3)
            require(mode == '100644' and kind == 'blob' and re.fullmatch('[0-9a-f]{40}', oid))
            result[name] = oid
    return result


def load(repo, ref, dataset):
    entries = tree(repo, ref)
    require(set(entries) == names(dataset) | {'SHA256SUMS'})
    data = {}
    for name, oid in entries.items():
        require(int(git(repo, 'cat-file', '-s', oid)) < LIMIT)
        data[name] = git(repo, 'cat-file', 'blob', oid)
    return data


HISTORY_DEPTH = 16


def run_contract(files):
    meta = checked('history', files)
    data = {}
    needed = set()
    for row in rows(files, 'runs.tsv', 1):
        rid, workflow, sha = row['id'], row['workflow_id'], row['head_sha']
        number = row['run_attempt']
        require(all(re.fullmatch(r'[1-9][0-9]{0,18}', x) for x in (rid, workflow, number)))
        require(re.fullmatch(r'[0-9a-f]{40}', sha) and rid not in data)
        n = int(number)
        require(0 < n <= 10000 and len(needed) + n <= 1000000)
        data[rid] = (workflow, sha, n)
        needed.update((rid, k) for k in range(1, n))
    require(len(data) == meta['runs']['row_count'])
    return data, needed


def attempt_contract(attempts, linked_history, latest_history):
    """Check exact pair identities against the cited history cut, not current counts."""
    meta = checked('attempts', attempts)
    linked, expected = run_contract(linked_history)
    latest, latest_expected = run_contract(latest_history)
    observed = {}
    for row in rows(attempts, 'attempts.tsv'):
        rid, workflow, number = row['id'], row['workflow_id'], row['run_attempt']
        sha = row['head_sha']
        require(all(re.fullmatch(r'[1-9][0-9]{0,18}', x) for x in (rid, workflow, number)))
        require(re.fullmatch(r'[0-9a-f]{40}', sha) and int(number) <= 10000)
        key = (rid, int(number))
        require(key not in observed)
        observed[key] = (workflow, sha)
        for index in (linked, latest):
            if rid in index:
                require(observed[key] == index[rid][:2])
    unresolved = expected - observed.keys()
    prior_only = observed.keys() - expected
    for name, count in (('latest', len(linked)), ('expected', len(expected)),
                        ('records', len(observed)), ('unresolved', len(unresolved)),
                        ('prior_only', len(prior_only))):
        reported = meta.get(name, 0) if name == 'prior_only' else meta[name]
        require(type(reported) is int and reported == count)
    issues = {}
    if unresolved:
        issues['linked_attempts_unresolved'] = len(unresolved)
    missing = linked.keys() - latest.keys()
    regressed = expected - latest_expected
    inconsistent = sum(linked[rid][:2] != latest[rid][:2] for rid in linked.keys() & latest.keys())
    if missing:
        issues['linked_runs_identity_loss'] = len(missing)
    if regressed:
        issues['linked_attempt_pairs_identity_loss'] = len(regressed)
    if inconsistent:
        issues['linked_run_metadata_identity_loss'] = inconsistent
    return {'issues': issues, 'observations': {
        'linked_runs': len(linked), 'linked_expected_pairs': len(expected),
        'linked_verified_pairs': len(expected & observed.keys()),
        'linked_unresolved_pairs': len(unresolved), 'prior_only_pairs': len(prior_only),
        'latest_expected_pairs': len(latest_expected),
        'new_pairs_since_linked_history': len(latest_expected - expected),
        'latest_outstanding_pairs': len(latest_expected - observed.keys())}}


def check_attempt_link(repo, report):
    history, attempts = report['history'], report['attempts']
    require('sha' in history and 'sha' in attempts)
    files = load(repo, attempts['sha'], 'attempts')
    pin = checked('attempts', files)['history']
    require(isinstance(pin, str) and re.fullmatch(r'[0-9a-f]{40}', pin))
    if attempts['bootstrap']:
        require(pin == attempts['parent'])
    chain = git(repo, 'rev-list', '--first-parent', f'--max-count={HISTORY_DEPTH}',
                history['sha']).decode('ascii').splitlines()
    if pin not in chain:
        # A long outage can exceed the bounded Git window. Do not fetch arbitrary
        # commit IDs from metrics or mistake a shallow boundary for a proven rewrite.
        return {'issues': {'history_link_outside_window': 1},
                'observations': {'linked_history': pin, 'checked_depth': len(chain)}}
    current = load(repo, history['sha'], 'history')
    pinned = current if pin == history['sha'] else load(repo, pin, 'history')
    result = attempt_contract(files, pinned, current)
    result['observations'].update(linked_history=pin, current_history=history['sha'],
                                  history_snapshots_behind=chain.index(pin), checked_depth=len(chain))
    return result


def recent_source_status(files, client, pages=3):
    """Bounded, typed source sample; a count alone cannot identify missing runs."""
    require(type(pages) is int and 1 <= pages <= 3)
    meta = checked('history', files)
    cut = census.timestamp(meta.get('runs_finished_at', meta['finished_at']))
    # Avoid declaring a race near the observation cut to be a missed historical row.
    settled = cut - timedelta(minutes=5)
    prior = {}
    fields = runindex.HEADER.split('\t')
    for row in rows(files, 'runs.tsv', 1):
        require(list(row) == fields)
        record = runindex._validate(tuple(row[k] for k in fields))
        require(record[0] not in prior)
        prior[record[0]] = record
    require(len(prior) == meta['runs']['row_count'])
    start, size = client.requests, client.response_bytes
    timeline.verify_source(client)
    observed = {}
    totals = []
    overlap = 0
    count_drift = 0
    for page in range(1, pages + 1):
        payload, _ = client.get(census.BASE + '/actions/runs', page=page, per_page=100)
        total = census.number(payload['total_count'])
        data = payload['workflow_runs']
        require(isinstance(data, list) and len(data) <= 100)
        totals.append(total)
        count_drift |= int(len(data) != min(100, max(0, total - 100*(page-1))))
        for item in data:
            row = runindex._project(item)
            rid = row[0]
            if rid in observed:
                overlap += 1
            if rid not in observed or runindex._version(row) >= runindex._version(observed[rid]):
                observed[rid] = row
        if page*100 >= total:
            break
    timeline.verify_source(client)
    missing = observed.keys() - prior.keys()
    early = {rid for rid in missing if census.timestamp(observed[rid][3]) <= settled}
    late = {rid for rid in missing if census.timestamp(observed[rid][3]) > cut}
    near = missing - early - late
    changed = overdue = stale_source = same_version_changed = mismatch = 0
    for rid in observed.keys() & prior.keys():
        live, old = observed[rid], prior[rid]
        if (live[1], live[3], live[7]) != (old[1], old[3], old[7]):
            mismatch += 1
        elif runindex._version(live) > runindex._version(old):
            changed += 1
            overdue += int(census.timestamp(live[4]) <= settled)
        elif runindex._version(live) < runindex._version(old):
            stale_source += 1
        elif live != old:
            same_version_changed += 1
    issues = {}
    if early:
        issues['source_sample_missing_before_cut'] = len(early)
    if overdue:
        issues['source_sample_overdue_versions'] = overdue
    if mismatch:
        issues['source_sample_metadata_identity_loss'] = mismatch
    observations = dict(snapshot_cut=census.utc(cut), archived_ids=len(prior),
        sampled_ids=len(observed), sampled_present=len(observed)-len(missing),
        sampled_missing=len(missing), missing_before_cut=len(early),
        missing_near_cut=len(near), missing_after_cut=len(late),
        observed_newer_versions=changed, overdue_versions=overdue,
        older_source_versions=stale_source, same_version_changed=same_version_changed,
        metadata_mismatches=mismatch, observed_total_min=min(totals), observed_total_max=max(totals),
        count_difference=max(totals)-len(prior), page_overlap=overlap,
        pagination_drift=int(bool(count_drift or overlap or min(totals)!=max(totals))),
        pages=len(totals))
    return dict(issues=issues, observations=observations,
                api_requests=client.requests-start, api_response_bytes=client.response_bytes-size)


def schedule_status(runs, now):
    report, issues = {}, {}
    for workflow, hours in PERIODS.items():
        matches = [r for r in runs if r['event'] == 'schedule' and r['head_branch'] == 'buuk'
                   and r['path'].split('@')[0] == '.github/workflows/' + workflow]
        completed = sorted((r for r in matches if r['status'] == 'completed'),
                           key=lambda r: r['created_at'], reverse=True)
        if not completed:
            report[workflow] = {'completed_schedule_seen': False}
            # A weekly workflow may not yet have reached its first scheduled time.
            if workflow != 'reconcile.yml':
                issues[workflow + '_no_completed_schedule'] = True
            continue
        last = completed[0]
        t = datetime.fromisoformat(last['created_at'].replace('Z', '+00:00'))
        require(t.utcoffset() == timedelta(0))
        seconds = round((now - t).total_seconds())
        success = last['conclusion'] == 'success'
        report[workflow] = {'completed_schedule_seen': True, 'latest_run_id': int(last['id']),
                            'latest_success': success, 'age_s': seconds,
                            'created_at': census.utc(t)}
        if not success or seconds > hours * 3600 or seconds < -300:
            issues[workflow + '_schedule_unhealthy'] = True
    return {'issues': issues, 'observations': report}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def check_schedule(now):
    headers = {'Accept': 'application/vnd.github+json', 'User-Agent': 'squash-engine-archive-health'}
    token = os.environ.get('GITHUB_TOKEN')
    if token:
        headers['Authorization'] = 'Bearer ' + token
    with build_opener(NoRedirect()).open(Request(SCHEDULE_API, headers=headers), timeout=30) as response:
        raw = response.read(8 * 1024**2 + 1)
    require(len(raw) <= 8 * 1024**2)
    payload = json.loads(raw)
    runs = payload['workflow_runs']
    require(isinstance(runs, list) and len(runs) <= 100)
    total = payload.get('total_count', len(runs))
    require(type(total) is int and total >= 0)
    result = schedule_status(runs, now)
    result.update(api_requests=1, api_response_bytes=len(raw), window_count=len(runs),
                  window_reported_total=total, window_truncated=total > len(runs))
    return result


def publication_receipt(repo, dataset, tip, workflow, scheduled):
    """Corroborate one successful scheduled run with a checked data-branch receipt."""
    require(workflow in PUBLISHERS and dataset in PUBLISHERS[workflow])
    require(isinstance(tip, str) and re.fullmatch(r'[0-9a-f]{40}', tip))
    run_id = scheduled['latest_run_id']
    require(type(run_id) is int and run_id > 0 and scheduled['latest_success'] is True)
    created = census.timestamp(scheduled['created_at'])
    depth = PUBLICATION_DEPTH[dataset]
    subject = ('Observe public history for archive run ' if dataset == 'history'
               else 'Observe ' + dataset + ' for archive run ') + str(run_id)
    raw = git(repo, 'log', '--first-parent', '--no-show-signature', '--no-decorate',
              '--max-count=' + str(depth), '--format=%H%x09%s', tip, '--')
    scanned = 0
    for line in raw.decode('utf-8', 'replace').splitlines():
        cut, sep, title = line.partition('\t')
        require(bool(sep) and re.fullmatch(r'[0-9a-f]{40}', cut))
        if not scanned:
            require(cut == tip)
        scanned += 1
        if title == subject:
            files = load(repo, cut, dataset)
            meta = checked(dataset, files)
            if workflow == 'reconcile.yml':
                stamp = meta.get('runs_finished_at', meta['finished_at'])
            else:
                stamp = meta['finished_at' if dataset == 'history' else 'finish']
            observed = census.timestamp(stamp)
            # A matching subject alone is not enough; the actual observation
            # must not predate the workflow that is said to have published it.
            consistent = observed >= created - timedelta(minutes=5)
            return dict(state='verified' if consistent else 'timestamp_inconsistent',
                        snapshot=cut, history_snapshots_behind=scanned-1,
                        checked_snapshots=scanned, observed_at=census.utc(observed),
                        verified_checksums=len(files)-1)
        if dataset == 'attempts' and cut == ATTEMPTS_GENESIS:
            break
    require(scanned > 0)
    return dict(state='not_in_window', checked_snapshots=scanned)


def check_publications(repo, report, scheduler):
    """No new API requests: use the already observed successful schedule IDs."""
    observations, issues = {}, {}
    verified = expected = 0
    for workflow, datasets in PUBLISHERS.items():
        scheduled = scheduler['observations'][workflow]
        entry = dict(expected_branches=list(datasets), complete_publication=False, receipts={})
        if not scheduled['completed_schedule_seen']:
            entry['state'] = 'no_completed_schedule_observed'
        elif not scheduled['latest_success']:
            entry['state'] = 'latest_completed_schedule_failed'
        else:
            entry['run_id'] = scheduled['latest_run_id']
            expected += len(datasets)
            for dataset in datasets:
                evidence = publication_receipt(repo, dataset, report[dataset]['sha'], workflow, scheduled)
                entry['receipts'][dataset] = evidence
                if evidence['state'] == 'verified':
                    verified += 1
                else:
                    issues[workflow + '_' + dataset + '_publication_not_proven'] = True
            entry['complete_publication'] = all(r['state'] == 'verified'
                                                for r in entry['receipts'].values())
            entry['state'] = 'verified' if entry['complete_publication'] else 'unproven'
        observations[workflow] = entry
    return dict(issues=issues, observations=observations, expected_receipts=expected,
                verified_receipts=verified, api_requests=0)


def exit_code(report, report_only=False):
    if report_only:
        return int(any('check_failed' in item['issues'] or
                       any(key.endswith('_identity_loss') for key in item['issues'])
                       for item in report.values()))
    return int(any(item['issues'] for item in report.values()))


def main():
    require(sys.argv[1:] in ([], ['--report-only']))
    started = time.monotonic()
    report = {}
    with tempfile.TemporaryDirectory() as work:
        repo = Path(work)
        git(repo, 'init', '--bare', '--template=')
        now = datetime.now(timezone.utc)
        # Fetch history last: a shallow attempts fetch can mark its history parent
        # as a shallow boundary in the shared bare repository.
        for dataset in (*[k for k in FILES if k != 'history'], 'history'):
            try:
                ref = 'refs/heads/' + dataset
                depth = PUBLICATION_DEPTH[dataset]
                git(repo, 'fetch', f'--depth={depth}', '--no-tags', '--no-recurse-submodules', URL, ref + ':' + ref)
                sha = git(repo, 'rev-parse', ref).decode().strip()
                commit = git(repo, 'cat-file', '-p', sha).split(b'\n\n', 1)[0]
                parents = [line[7:].decode('ascii') for line in commit.splitlines() if line.startswith(b'parent ')]
                require(len(parents) == 1)
                parent = parents[0]
                previous = None
                if dataset == 'attempts' and set(tree(repo, parent)) == names('history') | {'SHA256SUMS'}:
                    # The first attempts snapshot starts from the history snapshot, not another attempts tree.
                    checked('history', load(repo, parent, 'history'))
                else:
                    previous = load(repo, parent, dataset)
                result = assess(dataset, load(repo, sha, dataset), previous, now)
                report[dataset] = dict(result, sha=sha, parent=parent, bootstrap=previous is None)
            except (ValueError, KeyError, TypeError, UnicodeError, StopIteration, OSError, subprocess.SubprocessError) as exc:
                report[dataset] = {'issues': {'check_failed': type(exc).__name__}}
        try:
            report['attempts_linkage'] = check_attempt_link(repo, report)
        except (ValueError, KeyError, TypeError, UnicodeError, StopIteration, OSError, subprocess.SubprocessError) as exc:
            report['attempts_linkage'] = {'issues': {'check_failed': type(exc).__name__}}
        try:
            client = census.Client(os.environ.get('GITHUB_TOKEN'))
            client.limit = 5
            client.deadline = time.monotonic() + 60
            report['source_recent'] = recent_source_status(load(repo, report['history']['sha'], 'history'), client)
        except (ValueError, KeyError, TypeError, UnicodeError, StopIteration, OSError, subprocess.SubprocessError, census.Gap) as exc:
            report['source_recent'] = {'issues': {'check_failed': type(exc).__name__},
                                       'observations': {'api_gap': exc.code if isinstance(exc, census.Gap) else 0}}
        try:
            report['scheduler'] = check_schedule(now)
            report['scheduled_publications'] = check_publications(repo, report, report['scheduler'])
        except (ValueError, KeyError, TypeError, UnicodeError, StopIteration, OSError, subprocess.SubprocessError) as exc:
            if 'scheduler' not in report:
                report['scheduler'] = {'issues': {'check_failed': type(exc).__name__}}
            else:
                report['scheduled_publications'] = {'issues': {'check_failed': type(exc).__name__}}
    print(json.dumps({'datasets': report, 'elapsed_s': round(time.monotonic() - started, 3)}, sort_keys=True))
    return exit_code(report, report_only=sys.argv[1:] == ['--report-only'])


if __name__ == '__main__':
    raise SystemExit(main())
