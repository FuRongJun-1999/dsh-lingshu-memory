import json
import tempfile
import unittest
from pathlib import Path

from sandbox_runtime.controller import AlertSink, Controller, RecallPorts
from sandbox_runtime.store import Probe
from shadow_runtime.recall_port import FileRecallPort
from shadow_runtime.store import InjectedCrash, ShadowMarkdownStore
from test_file_recall import record, run, task
from test_shadow_runtime import Q, cspace, ctx, write_req


BODY = 'blue widget limit 8'


class IsolatedMemoryFlowTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.store = ShadowMarkdownStore(self.root, synthetic=True)
        self.read_options = dict(
            include_provenance=False, condition_query=cspace(),
            time_axis='effective', time_point=Q,
        )
        saved = self.store.execute(record('fixture', BODY, readers=('alice',)), ctx(), 1)
        self.assertEqual(saved['outcome'], 'ok')
        self.receipt = saved['historical_receipt']
        self.store = ShadowMarkdownStore(self.root, synthetic=True)

    def search(self, who, now):
        return self.store.execute(
            dict(self.read_options, kind='Read.search', query='blue widget', limit=5),
            ctx(who), now,
        )

    def get_record(self, node_id, who, now):
        return self.store.execute(
            dict(self.read_options, kind='Read.get', node_id=node_id), ctx(who), now,
        )

    def test_search_get_recall_write_retry_and_forget(self):
        found = self.search('alice', 2)
        self.assertEqual(found['outcome'], 'ok')
        hit, = found['records']
        self.assertEqual(hit['body'], BODY)
        locator = dict(id=self.receipt['node_id'], revision=self.receipt['revision'],
                       content_sha=self.receipt['content_sha'])
        self.assertEqual(hit['locator'], locator)
        fetched = self.get_record(locator['id'], 'alice', 3)
        self.assertEqual(fetched['outcome'], 'ok')
        fetched_record, = fetched['records']
        self.assertEqual(fetched_record['locator'], locator)
        self.assertEqual(fetched_record['body'], BODY)

        request = task()
        recalled = run(self.store, request)['output']
        self.assertEqual(recalled['status'], 'ready')
        evidence, = recalled['records']
        self.assertEqual(evidence['body'], BODY)
        self.assertEqual(evidence['citation'], locator)

        result_body = f"Synthetic result for {request['id']}: {evidence['citation']['content_sha']}"
        result_request = write_req('task-result', result_body, readers=('alice',))
        first = self.store.execute(result_request, ctx(), 11)
        self.assertEqual(first['outcome'], 'ok')
        self.assertNotEqual(first['historical_receipt']['node_id'], locator['id'])
        revisions = self.root / 'nodes'
        before_retry = sorted(revisions.rglob('*.md'))
        self.assertEqual(len(before_retry), 2)
        self.assertEqual(
            [path.read_text(encoding='utf-8') for path in before_retry].count(result_body), 1,
        )
        audit = self.root / 'audit/audit.jsonl'
        original_audit = audit.read_bytes()
        self.assertEqual(len(original_audit.splitlines()), 2)
        # 重新打开文件库，避免仅用进程内状态证明幂等。
        retried = ShadowMarkdownStore(self.root, synthetic=True).execute(result_request, ctx(), 12)
        self.assertEqual(retried['outcome'], 'ok')
        self.assertEqual(retried['historical_receipt'], first['historical_receipt'])
        self.assertEqual(audit.read_bytes(), original_audit)
        self.assertEqual(sorted(revisions.rglob('*.md')), before_retry)

        forgotten = self.store.execute(
            dict(kind='Govern.forget', caller_token='forget-fixture', node_id=locator['id'],
                 expected_revision=self.receipt['revision'], reason='retire synthetic fixture'),
            ctx(), 13,
        )
        self.assertEqual(forgotten['target']['projection'], 'tombstoned')
        after_forget = self.get_record(locator['id'], 'alice', 14)
        self.assertEqual(after_forget['error_code'], 'NOT_FOUND_OR_DENIED')
        self.assertNotIn(BODY, json.dumps(after_forget))
        blocked = run(ShadowMarkdownStore(self.root, synthetic=True), request)['output']
        self.assertEqual(blocked, dict(status='blocked', reason='EVIDENCE_GAP'))
        self.assertNotIn(BODY, json.dumps(blocked))

    def test_bob_cannot_read_or_find_alice_only_record(self):
        found = self.search('bob', 2)
        self.assertEqual(found['outcome'], 'ok')
        self.assertEqual(found['records'], [])
        denied = self.get_record(self.receipt['node_id'], 'bob', 3)
        self.assertEqual(denied['error_code'], 'NOT_FOUND_OR_DENIED')
        self.assertNotIn(BODY, json.dumps(denied))
        recalled = run(self.store, task(), who='bob')
        self.assertEqual(recalled['output'], dict(status='blocked', reason='EVIDENCE_GAP'))
        self.assertTrue(recalled['actions'])
        self.assertTrue(all(action['returned'] == 0 for action in recalled['actions']))

    def test_recall_ticket_is_invalidated_by_revision_or_revocation(self):
        for action in ('Write.modify', 'Govern.change_policy'):
            with self.subTest(action=action), tempfile.TemporaryDirectory() as tmp:
                store = ShadowMarkdownStore(tmp, synthetic=True)
                saved = store.execute(record('shared-fixture', BODY), ctx(), 1)
                self.assertEqual(saved['outcome'], 'ok')
                receipt = saved['historical_receipt']
                target = dict(node_id=receipt['node_id'], expected_revision=receipt['revision'])
                read_request = dict(self.read_options, kind='Read.get', node_id=target['node_id'])
                request = task()
                original = run(store, request, who='bob')['output']
                self.assertEqual(original['status'], 'ready')
                evidence, = original['records']
                self.assertEqual(evidence, dict(body=BODY, citation=dict(
                    id=target['node_id'], revision=receipt['revision'],
                    content_sha=receipt['content_sha'],
                )))

                probe = Probe()
                port = FileRecallPort(
                    store, probe, condition_query=cspace(), time_axis='effective', time_point=Q,
                )
                controller = Controller(
                    RecallPorts(port.search, port.get, probe, port.validate), probe,
                    context_provider=lambda: ctx('bob'), clock=lambda: 10, alerts=AlertSink(),
                )
                ticket = controller.prepare(request)
                self.assertEqual(len(probe.events), 4)
                if action == 'Write.modify':
                    replacement = 'blue widget limit 9'
                    change = dict(record('replace-fixture', replacement), kind=action, **target)
                else:
                    change = dict(
                        kind=action, caller_token='revoke-bob', reason='fixture',
                        declared_sensitivity=1, reader_ceiling=['alice'], **target,
                    )
                changed = store.execute(change, ctx(), 11)
                self.assertEqual(changed['outcome'], 'ok')
                self.assertEqual(
                    controller.emit(ticket, request),
                    dict(status='blocked', reason='CONTEXT_CHANGED'),
                )
                current = store.execute(read_request, ctx('bob'), 12)
                if action == 'Write.modify':
                    self.assertEqual(current['outcome'], 'ok')
                    updated, = current['records']
                    self.assertEqual(updated['body'], replacement)
                    self.assertGreater(updated['locator']['revision'], receipt['revision'])
                else:
                    self.assertEqual(current['error_code'], 'POLICY_CHANGED')
                    generation = changed['policy_generation']
                    self.assertEqual(generation, ctx()['policy_generation']+1)
                    denied = store.execute(read_request, ctx('bob', policy_generation=generation), 13)
                    self.assertEqual(denied['error_code'], 'NOT_FOUND_OR_DENIED')
                    self.assertIsNone(denied['records'])
                    retained = store.execute(read_request, ctx('alice', policy_generation=generation), 13)
                    self.assertEqual(retained['outcome'], 'ok')
                    retained_record, = retained['records']
                    self.assertEqual(retained_record['body'], BODY)

    def test_result_write_crash_leaves_receipt_and_retry_uncertain(self):
        request = task()
        recalled = run(self.store, request)['output']
        self.assertEqual(recalled['status'], 'ready')
        evidence, = recalled['records']
        self.assertEqual(evidence['body'], BODY)
        self.assertEqual(evidence['citation'], dict(
            id=self.receipt['node_id'], revision=self.receipt['revision'],
            content_sha=self.receipt['content_sha'],
        ))
        result_body = f"Synthetic result for {request['id']}: {evidence['citation']['content_sha']}"
        result_request = write_req('crashed-task-result', result_body, readers=('alice',))
        revisions = self.root / 'nodes'
        audit = self.root / 'audit/audit.jsonl'
        original_bodies = {path: path.read_bytes() for path in revisions.rglob('*.md')}
        original_audit = audit.read_bytes()
        self.assertEqual(len(original_bodies), 1)
        self.assertEqual(len(original_audit.splitlines()), 1)

        def crash_before_token_replace(stage, _path):
            if stage == 'token:before_replace':
                raise InjectedCrash(stage)

        with self.assertRaisesRegex(InjectedCrash, '^token:before_replace$'):
            self.store.execute(result_request, ctx(), 11, fault_hook=crash_before_token_replace)

        reopened = ShadowMarkdownStore(self.root, synthetic=True)
        receipt_request = dict(
            kind='Read.receipt', operation=result_request['kind'],
            caller_token=result_request['caller_token'],
        )
        receipt = reopened.execute(receipt_request, ctx(), 12)
        retry = reopened.execute(result_request, ctx(), 13)
        for operation, response in (('Read.receipt', receipt), ('retry', retry)):
            with self.subTest(operation=operation):
                self.assertEqual(response['target']['commit_status'], 'unknown')
                self.assertEqual(response['error_code'], 'RECOVERY_UNCERTAIN')
                self.assertEqual(response['next_action'], 'query_same_token')
        self.assertEqual(
            {path: path.read_bytes() for path in revisions.rglob('*.md')}, original_bodies,
        )
        self.assertEqual(audit.read_bytes(), original_audit)
