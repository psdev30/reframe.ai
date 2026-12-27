import copy
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import paired_eval as pe
from review_clips import load_split
from comparison_grid import compare


class GridTests(unittest.TestCase):
    def setUp(self):
        self.record = next(r for r in load_split('dev') if r.ground_truth.expected_action == 'show')
        self.record.ground_truth.human_reviewed = True
        t = self.record.stage1_input
        self.pages = {t.handle:{'https://example.org':'Example role'}}
        self.row = dict(research_id='abc', researcher='R', verifier='V', alone='show', verified='show',
                        research_cost=.01, verifier_cost=.02, research_ms=80, verify_ms=40,
                        evidence_id=pe.fingerprint(self.pages[t.handle]),input_id=pe.fingerprint(t.model_dump()),
                        draft=dict(badge='Fixture'))
        self.rows = {self.record.id:self.row}
        self.grades = pe.grade_sheet(self.rows, [self.record],self.pages)
        self.grades[self.record.id].update(supported=False,relevant=True)
        self.other = copy.deepcopy(self.rows)
        self.other[self.record.id].update(verifier='V2',verified='silent')

    def grid(self, rows, grades):
        return compare([(self.rows,self.grades),(rows,grades)], [self.record],self.pages)

    def test_counts_one_research_charge_across_verifiers(self):
        data=self.grid(self.other,self.grades)
        self.assertAlmostEqual(data['cost_usd'],.05)
        self.assertEqual(len(data['researchers']),1)
        self.assertEqual(len(data['pairs']),2)
        self.assertTrue(data['complete'])
        self.other[self.record.id]['verifier_cost']=None
        self.assertIsNone(self.grid(self.other,self.grades)['cost_usd'])

    def test_reject_mismatches(self):
        for edit in [dict(research_id='other'),dict(verifier='V'),dict(research_cost=.02),
                     dict(draft={'badge':'Changed'})]:
            altered = {self.record.id:dict(self.other[self.record.id], **edit)}
            with self.assertRaises(ValueError):
                self.grid(altered,self.grades)
        with self.assertRaises(ValueError):
            self.grid({}, {})
        grades=copy.deepcopy(self.grades)
        grades[self.record.id].update(supported=True)
        with self.assertRaises(ValueError):
            self.grid(self.other,grades)

    def test_cannot_reuse_one_research_id_for_two_models(self):
        self.other[self.record.id]['researcher']='R2'
        with self.assertRaises(ValueError):
            self.grid(self.other,self.grades)

    def test_same_creator_check_requires_both_correct_and_real_silence(self):
        from comparison_grid import same_creator
        other=self.record.model_copy(deep=True)
        other.id='unrelated'
        other.ground_truth.expected_action='silent'
        records=[self.record,other]
        self.grades[self.record.id].update(supported=True,relevant=True)
        self.rows['unrelated']=dict(alone='show',verified='silent')
        self.grades['unrelated']=dict(supported=True,relevant=False)
        result=same_creator(self.rows,records,self.grades)
        self.assertEqual(result,dict(creators=1,alone_all_correct=0,verified_all_correct=1))
        self.rows['unrelated']['verified']='error'
        self.assertEqual(same_creator(self.rows,records,self.grades)['verified_all_correct'],0)
        self.assertEqual(same_creator(self.other,records,self.grades)['creators'],0)
