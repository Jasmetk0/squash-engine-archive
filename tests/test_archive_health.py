from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import archive_health as h

NOW = datetime(2026, 12, 14, 8, tzinfo=timezone.utc)


def snapshot(dataset, metrics, tables):
    files = {name: b'' for name in h.names(dataset)}
    files.update({name: text.encode('ascii') for name, text in tables.items()})
    files['metrics.json'] = json.dumps(metrics).encode('ascii')
    files['SHA256SUMS'] = ''.join(hashlib.sha256(files[n]).hexdigest() + '  ' + n + '\n'
                                   for n in sorted(files)).encode('ascii')
    return files


def history(ids, finish='2026-12-14T06:00:00Z', **run_flags):
    m = {'finished_at': finish, 'runs': dict(row_count=len(ids), failures=0, unknown_min=0)}
    m['runs'].update(run_flags)
    return snapshot('history', m, {'runs.tsv': '#runs-v1\t0\t2\nid\n' + '\n'.join(ids) + '\n',
                                   'commits.tsv': 'commit_sha\nabc\n'})


class Health(unittest.TestCase):
    def test_retained_run_ids(self):
        old = history(['1'])
        result = h.assess('history', history(['1', '2']), old, NOW)
        self.assertEqual(result['issues'], {})
        self.assertEqual(result['identities']['runs'], 2)

    def test_identity_loss_and_missing_runs(self):
        result = h.assess('history', history(['2'], unknown_min=3), history(['1']), NOW)
        self.assertEqual(result['issues'], {'runs_unknown_min': 3, 'runs_identity_loss': 1})

    def test_stale_graph_even_when_run_index_fresh(self):
        old = history(['1'], '2026-12-13T20:00:00Z')
        m = json.loads(old['metrics.json'])
        m['runs_finished_at'] = '2026-12-14T07:00:00Z'
        data = snapshot('history', m, {k: old[k].decode('ascii') for k in ('runs.tsv', 'commits.tsv')})
        result = h.assess('history', data, None, NOW)
        self.assertIn('graph_freshness', result['issues'])
        self.assertNotIn('runs_freshness', result['issues'])

    def test_corruption_and_extra_file(self):
        data = history(['1'])
        data['runs.tsv'] += b'2\n'
        with self.assertRaises(ValueError):
            h.checked('history', data)
        data = history(['1'])
        data['unexpected.txt'] = b''
        with self.assertRaises(ValueError):
            h.checked('history', data)

    def test_events_visibility_is_not_deletion(self):
        m = {'finish': '2026-12-14T06:00:00Z', 'sources': {g: {'gaps': 0, 'more': 0}
             for g in ('activity', 'issues', 'feed')}}
        old = snapshot('events', m, {'events.tsv': 'group\tid\nfeed\t1\n'})
        new = snapshot('events', m, {'events.tsv': 'group\tid\nfeed\t2\n'})
        result = h.assess('events', new, old, NOW)
        self.assertEqual(result['issues'], {})
        self.assertEqual(result['observations']['feed_not_in_latest'], 1)
        m['sources']['activity']['more'] = 1
        new = snapshot('events', m, {'events.tsv': 'group\tid\nfeed\t2\n'})
        self.assertEqual(h.assess('events', new, old, NOW)['issues'], {'activity_more': 1})

    def test_attempts_union_and_unresolved(self):
        m = {'finish': '2026-12-14T06:00:00Z', 'unresolved': 0, 'records': 1}
        old = snapshot('attempts', m, {'attempts.tsv': 'id\trun_attempt\n1\t1\n'})
        m['unresolved'] = 2
        m['errors'] = {'404': 1}
        new = snapshot('attempts', m, {'attempts.tsv': 'id\trun_attempt\n2\t1\n'})
        result = h.assess('attempts', new, old, NOW)
        self.assertEqual(result['issues'], {'attempts_unresolved': 2, 'attempt_error_404': 1,
                                           'attempts_identity_loss': 1})

    def test_statistics_and_conversation_visibility(self):
        m = {'finish': '2026-12-14T06:00:00Z', 'benchmark': {'skipped_budget': 0}}
        old = snapshot('statistics', m, {'reports.tsv': 'blob_sha\na\n',
                       'timeline.tsv': 'number\tkind\n1\tpr\n', 'daily.tsv': 'date\n2026-12-13\n'})
        new = snapshot('statistics', m, {'reports.tsv': 'blob_sha\nb\n',
                       'timeline.tsv': 'number\tkind\n1\tpr\n', 'daily.tsv': 'date\n2026-12-13\n'})
        self.assertEqual(h.assess('statistics', new, old, NOW)['observations']['reports_not_in_latest'], 1)
        m = {'finish': '2026-12-14T06:00:00Z', 'observed': dict.fromkeys(
             ('gaps', 'stopped', 'denied', 'errors', 'unvisited'), 0)}
        old = snapshot('conversations', m, {'conversations.tsv': 'number\tkind\tid\n1\tpr\t0\n1\tinline\t2\n'})
        new = snapshot('conversations', m, {'conversations.tsv': 'number\tkind\tid\n1\tpr\t0\n1\tinline\t0\n'})
        self.assertEqual(h.assess('conversations', new, old, NOW)['observations']['identified_not_in_latest'], 1)
        m['observed']['gaps'] = 1
        new = snapshot('conversations', m, {'conversations.tsv': 'number\tkind\tid\n1\tpr\t0\n'})
        self.assertEqual(h.assess('conversations', new, old, NOW)['issues'], {'discussion_gaps': 1})

    def test_schedule_manual_not_proof_and_failure(self):
        def run(workflow, event, conclusion, ident):
            return dict(event=event, head_branch='buuk', path='.github/workflows/' + workflow,
                        status='completed', conclusion=conclusion, id=ident, created_at='2026-12-14T06:00:00Z')
        result = h.schedule_status([run('history.yml', 'workflow_dispatch', 'success', 1),
                                    run('evidence.yml', 'schedule', 'failure', 2)], NOW)
        self.assertEqual(result['issues'], {'history.yml_no_completed_schedule': True,
                                           'evidence.yml_schedule_unhealthy': True})
        self.assertFalse(result['observations']['reconcile.yml']['completed_schedule_seen'])
        self.assertEqual(h.schedule_status([run('history.yml', 'schedule', 'success', 1),
                                           run('evidence.yml', 'schedule', 'success', 2)], NOW)['issues'], {})

    def test_report_only_does_not_hide_integrity_failure(self):
        report = {'history': {'issues': {'graph_freshness': 36000}}}
        self.assertEqual(h.exit_code(report), 1)
        self.assertEqual(h.exit_code(report, report_only=True), 0)
        for issue in ('check_failed', 'runs_identity_loss'):
            report['history']['issues'][issue] = 1
            self.assertEqual(h.exit_code(report, report_only=True), 1)
            del report['history']['issues'][issue]

    def link_data(self, latest=False, bad_head=False, duplicate=False, unresolved=0):
        header = 'id\tworkflow_id\trun_attempt\thead_sha\n'
        sha = 'a' * 40
        hist = '1\t10\t3\t' + sha + '\n2\t20\t1\t' + sha + '\n'
        linked = snapshot('history', {'runs': {'row_count': 2}}, {
            'runs.tsv': '#runs-v1\t0\t2\n' + header + hist})
        newer = snapshot('history', {'runs': {'row_count': 3}}, {
            'runs.tsv': '#runs-v1\t0\t3\n' + header + hist + '3\t30\t2\t' + sha + '\n'})
        pairs = '1\t10\t1\t' + ('b' * 40 if bad_head else sha) + '\n'
        if not unresolved:
            pairs += '1\t10\t2\t' + sha + '\n'
        if duplicate:
            pairs += '1\t10\t1\t' + sha + '\n'
        attempts = snapshot('attempts', {'latest': 2, 'expected': 2,
                            'records': 2 - unresolved, 'unresolved': unresolved}, {
                            'attempts.tsv': header + pairs})
        return attempts, linked, newer if latest else linked

    def test_exact_attempt_link_and_live_lag(self):
        result = h.attempt_contract(*self.link_data(latest=True))
        self.assertEqual(result['issues'], {})
        self.assertEqual(result['observations']['linked_verified_pairs'], 2)
        self.assertEqual(result['observations']['latest_outstanding_pairs'], 1)
        self.assertEqual(result['observations']['new_pairs_since_linked_history'], 1)

    def test_attempt_link_rejects_wrong_head_and_duplicate(self):
        for kwargs in ({'bad_head': True}, {'duplicate': True}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                h.attempt_contract(*self.link_data(**kwargs))

    def test_attempt_link_reports_real_missing_pair(self):
        result = h.attempt_contract(*self.link_data(unresolved=1))
        self.assertEqual(result['issues'], {'linked_attempts_unresolved': 1})
        self.assertEqual(result['observations']['linked_verified_pairs'], 1)

    def test_attempt_link_rejects_count_mismatch(self):
        attempts, linked, latest = self.link_data()
        data = snapshot('attempts', {'latest': 2, 'expected': 2, 'records': 2,
                         'unresolved': 1}, {'attempts.tsv': attempts['attempts.tsv'].decode('ascii')})
        with self.assertRaises(ValueError):
            h.attempt_contract(data, linked, latest)

    def test_attempt_link_detects_lost_run_and_regressed_attempt_count(self):
        attempts, linked, _ = self.link_data()
        latest = snapshot('history', {'runs': {'row_count': 1}}, {
            'runs.tsv': '#runs-v1\t0\t1\nid\tworkflow_id\trun_attempt\thead_sha\n1\t10\t2\t'
                        + 'a' * 40 + '\n'})
        result = h.attempt_contract(attempts, linked, latest)
        self.assertEqual(result['issues'], {'linked_runs_identity_loss': 1,
                                             'linked_attempt_pairs_identity_loss': 1})

    def test_git_attempt_link_to_prior_history_snapshot(self):
        with tempfile.TemporaryDirectory() as work:
            repo = Path(work)
            h.git(repo, 'init', '--template=')
            h.git(repo, 'config', 'core.autocrlf', 'false')

            def commit(files):
                for path in repo.iterdir():
                    if path.name != '.git':
                        path.unlink()
                for name, value in files.items():
                    (repo / name).write_bytes(value)
                h.git(repo, 'add', '-A')
                h.git(repo, '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid',
                      'commit', '-m', 'synthetic')
                return h.git(repo, 'rev-parse', 'HEAD').decode().strip()

            attempts, linked, latest = self.link_data(latest=True)
            pin = commit(linked)
            current = commit(latest)
            h.git(repo, 'checkout', '--detach', pin)
            meta = json.loads(attempts['metrics.json'])
            meta['history'] = pin
            attempt_sha = commit(snapshot('attempts', meta, {
                'attempts.tsv': attempts['attempts.tsv'].decode('ascii')}))
            report = {'history': {'sha': current}, 'attempts': {
                'sha': attempt_sha, 'parent': pin, 'bootstrap': True}}
            result = h.check_attempt_link(repo, report)
            self.assertEqual(result['issues'], {})
            self.assertEqual(result['observations']['history_snapshots_behind'], 1)
            self.assertEqual(result['observations']['checked_depth'], 2)
            self.assertEqual(result['observations']['latest_outstanding_pairs'], 1)
            meta['history'] = 'f' * 40
            invalid_sha = commit(snapshot('attempts', meta, {
                'attempts.tsv': attempts['attempts.tsv'].decode('ascii')}))
            report['attempts'].update(sha=invalid_sha, bootstrap=False)
            result = h.check_attempt_link(repo, report)
            self.assertEqual(result['issues'], {'history_link_outside_window': 1})

    def source_fixture(self, live, archived, total=None, bad_identity=False, fail_page=False):
        cut = '2026-12-14T06:00:00Z'
        body = '#runs-v1\t0\t' + str(len(archived)) + '\n' + h.runindex.HEADER + '\n'
        for record in archived:
            body += '\t'.join(h.runindex._project(record)) + '\n'
        files = snapshot('history', {'finished_at': cut, 'runs': {'row_count': len(archived)}},
                         {'runs.tsv': body})

        class Client:
            requests = response_bytes = 0
            def get(self, route, **query):
                self.requests += 1
                self.response_bytes += 50
                if route == h.census.BASE:
                    return dict(id=0 if bad_identity else 1195215286,
                                full_name=h.census.REPO, private=False, visibility='public'), ''
                if fail_page:
                    raise h.census.Gap(503)
                if route != h.census.BASE + '/actions/runs':
                    raise AssertionError
                page = query['page']
                data = live[(page-1)*100:page*100]
                return {'total_count': total if total is not None else len(live), 'workflow_runs': data}, ''
        return files, Client()

    def source_row(self, rid, created='2026-12-14T05:30:00Z', updated=None, **extra):
        row = dict(id=rid, workflow_id=7, run_attempt=1, created_at=created,
                   updated_at=updated or created, status='completed', conclusion='success',
                   head_sha='a'*40)
        row.update(extra)
        return row

    def test_source_sample_distinguishes_old_gap_from_new_work(self):
        old = self.source_row(1)
        files, client = self.source_fixture(
            [old, self.source_row(2), self.source_row(3, '2026-12-14T05:58:00Z'),
             self.source_row(4, '2026-12-14T06:30:00Z')], [old])
        result = h.recent_source_status(files, client)
        self.assertEqual(result['issues'], {'source_sample_missing_before_cut': 1})
        o = result['observations']
        self.assertEqual((o['sampled_ids'], o['sampled_missing'], o['missing_before_cut'],
                          o['missing_near_cut'], o['missing_after_cut']), (4,3,1,1,1))
        self.assertEqual(result['api_requests'], 3)
        self.assertEqual(result['api_response_bytes'], 150)

    def test_source_sample_checks_versions_and_immutable_metadata(self):
        originals = [self.source_row(k) for k in range(1,5)]
        live = [self.source_row(1, updated='2026-12-14T05:40:00Z', run_attempt=2),
                self.source_row(2, updated='2026-12-14T06:40:00Z'),
                self.source_row(3, head_sha='b'*40),
                self.source_row(4, conclusion='failure')]
        result = h.recent_source_status(*self.source_fixture(live, originals))
        self.assertEqual(result['issues'], {'source_sample_overdue_versions': 1,
                                             'source_sample_metadata_identity_loss': 1})
        self.assertEqual(result['observations']['observed_newer_versions'], 2)
        self.assertEqual(result['observations']['same_version_changed'], 1)

    def test_source_sample_respects_page_bound_and_reports_overlap(self):
        archived = [self.source_row(k) for k in range(1,301)]
        live = archived[:100] + archived[99:199] + archived[199:299]
        result = h.recent_source_status(*self.source_fixture(live, archived, total=999))
        self.assertEqual(result['observations']['pages'], 3)
        self.assertEqual(result['api_requests'], 5)
        self.assertEqual(result['observations']['page_overlap'], 1)
        self.assertEqual(result['observations']['pagination_drift'], 1)
        self.assertEqual(result['observations']['sampled_ids'], 299)

    def test_source_sample_stops_on_wrong_repo_or_failed_read(self):
        row = self.source_row(1)
        files, client = self.source_fixture([row], [row], bad_identity=True)
        with self.assertRaises(h.census.Gap):
            h.recent_source_status(files, client)
        self.assertEqual(client.requests, 1)
        files, client = self.source_fixture([row], [row], fail_page=True)
        with self.assertRaises(h.census.Gap):
            h.recent_source_status(files, client)
        self.assertEqual(client.requests, 2)

    def test_git_tree_only_and_manifest(self):
        with tempfile.TemporaryDirectory() as work:
            repo = Path(work)
            h.git(repo, 'init', '--template=')
            h.git(repo, 'config', 'core.autocrlf', 'false')
            data = history(['1'])
            for name, value in data.items():
                (repo / name).write_bytes(value)
            h.git(repo, 'add', '--', *data)
            h.git(repo, '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-m', 'synthetic')
            self.assertEqual(h.load(repo, 'HEAD', 'history'), data)
            (repo / 'extra').write_bytes(b'')
            h.git(repo, 'add', '--', 'extra')
            h.git(repo, '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-m', 'extra')
            with self.assertRaises(ValueError):
                h.load(repo, 'HEAD', 'history')


    def publication_fixture(self, observations):
        repo = Path(self.enterContext(tempfile.TemporaryDirectory()))
        h.git(repo, 'init', '--template=')
        h.git(repo, 'config', 'core.autocrlf', 'false')
        cuts = []
        for run_id, finish, subject, corrupt in observations:
            files = history(['1'], finish)
            if corrupt:
                files['runs.tsv'] += b'broken'
            for name, value in files.items():
                (repo/name).write_bytes(value)
            h.git(repo, 'add', '--', *files)
            h.git(repo, '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid',
                  'commit', '-m', subject or 'Observe public history for archive run '+str(run_id))
            cuts.append(h.git(repo, 'rev-parse', 'HEAD').decode().strip())
        return repo, cuts

    def schedule_record(self, run_id=7):
        return dict(completed_schedule_seen=True, latest_success=True, latest_run_id=run_id,
                    created_at='2026-12-14T05:30:00Z')

    def test_publication_matches_exact_older_run_and_checks_manifest(self):
        repo, cuts = self.publication_fixture([
            (7, '2026-12-14T06:00:00Z', None, False),
            (70, '2026-12-14T07:00:00Z', None, False)])
        proof = h.publication_receipt(repo, 'history', cuts[-1], 'history.yml', self.schedule_record())
        self.assertEqual(proof['state'], 'verified')
        self.assertEqual(proof['snapshot'], cuts[0])
        self.assertEqual(proof['history_snapshots_behind'], 1)
        self.assertEqual(proof['verified_checksums'], 9)

    def test_publication_rejects_wrong_subject_and_distinguishes_unseen(self):
        repo, cuts = self.publication_fixture([
            (7, '2026-12-14T06:00:00Z', 'Observe events for archive run 7', False),
            (70, '2026-12-14T07:00:00Z', None, False)])
        proof = h.publication_receipt(repo, 'history', cuts[-1], 'history.yml', self.schedule_record())
        self.assertEqual(proof, dict(state='not_in_window', checked_snapshots=2))

    def test_publication_refuses_matching_but_corrupt_snapshot(self):
        repo, cuts = self.publication_fixture([(7, '2026-12-14T06:00:00Z', None, True)])
        with self.assertRaises(ValueError):
            h.publication_receipt(repo, 'history', cuts[-1], 'history.yml', self.schedule_record())

    def test_publication_does_not_count_snapshot_predating_run(self):
        repo, cuts = self.publication_fixture([(7, '2026-12-14T05:00:00Z', None, False)])
        proof = h.publication_receipt(repo, 'history', cuts[-1], 'history.yml', self.schedule_record())
        self.assertEqual(proof['state'], 'timestamp_inconsistent')

    def test_publication_depth_bound_does_not_claim_deletion(self):
        repo, cuts = self.publication_fixture([
            (7, '2026-12-14T06:00:00Z', None, False),
            (8, '2026-12-14T07:00:00Z', None, False)])
        with patch.dict(h.PUBLICATION_DEPTH, history=1):
            proof = h.publication_receipt(repo, 'history', cuts[-1], 'history.yml', self.schedule_record())
        self.assertEqual(proof, dict(state='not_in_window', checked_snapshots=1))

    def test_scheduled_evidence_requires_all_four_branch_receipts(self):
        report = {name: dict(sha='a'*40) for name in h.FILES}
        scheduler = dict(observations={
            'history.yml': dict(completed_schedule_seen=False),
            'reconcile.yml': dict(completed_schedule_seen=True, latest_success=False),
            'evidence.yml': self.schedule_record()})
        def receipt(repo, dataset, tip, workflow, scheduled):
            return dict(state='not_in_window' if dataset == 'events' else 'verified')
        with patch.object(h, 'publication_receipt', side_effect=receipt) as read:
            result = h.check_publications(Path('.'), report, scheduler)
        self.assertEqual(read.call_count, 4)
        self.assertEqual((result['expected_receipts'], result['verified_receipts']), (4,3))
        self.assertEqual(result['issues'], {'evidence.yml_events_publication_not_proven': True})
        self.assertFalse(result['observations']['evidence.yml']['complete_publication'])
        self.assertEqual(result['observations']['history.yml']['state'], 'no_completed_schedule_observed')
        self.assertEqual(result['observations']['reconcile.yml']['state'], 'latest_completed_schedule_failed')
        self.assertEqual(result['api_requests'], 0)
        self.assertEqual(h.exit_code({'scheduled_publications': result}),1)
        self.assertEqual(h.exit_code({'scheduled_publications': result},report_only=True),0)
        with patch.object(h, 'publication_receipt', return_value=dict(state='verified')):
            full = h.check_publications(Path('.'), report, scheduler)
        self.assertTrue(full['observations']['evidence.yml']['complete_publication'])
        self.assertEqual(full['issues'], {})


if __name__ == '__main__':
    unittest.main()
