import json
import unittest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import review_clips as review
from real_clips_dataset import load_split


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.records = load_split("dev")[:2]
        self.entries = review.entries(self.records)
        self.decisions = {
            item["id"]: dict(version=item["version"], decision="approve",
                             initial="show", note="")
            for item in self.entries
        }

    def test_only_complete_approvals_release_labels(self):
        ready = review.reviewed(self.records, self.decisions)
        self.assertTrue(all(r.ground_truth.human_reviewed for r in ready))
        self.assertFalse(self.records[0].ground_truth.human_reviewed)
        item = self.decisions[self.records[0].id]
        for decision in ["flag", "unsure", ""]:
            with self.subTest(decision=decision), self.assertRaises(ValueError):
                review.reviewed(self.records, {**self.decisions, self.records[0].id:
                                              dict(item, decision=decision)})
        with self.assertRaises(ValueError):
            review.reviewed(self.records, {})

    def test_reframes_real_answer_is_shown_without_undoing_a_review(self):
        clip = self.records[0].id
        run = {clip: {"outcome": "claim", "stage1": {"claim_query": "Juice cures"}, "verdict": {
            "level": 0, "badge": None, "takeaway": "", "receipts": [],
            "claim_context": {"badge": "No proof it cures", "takeaway": "No trials.", "receipts": []}}}}
        html = review.render(self.records, reframe=run)
        self.assertIn("No proof it cures", html)
        self.assertIn(self.decisions[clip]["version"], html)  # Same version, so the saved review still counts.
        self.assertNotIn("No proof it cures", review.render(self.records))

    def test_stage1_page_shows_the_models_reason_and_keeps_clip_versions(self):
        clip = self.records[0].id
        html = review.render_stage1(self.records, {clip: {
            "should_investigate": False, "why": "a joke", "claim_query": None, "by": "Stand-in"}})
        rows = json.loads(html.split("const rows=", 1)[1].split(";\n", 1)[0])
        self.assertEqual([r["version"] for r in rows], [e["version"] for e in self.entries])
        self.assertEqual((rows[0]["guess"]["why"], rows[1]["guess"]), ("a joke", None))
        self.records[0].clip.caption = "</script><script>alert(1)</script>"
        self.assertNotIn("</script><script>alert", review.render_stage1(self.records, {}))

    def test_stage1_page_labels_the_caption_and_transcript_apart(self):
        page = (Path(__file__).parents[1] / "stage1_review.html").read_text()
        self.assertRegex(page, r'<div class="text"><h3>Caption</h3><p id="caption">')
        self.assertRegex(page, r'<div class="text"><div class="row"><h3>Transcript</h3><button id="copy">')

    def test_yes_to_a_badge_waits_for_the_reason(self):
        page = (Path(__file__).parents[1] / "stage1_review.html").read_text()
        self.assertIn("if(k==='yes'){draw();$('badgeNote').focus()}else move(i+1)", page)
        self.assertIn('<button id="badgeNext" hidden>', page)

    def test_a_refresh_reopens_the_last_clip_viewed(self):
        page = (Path(__file__).parents[1] / "stage1_review.html").read_text()
        self.assertIn("localStorage.setItem('reframe-last-clip',rows[i].id)", page)
        self.assertIn("i=kept>=0?kept:first<0?0:first", page)
        self.assertIn("if(kept<0&&i===start", page)  # Online labels arrive later and must not move the page.

    def test_hosted_stage1_page_loads_no_outside_player(self):
        local, hosted = review.render_stage1(self.records, {}), review.render_stage1(self.records, {}, hosted=True)
        self.assertIn("const HOSTED=false", local)
        self.assertIn("Content-Security-Policy", local)
        self.assertIn("const HOSTED=true", hosted)
        self.assertNotIn("Content-Security-Policy", hosted)  # The host sets its own, and this one would block saving.

    def test_drafted_ties_stay_out_of_the_public_page(self):
        truth = next(r for r in load_split("dev") if r.ground_truth.expected_action == "show")
        drafts = review.drafts([truth])
        tie = truth.ground_truth.relevant_tie_summary
        self.assertEqual(drafts[truth.id]["tie"], tie)
        self.assertTrue(drafts[truth.id]["sources"][0]["url"].startswith("https://"))
        local = review.render_stage1([truth], {})
        self.assertIn(json.dumps(tie)[1:-1], local)
        self.assertNotIn(json.dumps(tie)[1:-1], review.render_stage1([truth], {}, hosted=True))

    def test_a_clip_nobody_drafted_a_check_for_has_no_draft(self):
        skipped = next(r for r in load_split("dev") if not r.ground_truth.expected_stage1)
        self.assertEqual(review.drafts([skipped]), {})

    def test_changes_invalidate_prior_approval(self):
        self.records[0].ground_truth.rationale += " New evidence."
        with self.assertRaises(ValueError):
            review.reviewed(self.records, self.decisions)

    def test_untrusted_text_cannot_end_script(self):
        self.records[0].clip.caption = "</script><script>alert(1)</script>"
        self.assertNotIn(self.records[0].clip.caption, review.render(self.records))
        self.assertNotIn("transcript", json.dumps(self.decisions))

    def test_candidates_are_separate_and_unique(self):
        path = Path(review.__file__).parent / "datasets" / "v2_candidates.json"
        candidates = json.loads(path.read_text())
        seen = {r.clip.platform_handle.lower() for r in load_split("dev")+load_split("heldout")}
        ids = set()
        for c in candidates:
            self.assertNotIn(c["creator"].lower(), seen)
            self.assertNotIn(c["video_id"], ids)
            self.assertNotIn("ground_truth", c)
            self.assertEqual(c["url"], f'https://www.tiktok.com/@{c["creator"]}/video/{c["video_id"]}')
            seen.add(c["creator"].lower())
            ids.add(c["video_id"])

    def test_only_canonical_clip_links_can_be_embedded(self):
        self.assertEqual(review.player_url('instagram', 'https://www.instagram.com/example/reel/A_b-01/'),
                         'https://www.instagram.com/reel/A_b-01/embed/')
        self.assertEqual(review.player_url('tiktok', 'https://www.tiktok.com/@sample/video/7250012345678901234'),
                         'https://www.tiktok.com/player/v1/7250012345678901234?autoplay=0&rel=0&description=0&music_info=0')
        for url in ('http://www.instagram.com/user/reel/code/',
                    'https://www.instagram.com.evil.org/user/reel/code/',
                    'https://www.instagram.com/user/reel/code/?data=private',
                    'https://www.instagram.com/user/reel/%2f..',
                    'https://www.instagram.com/user/reel/../',
                    'https://www.instagram.com/user/reel/code/extra',
                    'https://www.tiktok.com/@person/video/123'):
            self.assertIsNone(review.player_url('instagram',url))
        self.assertIsNone(review.player_url('tiktok','https://www.tiktok.com/@sample/video/invalid'))

    def test_player_is_presentation_only(self):
        records = load_split('dev') + load_split('heldout')
        html = review.render(records)
        rows = json.loads(html.split('const rows=',1)[1].split(';\n',1)[0])
        for item, before in zip(rows,review.entries(records),strict=True):
            self.assertTrue(item['player_url'])
            self.assertEqual(item['version'],before['version'])
            self.assertNotIn('player_url', before)
        self.assertTrue('frame-src https://www.instagram.com https://www.tiktok.com' in html)
        self.assertFalse('<details open>' in html)

    def test_local_video_stays_in_the_browser(self):
        html = review.render([])
        self.assertIn('media-src blob:',html)
        self.assertIn('type="file" accept="video/*"',html)
        self.assertIn('URL.revokeObjectURL',html)

    def test_proposals_explain_the_action_without_changing_records(self):
        records = load_split('dev') + load_split('heldout')
        html = review.render(records)
        rows = json.loads(html.split('const rows=',1)[1].split(';\n',1)[0])
        for row, original in zip(rows, review.entries(records), strict=True):
            self.assertTrue(row['why'].strip())
            self.assertEqual(row['version'], original['version'])
            self.assertNotIn('why', original)
            if row['stage1_input']['trigger_reason'] == 'in_post_disclosure':
                self.assertIn('disclos', row['why'])
            if row['ground_truth']['expected_action'] == 'show':
                self.assertNotEqual(row['why'], row['ground_truth']['rationale'])
        self.assertTrue('Hide suggestions until I choose' in html)

    def test_changed_badge_proposal_drops_old_explanation(self):
        row = next(r for r in review.entries(load_split('dev'))
                   if r['ground_truth']['expected_action'] == 'show')
        notes = json.loads((review.HERE / 'datasets/review_relevance.json').read_text())
        self.assertEqual(review.explanation(row, notes), notes[row['id']]['why'])
        row['version'] = 'changed'
        self.assertNotEqual(review.explanation(row, notes), notes[row['id']]['why'])

    def test_optional_reason_is_separate_from_corrections(self):
        html = review.render([])
        self.assertIn('<textarea id="explanation" rows="2"',html)
        self.assertIn('id="guidance"',html)

    def test_proposal_visible_before_video_and_at_choice(self):
        html = review.render([])
        self.assertIn('Drafted label', html)
        self.assertNotIn('Reframe proposes', html)  # Those labels never came from running Reframe.
        self.assertLess(html.index('id="action"'), html.index('id="player"'))
        self.assertLess(html.index('id="choiceProposal"'), html.index('id="choices"'))
        self.assertNotIn('For a spouse', html)

    def test_keyboard_shortcuts_are_accessible_and_collapsed(self):
        html = review.render(self.records)
        self.assertIn('<details id="shortcuts"><summary>Keyboard shortcuts</summary>', html)
        self.assertNotIn('<details open>', html)
        self.assertNotIn('<details id="shortcuts" open', html)
        self.assertIn(':focus-visible', html)
        for shortcut in (
            'aria-keyshortcuts="a"',
            'aria-keyshortcuts="f"',
            'aria-keyshortcuts="r"',
            'aria-keyshortcuts="ArrowLeft"',
            'aria-keyshortcuts="ArrowRight"',
            'aria-keyshortcuts="n"',
            'aria-keyshortcuts="t"',
        ):
            self.assertIn(shortcut, html)
        self.assertIn("aria-keyshortcuts", html)
        self.assertIn("addEventListener('keydown'", html)
        self.assertIn("e.isComposing", html)
        self.assertIn("e.key==='Escape'", html)
        # Ensure version hashes remain identical to original entries.
        rows = json.loads(html.split('const rows=', 1)[1].split(';\n', 1)[0])
        self.assertEqual([r['version'] for r in rows], [e['version'] for e in self.entries])

