from pathlib import Path
import json
import tempfile
import time
import unittest
from lab import Runtime,Step,Tool,evaluation_contract,critic_contract
from lab import run

class AgenticTests(unittest.TestCase):
    def test_repeated_exit_timeouts_exhaust_budget_without_extra_call(self):
        import lab
        from unittest.mock import patch
        worker = lab._worker_mouth
        def linger(*args):
            worker(*args)
            time.sleep(3)
        with patch.object(lab, '_worker_mouth', linger):
            report = Runtime(self.db, [Step('a','x',attempts=3)], {
                'x':Tool(lambda *args: {'ok':True}, timeout_seconds=.5),
            }, budget=2).advance()
        self.assertEqual(report['status'], 'budget_exhausted')
        self.assertEqual(report['used_calls'], 2)
        resumed = Runtime(self.db, [Step('a','x',attempts=3)], {
            'x':Tool(lambda *args: self.fail('Budget must survive reopen'), timeout_seconds=.5),
        }, budget=2).advance()
        self.assertEqual(resumed, report)
        self.assertEqual(resumed['remaining_call_budget'], 0)
        receipts = [e['payload'] for e in report['events'] if e['kind']=='retry']
        self.assertEqual([r['remaining_call_budget'] for r in receipts], [1,0])
        self.assertEqual([r['worker_timeout_phase'] for r in receipts], ['await_exit']*2)

    def test_exit_timeout_retry_records_attempt_and_can_succeed(self):
        import lab
        from unittest.mock import patch
        original = lab._worker_mouth
        launches = 0
        def linger(*args):
            original(*args)
            time.sleep(3)
        def select_worker(*args, **kwargs):
            nonlocal launches
            launches += 1
            with patch.object(lab, '_worker_mouth', linger if launches == 1 else original):
                return bounded(*args, **kwargs)
        bounded = lab.bounded_call
        with patch.object(lab, 'bounded_call', select_worker):
            report = Runtime(self.db, [Step('a','x',attempts=2)], {
                'x':Tool(lambda *args: {'ok':True}, timeout_seconds=.5),
            }).advance()
        self.assertEqual(report['status'], 'completed')
        self.assertEqual(report['used_calls'], 2)
        retry = next(e for e in report['events'] if e['kind']=='retry')
        self.assertEqual(retry['payload']['worker_attempt'], 1)
        self.assertEqual(retry['payload']['worker_timeout_phase'], 'await_exit')

    def test_worker_that_replies_but_does_not_exit_is_charged(self):
        import lab
        from unittest.mock import patch
        worker = lab._worker_mouth
        def linger(*args):
            worker(*args)
            time.sleep(3)
        with patch.object(lab, '_worker_mouth', linger):
            result = Runtime(self.db, [Step('a','x',attempts=1)], {
                'x':Tool(lambda *args: {'ok':True}, timeout_seconds=.5, file_size_limit_bytes=4096),
            }).advance()
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(result['used_calls'], 1)
        self.assertIsNone(result['steps']['a']['result'])
        event = next(event for event in result['events'] if event['kind']=='failed')
        self.assertEqual(event['payload']['worker_timeout_phase'], 'await_exit')
        self.assertEqual(event['payload']['effective_worker_limits'], {'file_size_limit_bytes':4096})

    def test_failed_worker_reports_applied_limit(self):
        def fail(*args):
            raise ValueError('synthetic tool failure')
        report = Runtime(self.db, [Step('a','x',attempts=1)], {
            'x':Tool(fail,timeout_seconds=2,file_size_limit_bytes=4096),
        }).advance()
        event = next(event for event in report['events'] if event['kind']=='failed')
        self.assertEqual(event['payload']['effective_worker_limits']['file_size_limit_bytes'],4096)

    def test_worker_returns_json_even_for_unpicklable_dict_subclass(self):
        class LocalReceipt(dict):
            pass
        result = Runtime(self.db, [Step('a','x',attempts=1)], {
            'x':Tool(lambda *args: LocalReceipt(ok=True), timeout_seconds=2),
        }).advance()
        self.assertEqual(result['steps']['a']['result'], {'ok':True})
        self.assertEqual(result['used_calls'], 1)

    def test_child_file_limits_cannot_raise_inherited_soft_ceilings(self):
        import resource
        from unittest.mock import patch
        inherited = {resource.RLIMIT_FSIZE: (8192, 16384), resource.RLIMIT_NOFILE: (32, 64)}
        applied = {}
        with patch.object(resource, 'getrlimit', side_effect=lambda kind: applied.get(kind, inherited[kind])), \
             patch.object(resource, 'setrlimit', side_effect=lambda kind, limit: applied.update({kind:limit})):
            result = Runtime(self.db, [Step('a','x')], {'x':Tool(
                lambda *args: [resource.getrlimit(kind)[0] for kind in inherited],
                timeout_seconds=2, file_size_limit_bytes=32768, open_file_limit=48,
            )}).advance()
        self.assertEqual(result['steps']['a']['result'], [8192, 32])
        receipt = next(event['payload'] for event in result['events'] if event['kind']=='succeeded')
        self.assertEqual(receipt['effective_worker_limits'],
                         {'file_size_limit_bytes':8192, 'open_file_limit':32})
        self.assertEqual(applied, {})

    def test_workflow_memory_limit_is_applied_to_training(self):
        import os
        with tempfile.TemporaryDirectory() as folder:
            result = run(os.environ['CAPTION_DATASET_MANIFEST'], folder,
                         address_space_limit_bytes=4 * 1024**3)
            self.assertEqual(result['status'], 'completed')
            self.assertEqual(result['used_calls'], 5)
            with self.assertRaisesRegex(ValueError, 'fingerprint|mismatch|different|changed'):
                run(os.environ['CAPTION_DATASET_MANIFEST'], folder,
                    address_space_limit_bytes=3 * 1024**3)

    @unittest.skipUnless(__import__('sys').platform == 'linux', 'Linux virtual memory limit')
    def test_address_space_ceiling_rejects_large_mapping_in_worker(self):
        import errno
        import mmap
        import resource
        before = resource.getrlimit(resource.RLIMIT_AS)
        ceiling = 64 * 1024**2
        def allocate(*args):
            with mmap.mmap(-1, 2 * ceiling):
                return {'unexpected': True}
        result = Runtime(self.db, [Step('a','x',attempts=1)], {
            'x':Tool(allocate, timeout_seconds=2, address_space_limit_bytes=ceiling),
        }).advance()
        self.assertEqual(result['used_calls'], 1)
        self.assertEqual(result['steps']['a']['status'], 'failed')
        self.assertIn(f'Errno {errno.ENOMEM}', result['steps']['a']['error'])
        self.assertEqual(resource.getrlimit(resource.RLIMIT_AS), before)

    def test_invalid_poll_deadlines_never_start_a_run(self):
        for deadline in (float('nan'), float('inf'), 10**400, 2_147_484):
            with self.subTest(deadline=deadline), self.assertRaisesRegex(ValueError, 'poll timer'):
                Runtime(self.db, [Step('a','x')], {
                    'x':Tool(lambda *args: None, timeout_seconds=deadline),
                })
        self.assertFalse(self.db.exists())

    def test_worker_open_file_ceiling_is_enforced_in_child_only(self):
        import errno
        import os
        import resource
        before = resource.getrlimit(resource.RLIMIT_NOFILE)
        def open_until_full(*args):
            handles = []
            try:
                for _ in range(65):
                    handles.append(os.open(os.devnull, os.O_RDONLY))
            except OSError as error:
                return {'errno':error.errno}
            finally:
                for handle in handles:
                    os.close(handle)
        result = Runtime(self.db, [Step('a','x')], {
            'x':Tool(open_until_full,timeout_seconds=2,open_file_limit=64),
        }).advance()
        self.assertEqual(result['steps']['a']['result'], {'errno':errno.EMFILE})
        self.assertEqual(resource.getrlimit(resource.RLIMIT_NOFILE), before)
        for limit, timeout in [(True, 2), (0, 2), (64, None)]:
            with self.assertRaisesRegex(ValueError, 'open_file_limit'):
                Runtime(self.db, [Step('a','x')], {
                    'x':Tool(open_until_full,timeout_seconds=timeout,open_file_limit=limit),
                })

    def test_worker_drains_result_larger_than_pipe_buffer(self):
        blob = 'x' * 250_000
        result = Runtime(self.db, [Step('a','x',attempts=1)], {
            'x':Tool(lambda *args: {'blob':blob},timeout_seconds=2),
        }).advance()
        self.assertEqual(result['steps']['a']['result'], {'blob':blob})
        self.assertEqual(result['used_calls'], 1)

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.db=Path(self.tmp.name)/'run.sqlite'
    def test_invalid_tool_output_retries_before_dependents(self):
        def validate(value):
            if type(value) is not dict or type(value.get('count')) is not int:
                raise ValueError('Expected integer count')
        outputs = iter([{'count': True}, {'count': 3}])
        result = Runtime(self.db, [Step('a','x'), Step('b','y',('a',))], {
            'x': Tool(lambda *args: next(outputs), validate=validate),
            'y': Tool(lambda args, inputs, key: inputs['a']['count']),
        }).advance()
        self.assertEqual(result['steps']['b']['result'], 3)
        self.assertEqual(result['used_calls'], 3)

    def test_denied_capability_blocks_tool_before_callback(self):
        calls=[]
        tool=Tool(lambda *args:calls.append('called'),capabilities=('artifact:write',))
        with self.assertRaisesRegex(PermissionError, 'artifact:write'):
            Runtime(self.db,[Step('a','writer')],{'writer':tool})
        self.assertEqual(calls,[])
        result=Runtime(self.db,[Step('a','writer')],{'writer':tool},
                       allowed_capabilities=('artifact:write',)).advance()
        self.assertEqual(result['status'],'completed')

    def test_capability_manifest_is_validated_and_fingerprinted(self):
        with self.assertRaisesRegex(ValueError, 'Tool capabilities'):
            Runtime(self.db,[Step('a','x')],{'x':Tool(lambda *a:{},capabilities=['network'])},
                    allowed_capabilities=('network',))
        tool=Tool(lambda *a:{},capabilities=('artifact:read',))
        Runtime(self.db,[Step('a','x')],{'x':tool},
                allowed_capabilities=('artifact:read',)).advance()
        with self.assertRaisesRegex(ValueError, 'Plan or tool version changed'):
            Runtime(self.db,[Step('a','x')],{'x':Tool(lambda *a:{})}).advance()

    def test_bounded_worker_returns_json_and_uses_another_process(self):
        import os
        parent=os.getpid()
        result=Runtime(self.db,[Step('a','x')],{
            'x':Tool(lambda *a:{'pid':os.getpid()},timeout_seconds=2)}).advance()
        self.assertEqual(result['status'],'completed')
        self.assertNotEqual(result['steps']['a']['result']['pid'],parent)

    def test_bounded_worker_timeout_is_terminal_and_counted(self):
        def nap(*args):time.sleep(.5);return {'too_late':True}
        started=time.monotonic()
        result=Runtime(self.db,[Step('a','x',attempts=1)],{
            'x':Tool(nap,timeout_seconds=.03)}).advance()
        self.assertEqual(result['status'],'failed')
        self.assertIn('TimeoutError',result['steps']['a']['error'])
        failed = next(event for event in result['events'] if event['kind']=='failed')
        self.assertEqual(failed['payload'], {'worker_timeout_seconds': .03,
                                             'worker_attempt': 1,
                                             'remaining_call_budget': 7,
                                             'worker_timeout_phase': 'await_result'})
        self.assertEqual(result['used_calls'],1)
        self.assertLess(time.monotonic()-started,.4)

    def test_timeout_contract_rejects_bool_zero_and_negative(self):
        for timeout in (True,0,-1):
            with self.assertRaisesRegex(ValueError,'timeout'):
                Runtime(self.db,[Step('a','x')],{'x':Tool(lambda *a:{},timeout_seconds=timeout)})

    def test_worker_uses_declared_directory(self):
        import os
        root=Path(self.tmp.name).resolve()
        def scribble(*args):
            Path('worker-note.txt').write_text('bounded\n');return {'cwd':os.getcwd()}
        result=Runtime(self.db,[Step('a','x')],{
            'x':Tool(scribble,timeout_seconds=2,working_directory=str(root))}).advance()
        self.assertEqual(result['steps']['a']['result']['cwd'],str(root))
        self.assertEqual((root/'worker-note.txt').read_text(),'bounded\n')

    def test_result_byte_limit_blocks_large_pipe_payload(self):
        result=Runtime(self.db,[Step('a','x',attempts=1)],{
            'x':Tool(lambda *a:{'blob':'x'*200},timeout_seconds=2,max_result_bytes=40)}).advance()
        self.assertEqual(result['status'],'failed')
        self.assertIn('byte limit',result['steps']['a']['error'])

    def test_worker_directory_and_result_limit_are_validated(self):
        for directory in ('relative/path',str(self.db.parent/'missing')):
            with self.assertRaisesRegex(ValueError,'working_directory'):
                Runtime(self.db,[Step('a','x')],{'x':Tool(lambda *a:{},working_directory=directory)})
        for limit in (0,-1,True):
            with self.assertRaisesRegex(ValueError,'max_result_bytes'):
                Runtime(self.db,[Step('a','x')],{'x':Tool(lambda *a:{},max_result_bytes=limit)})

    def test_worker_file_size_limit_blocks_oversized_artifact(self):
        root=Path(self.tmp.name).resolve()
        def scribble(*args):
            Path('too-big.bin').write_bytes(b'x'*4096);return {'written':4096}
        result=Runtime(self.db,[Step('a','x',attempts=1)],{
            'x':Tool(scribble,timeout_seconds=2,working_directory=str(root),
                     file_size_limit_bytes=1024)}).advance()
        self.assertEqual(result['status'],'failed')
        self.assertEqual(result['used_calls'],1)
        self.assertRegex(result['steps']['a']['error'],'file size|File too large')

    def test_worker_file_size_limit_allows_small_artifact(self):
        root=Path(self.tmp.name).resolve()
        def scribble(*args):
            Path('small.bin').write_bytes(b'x'*512);return {'written':512}
        result=Runtime(self.db,[Step('a','x')],{
            'x':Tool(scribble,timeout_seconds=2,working_directory=str(root),
                     file_size_limit_bytes=1024)}).advance()
        self.assertEqual(result['steps']['a']['result'],{'written':512})
        self.assertEqual((root/'small.bin').stat().st_size,512)

    def test_worker_file_size_limit_requires_positive_int_and_timeout(self):
        for limit in (0,-1,True):
            with self.assertRaisesRegex(ValueError,'file_size_limit_bytes'):
                Runtime(self.db,[Step('a','x')],{'x':Tool(lambda *a:{},timeout_seconds=1,
                                                         file_size_limit_bytes=limit)})
        with self.assertRaisesRegex(ValueError,'requires a bounded worker'):
            Runtime(self.db,[Step('a','x')],{'x':Tool(lambda *a:{},file_size_limit_bytes=10)})

    def test_evaluation_contract_rejects_bool_and_bad_totals(self):
        row = {'records':3,'exact_matches':2,'completed':2,'truncated':1,
               'repeated_unigrams':0,'repeated_bigrams':0,'model_calls':3}
        value = {'checkpoint_sha256':'a'*64,'metrics':{'greedy':dict(row),'beam':dict(row)},'cap':8}
        evaluation_contract(value)
        value['metrics']['beam']['records'] = True
        with self.assertRaisesRegex(ValueError, 'nonnegative integers'):
            evaluation_contract(value)
        value['metrics']['beam']['records'] = 3
        value['metrics']['beam']['truncated'] = 2
        with self.assertRaisesRegex(ValueError, 'completion counts'):
            evaluation_contract(value)

    def test_critic_contract_requires_explicit_decision_and_reason(self):
        critic_contract({'needs_repair':False,'reason':'All decodes completed'})
        with self.assertRaisesRegex(ValueError, 'boolean'):
            critic_contract({'needs_repair':0,'reason':'no'})
        with self.assertRaisesRegex(ValueError, 'nonempty'):
            critic_contract({'needs_repair':True,'reason':'  '})

    def test_completed_run_rejects_changed_or_missing_checkpoint(self):
        import os
        manifest = Path(os.environ['CAPTION_DATASET_MANIFEST'])
        root = self.db.parent / 'artifact-test'
        self.assertEqual(run(manifest, root)['status'], 'completed')
        checkpoint = root / 'model.npz'
        original = checkpoint.read_bytes()
        checkpoint.write_bytes(original + b'changed')
        with self.assertRaisesRegex(ValueError, 'Cached result for train.*differ'):
            run(manifest, root)
        checkpoint.unlink()
        with self.assertRaisesRegex(ValueError, 'Cached result for train'):
            run(manifest, root)
        checkpoint.write_bytes(original)
        self.assertEqual(run(manifest, root)['used_calls'], 5)

    def test_dependencies_pause_resume_and_cached_results(self):
        calls=[]
        def tool(args,inputs,key):calls.append(key);return {'n':len(calls)}
        steps=[Step('a','tool'),Step('b','tool',('a',))]
        r=Runtime(self.db,steps,{'tool':Tool(tool)})
        self.assertEqual(r.advance(max_calls=1)['status'],'paused')
        self.assertEqual(r.advance()['status'],'completed')
        self.assertEqual(r.advance()['used_calls'],2)
        self.assertEqual(len(calls),2)
    def test_retry_keys_and_budget_persist(self):
        keys=[]
        def flaky(a,i,k):
            keys.append(k)
            if len(keys)==1:raise OSError('temporary')
            return {'ok':True}
        r=Runtime(self.db,[Step('a','x')],{'x':Tool(flaky)},budget=2)
        result=r.advance();self.assertEqual(result['status'],'completed');self.assertEqual(keys[0],keys[1])
        self.assertEqual(result['used_calls'],2)
    def test_budget_exhaustion_stops_callbacks(self):
        def fail(*a):raise RuntimeError('nope')
        r=Runtime(self.db,[Step('a','x',attempts=5)],{'x':Tool(fail)},budget=2)
        self.assertEqual(r.advance()['status'],'budget_exhausted');self.assertEqual(r.advance()['used_calls'],2)
    def test_cycles_unknown_dependencies_and_unsafe_tools(self):
        tool=Tool(lambda *a:{})
        for steps in [[Step('a','x',('a',))],[Step('a','x',('missing',))],[Step('a','missing')],[Step('a','x'),Step('a','x')]]:
            with self.assertRaises(ValueError):Runtime(self.db,steps,{'x':tool})
        with self.assertRaises(ValueError):Runtime(self.db,[Step('a','x')],{'x':Tool(lambda *a:{},replay_safe=False)})
    def test_changed_plan_or_tool_version_rejected(self):
        r=Runtime(self.db,[Step('a','x')],{'x':Tool(lambda *a:{})});r.advance()
        with self.assertRaises(ValueError):Runtime(self.db,[Step('a','x')],{'x':Tool(lambda *a:{},version='2')}).advance()
    def test_guard_skips_without_spending_tool_budget(self):
        steps=[Step('a','x'),Step('b','never',('a',),when=('a','go'))]
        r=Runtime(self.db,steps,{'x':Tool(lambda *a:{'go':False}),'never':Tool(lambda *a:(_ for _ in ()).throw(AssertionError()))})
        result=r.advance();self.assertEqual(result['status'],'completed');self.assertEqual(result['steps']['b']['status'],'skipped');self.assertEqual(result['used_calls'],1)
    def test_crash_recovery_preserves_attempt_cost(self):
        def crash(*args):raise KeyboardInterrupt()
        steps=[Step('a','x')]
        with self.assertRaises(KeyboardInterrupt):Runtime(self.db,steps,{'x':Tool(crash)}).advance()
        result=Runtime(self.db,steps,{'x':Tool(lambda *a:{'recovered':True})}).advance()
        self.assertEqual(result['used_calls'],2);self.assertEqual(result['status'],'completed')
        self.assertIn('recovered',[e['kind'] for e in result['events']])
    def test_nonjson_output_and_terminal_failure_block_dependents(self):
        steps=[Step('a','bad',attempts=1),Step('b','good',('a',))]
        result=Runtime(self.db,steps,{'bad':Tool(lambda *a:float('nan')),'good':Tool(lambda *a:{})}).advance()
        self.assertEqual(result['status'],'failed');self.assertEqual(result['steps']['b']['status'],'pending')
    def test_real_goal_critic_repairs_same_checkpoint(self):
        root=Path(self.tmp.name)/'demo'
        import os
        manifest=Path(os.environ['CAPTION_DATASET_MANIFEST'])
        a=run(manifest,root,slice_calls=4,budget=5);self.assertEqual(a['status'],'paused')
        self.assertEqual(a['remaining_call_budget'],1)
        b=run(manifest,root,budget=5);self.assertEqual(b['status'],'completed');self.assertEqual(b['used_calls'],5)
        self.assertEqual(b['remaining_call_budget'],0)
        self.assertTrue(b['steps']['critic']['result']['needs_repair'])
        self.assertTrue(b['steps']['final']['result']['verified_complete'])
        self.assertEqual(b['steps']['short']['result']['checkpoint_sha256'],b['steps']['repair']['result']['checkpoint_sha256'])
        self.assertEqual(run(manifest,root,budget=5)['used_calls'],5)

