import unittest
import sys
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from review_clips import load_split
import paired_eval as pe
import phase1_plan as plan


class FullTests(unittest.TestCase):
    def setUp(self):
        self.split = {}
        for key in ('dev','heldout'):
            group = load_split(key)
            self.split[key] = [next(r for r in group if r.stage1_input.should_investigate==flag)
                               for flag in (True,False)]

    @patch("llm.chat_with_tools", side_effect=AssertionError)
    def test_entire_pool_routes_skips_locally(self, chat):
        import full_eval as fe
        for split,group in self.split.items():
            routes=fe.routing(group)
            self.assertEqual(routes['clips'],2)
            self.assertEqual(routes['stage2'],1)
            self.assertEqual(sum(routes['skips'].values()),1)
            self.assertNotIn('transcript',str(routes))
        chat.assert_not_called()

    def test_full_grid_counts_all_models_and_only_charges_each_draft_once(self):
        self.assertEqual(len(pe.CATALOG),9)
        self.assertEqual(len({c.model for c in pe.CATALOG.values()}),9)
        models={name:dict(research_usd=1,verification_usd=2) for name in pe.CATALOG}
        grid=plan.price_grid(models)
        self.assertEqual(grid['research_batches'],9)
        self.assertEqual(grid['verification_batches'],81)
        self.assertEqual(grid['estimated_usd'],171)

    def test_heldout_requires_explicit_matching_partition(self):
        records=self.split['heldout']
        handle=records[0].stage1_input.handle
        urls={handle:['https://example.org']}
        pages={handle:{'https://example.org':'text '*100}}
        with self.assertRaises(ValueError):
            pe.snapshot_id(records,urls,pages)
        self.assertTrue(pe.snapshot_id(records,urls,pages,split='heldout'))
        with self.assertRaises(ValueError):
            pe.snapshot_id(records+self.split['dev'],urls,pages,split='heldout')

    def test_full_preflight_rejects_partial_or_mixed_sources(self):
        import full_eval as fe
        urls=fe.heldout_manifest()
        self.assertFalse(set(urls) & set(pe.manifest(v2=True)))
        self.assertTrue(all(g and all(u.startswith('https://') for u in g) for g in urls.values()))
        for r in load_split('heldout'):
            if r.stage1_input.should_investigate:
                self.assertIn(r.stage1_input.handle,urls)

    def test_full_pool_uses_direct_source_for_gundry(self):
        from review_clips import review_pool
        with patch('public_clips.load_public',return_value=[]), patch('shofo_review.load_proposals',return_value=[]):
            _, held = review_pool(Path('data'),Path('private'))
        cases=[r for r in held if r.stage1_input.handle=='drstevengundry' and r.ground_truth.expected_action=='show']
        self.assertEqual(len(cases),3)
        for r in cases:
            self.assertIn('https://drgundry.com/about/',[s.url for s in r.ground_truth.verified_sources])
            self.assertFalse(r.ground_truth.human_reviewed)

    def test_separate_excerpts_can_be_reviewed_after_choice(self):
        from review_clips import render
        records=self.split['heldout']
        pages={records[0].stage1_input.handle:{'https://example.org':'final evidence'}}
        html=render(records,heldout_evidence=pages)
        self.assertIn('final evidence',html)
        self.assertNotIn('final evidence',render(self.split['dev'],heldout_evidence=pages))

    def test_matrix_requires_every_pair_and_every_case(self):
        import full_eval as fe
        records = self.split['dev']
        key = records[0].id
        models=[c.model for c in pe.CATALOG.values()]
        rows={(a,b):{key:dict(researcher=a,verifier=b)} for a in models for b in models}
        fe.require_complete(records,rows)
        rows[models[0],models[1]].clear()
        with self.assertRaises(ValueError):
            fe.require_complete(records,rows)
        rows.pop((models[0],models[1]))
        with self.assertRaises(ValueError):
            fe.require_complete(records,rows)

    def test_rehearsal_uses_each_claim_81_times_and_zero_calls_for_skips(self):
        import full_eval as fe
        import tempfile
        records=self.split['dev']
        t = records[0].stage1_input
        pages={t.handle:{'https://example.org':'content '*100}}
        with tempfile.TemporaryDirectory() as tmp, patch('llm.chat_with_tools',side_effect=AssertionError), \
                patch('verifier.fetch_url',side_effect=AssertionError):
            runs=fe.run_matrix(records,pages,Path(tmp),fe.scripted)
            self.assertEqual(len(runs),81)
            self.assertEqual(len({rows[records[0].id]['research_id'] for rows in runs.values()}),9)
            self.assertTrue(all(set(rows)=={records[0].id} for rows in runs.values()))
            with self.assertRaises(ValueError):
                fe.run_matrix(records,pages,Path(tmp),fe.live_transport)

    def test_live_or_scoring_needs_approved_records(self):
        import full_eval as fe
        for mode in [['--live-all'],['--score','grades']]:
            with patch('sys.argv',['full_eval.py','--shofo','x','--public-dir','y',*mode]), \
                    patch('sys.stderr'),patch('llm.chat_with_tools') as api:
                with self.assertRaises(SystemExit):
                    fe.main()
                api.assert_not_called()

    def test_full_grading_round_trip_binds_each_split(self):
        import full_eval as fe
        import json
        import tempfile
        records=self.split['heldout']
        pages={records[0].stage1_input.handle:{'https://example.org':'evidence '*100}}
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            runs=fe.run_matrix(records,pages,root/'cache',fe.scripted)
            fe.save_run(root,'heldout','sample',records,pages,runs)
            sheet=pe.grade_sheet(next(iter(runs.values())),records,pages)
            name=pe.fingerprint(sheet)
            self.assertIn(name+'.json',(root/(name+'.html')).read_text())
            for item in sheet.values():
                item.update(supported=False,relevant=True)
            pe.write(root/(name+'.json'),sheet)
            for split,snapshot in [('dev','sample'),('heldout','changed'),('heldout','sample')]:
                with self.assertRaises(ValueError):
                    fe.score_run(root,split,snapshot,records,pages,root)
            for r in records:
                r.ground_truth.human_reviewed=True
            metrics=fe.score_run(root,'heldout','sample',records,pages,root)
            self.assertTrue(metrics['complete'])
            self.assertEqual(len(metrics['pairs']),81)
            self.assertEqual(len(metrics['researchers']),9)
            raw=json.loads((root/'run.json').read_text())
            raw['runs'].pop()
            pe.write(root/'run.json',raw)
            with self.assertRaises(ValueError):
                fe.score_run(root,'heldout','sample',records,pages,root)
