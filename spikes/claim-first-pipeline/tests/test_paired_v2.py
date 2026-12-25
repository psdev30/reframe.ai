import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import paired_eval as pe
import review_clips as review


class ExpandedTests(unittest.TestCase):
    def setUp(self):
        self.record = next(r for r in review.load_split('dev') if r.stage1_input.should_investigate)
        self.handle = self.record.stage1_input.handle
        self.urls = {self.handle: ['https://example.org/bio']}
        self.pages = {self.handle: {self.urls[self.handle][0]: 'evidence ' * 40}}

    def test_manifest_is_development_only(self):
        root = pe.HERE / 'datasets'
        refs = {r['video_id']: r['creator'] for r in json.loads((root/'public_candidates.json').read_text())}
        additions = json.loads((root/'public_proposals.json').read_text()) + json.loads((root/'v2_proposals.json').read_text())
        urls = pe.manifest(v2=True)
        expected = set(pe.manifest())
        for item in additions:
            handle = item.get('creator') or refs[item['video_id']]
            if item['split'] == 'dev':
                expected.add(handle)
                for source in item.get('sources', []):
                    self.assertIn(source['url'], urls[handle])
            else:
                self.assertNotIn(handle, urls)
        self.assertEqual(set(urls), expected)
        for group in urls.values():
            self.assertTrue(group and all(url.startswith('https://') for url in group))

    def test_review_and_runner_share_splits(self):
        addition = self.record.model_copy(deep=True)
        addition.id = 'new'
        with patch('public_clips.load_public', return_value=[addition]), patch('shofo_review.load_proposals', return_value=[]), patch('review_clips.validate_dataset_splits',return_value=[]):
            dev, heldout = review.review_pool(Path('shofo'), Path('public'))
        self.assertEqual(dev[-1].id, 'new')
        self.assertFalse(any(r.id == 'new' for r in heldout))

    def test_packet_integrity(self):
        dev = [self.record]
        meta = pe.snapshot_id(dev, self.urls, self.pages)
        self.record.stage1_input.claim_query += ' Updated'
        self.assertNotEqual(meta, pe.snapshot_id(dev, self.urls, self.pages))
        with self.assertRaises(ValueError):
            pe.snapshot_id(dev, self.urls, {})
        with self.assertRaises(ValueError):
            pe.snapshot_id(dev, self.urls, {self.handle:{'https://example.org/bad':'wrong'}})
        with self.assertRaises(ValueError):
            pe.snapshot_id(review.load_split('heldout'), self.urls, self.pages)

    def test_run_is_bound_to_the_expanded_snapshot(self):
        rows = {self.record.id: {'alone':'silent'}}
        run = pe.expanded_run(rows, 'abcd')
        self.assertEqual(pe.read_expanded_run(run, 'abcd'), rows)
        for other in [rows, pe.expanded_run(rows, 'stale'), pe.expanded_run({}, 'abcd')]:
            with self.assertRaises(ValueError):
                pe.read_expanded_run(other, 'abcd')

    def test_v2_needs_both_inputs_and_approval_for_live_calls(self):
        for flags in [['--v2'], ['--public-dir', 'private'], ['--v2','--public-dir','private','--shofo','metadata','--live']]:
            with patch('sys.argv',['paired_eval.py', *flags]), patch('sys.stderr'), patch('llm.chat_with_tools') as chat:
                with self.assertRaises(SystemExit):
                    pe.main()
                chat.assert_not_called()

    def test_full_v2_grade_path_with_fixture_approvals(self):
        import io
        import tempfile

        dev = [self.record]
        held = review.load_split('heldout')[:1]
        row = dict(alone='show', verified='silent', draft={'badge':'Fixture'},
                   evidence_id=pe.fingerprint(self.pages[self.handle]),
                   input_id=pe.fingerprint(self.record.stage1_input.model_dump()),
                   research_ms=5, verify_ms=2)
        run = pe.expanded_run({self.record.id: row}, pe.snapshot_id(dev, self.urls, self.pages))
        decisions = {r['id']:dict(version=r['version'], decision='approve', initial='unsure')
                     for r in review.entries(dev + held)}
        with tempfile.TemporaryDirectory() as tmp, patch.object(pe, 'CACHE', Path(tmp)), \
                patch.object(pe, 'manifest', return_value=self.urls), \
                patch.object(pe, 'review_pool', return_value=(dev,held)), \
                patch('llm.chat_with_tools', side_effect=AssertionError):
            root = Path(tmp)/'v2'
            root.mkdir()
            pe.write(root/'dev.json', self.pages)
            pe.write(root/'run.json', run)
            argv = ['paired_eval.py','--v2','--public-dir','private','--shofo','metadata',
                    '--grade-run',str(root/'run.json')]
            with patch('sys.argv', argv), patch('sys.stdout',new_callable=io.StringIO):
                pe.main()
            path = next(root.glob('grades-*.json'))
            grades = json.loads(path.read_text())
            self.assertNotIn('verified', grades[self.record.id])
            grades[self.record.id].update(supported=False, relevant=True)
            pe.write(path, grades)
            argv += ['--grades',str(path),'--decisions',str(root/'owner.json')]
            with patch('sys.argv', argv), patch('sys.stdout',new_callable=io.StringIO) as out:
                pe.write(root/'owner.json', decisions)
                pe.main()
                report = json.loads(out.getvalue())
                self.assertTrue(report['complete'])
                self.assertEqual(report['alone']['unsupported'], 1)
                self.assertEqual(report['verified']['unsupported'], 0)
                decisions[held[0].id]['decision']='flag'
                pe.write(root/'owner.json', decisions)
                with self.assertRaises(ValueError):
                    pe.main()

    def test_selected_public_passages_survive_truncation(self):
        url = self.urls[self.handle][0]
        page = 'Organization introduction. ' * 250 + 'Section one. ' + 'a' * 5000 + 'Section two.'
        packet = pe.freeze(self.urls, lambda _: dict(ok=True, text=page),
                           passages={url:['Section one.', 'Section two.']})
        text = packet[self.handle][url]
        self.assertLessEqual(len(text), 3000)
        self.assertTrue(text.startswith('Organization introduction.'))
        self.assertIn('Section one.', text)
        self.assertIn('Section two.', text)
        with self.assertRaises(ValueError):
            pe.freeze(self.urls, lambda _: dict(ok=True, text=page), passages={url:['Missing section']})

    def test_private_review_shows_only_eligible_evidence_after_choice(self):
        self.pages[self.handle][self.urls[self.handle][0]] = 'Excerpt </script><script>alert(1)</script>'
        html = review.render([self.record], evidence=self.pages)
        self.assertIn('Excerpt',html)
        self.assertNotIn('Excerpt </script>',html)
        self.assertNotIn('Excerpt',review.render(review.load_split('heldout'), evidence=self.pages))
        self.assertNotIn('Excerpt',review.render([], evidence=self.pages))

    def test_v2_review_cautions_are_private_and_need_fresh_approval(self):
        with patch('public_clips.load_public',return_value=[]), patch('shofo_review.load_proposals',return_value=[]):
            dev, _ = review.review_pool(Path('metadata'), Path('public'))
        original = {r.id:r for r in review.load_split('dev')}
        changed = [r for r in dev if r.ground_truth != original[r.id].ground_truth]
        self.assertGreater(len(changed),0)
        for r in changed:
            self.assertFalse(r.ground_truth.human_reviewed)
            self.assertEqual(r.stage1_input, original[r.id].stage1_input)
            self.assertNotEqual(review.entries([r])[0]['version'],review.entries([original[r.id]])[0]['version'])
