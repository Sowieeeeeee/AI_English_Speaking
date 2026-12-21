"""Run with python -B -m unittest experiments.realtime.test_offline_coach."""

import asyncio
import unittest

from .offline_coach import (
    COMMITTED, FAILED, FINAL, HiggsSession, OfflineCoach, QwenSession, Suggestion,
    TurnBoundary, demo, example_review,
)

EXAMPLE = "Yesterday I go to the park."


def frames(gate, speaking, duration_ms):
    return [event for _ in range(duration_ms // 20) if (event := gate.frame(speaking))]


class BoundaryTests(unittest.TestCase):
    def test_release_commits_once_and_never_from_silence(self):
        gate = TurnBoundary(push_to_talk=True)
        self.assertIsNone(gate.release())
        frames(gate, True, 1000)
        self.assertEqual(frames(gate, False, 2000), [])
        self.assertEqual(gate.release(), "commit")
        self.assertIsNone(gate.release())

    def test_unknown_and_unfinished_allow_thinking_time(self):
        for hint in (None, False):
            gate = TurnBoundary()
            frames(gate, True, 2800)
            gate.hint(gate.last_voice_ms, complete=hint)
            self.assertEqual(frames(gate, False, 900), ["prepare"])
            self.assertEqual(frames(gate, True, 500), ["cancel_prepare"])
            self.assertEqual(frames(gate, False, 980), ["prepare"])
            self.assertEqual(frames(gate, False, 20), ["commit"])
            self.assertEqual(frames(gate, False, 1500), [])

    def test_matching_completion_hint_can_commit_at_400_ms(self):
        gate = TurnBoundary()
        frames(gate, True, 2000)
        self.assertEqual(frames(gate, False, 300), ["prepare"])
        gate.hint(2000, complete=True)
        self.assertEqual(frames(gate, False, 80), [])
        self.assertEqual(frames(gate, False, 20), ["commit"])

    def test_renewed_speech_invalidates_old_hint(self):
        gate = TurnBoundary()
        frames(gate, True, 2000)
        gate.hint(2000, complete=True)
        frames(gate, False, 340)
        self.assertEqual(frames(gate, True, 300), ["cancel_prepare"])
        gate.hint(2000, complete=True)
        self.assertEqual(frames(gate, False, 900), ["prepare"])

    def test_no_voice_never_commits(self):
        self.assertEqual(frames(TurnBoundary(), False, 5000), [])

    def test_wrong_completion_hint_can_cut_a_thinking_pause_short(self):
        gate = TurnBoundary()
        frames(gate, True, 2000)
        gate.hint(2000, complete=True)
        self.assertEqual(frames(gate, False, 900), ["prepare", "commit"])
        self.assertEqual(gate.now_ms, 2400)
        self.assertTrue(gate.committed)


def submit(coach, epoch, item, text=EXAMPLE, kind=FINAL):
    coach.observe(epoch, {"type": COMMITTED, "item_id": item})
    coach.observe(epoch, {"type": kind, "item_id": item, "transcript": text})


class CoachTests(unittest.IsolatedAsyncioTestCase):
    async def test_both_adapters_receive_audio_while_prior_review_is_blocked(self):
        for adapter in (HiggsSession, QwenSession):
            with self.subTest(adapter=adapter.route):
                report = await demo(adapter)
                self.assertEqual(report["events"], [
                    "audio_received", "review_started", "audio_received", "review_released"])
                self.assertEqual(report["mock_audio_bytes"], 960)
                self.assertEqual(report["response_requests"], 2)
                self.assertEqual(report["before_confirmation"], [])
                self.assertEqual(report["after_confirmation"], [("simple_past", 2)])

    async def test_unknown_interim_output_and_failed_transcripts_do_not_score(self):
        async with OfflineCoach(example_review) as coach:
            epoch = coach.connect()
            coach.observe(epoch, {"type": FINAL, "item_id": "uncommitted", "transcript": EXAMPLE})
            submit(coach, epoch, "partial", kind="conversation.item.input_audio_transcription.delta")
            submit(coach, epoch, "bot", kind="response.audio_transcript.done")
            submit(coach, epoch, "failed", kind=FAILED)
            submit(coach, epoch, "blank", " ")
            self.assertNotIn((epoch, "uncommitted"), coach.states)
            self.assertEqual(coach.states[(epoch, "failed")], "unavailable")
            self.assertEqual(coach.states[(epoch, "blank")], "unavailable")
            self.assertTrue(coach.jobs.empty())

    async def test_duplicate_delivery_and_confirmation_cannot_inflate_count(self):
        async with OfflineCoach(example_review) as coach:
            e = coach.connect()
            submit(coach, e, "a")
            submit(coach, e, "a")
            await coach.jobs.join()
            coach.confirm((e, "a"))
            coach.confirm((e, "a"))
            self.assertEqual(coach.practice_topics(), [])
            submit(coach, e, "b", "Yesterday I go to the library.")
            await coach.jobs.join()
            coach.confirm((e, "b"))
            self.assertEqual(coach.practice_topics(), [("simple_past", 2)])
            coach.withdraw((e, "a"))
            self.assertEqual(coach.practice_topics(), [])

    async def test_reconnect_rejects_stale_results_even_if_id_is_reused(self):
        async with OfflineCoach(example_review) as coach:
            old = coach.connect()
            coach.observe(old, {"type": COMMITTED, "item_id": "a"})
            new = coach.connect()
            coach.observe(new, {"type": COMMITTED, "item_id": "a"})
            coach.observe(old, {"type": FINAL, "item_id": "a", "transcript": EXAMPLE})
            self.assertEqual(coach.states[(old, "a")], "missing")
            self.assertEqual(coach.states[(new, "a")], "waiting")
            submit(coach, new, "a", "Yesterday I went to the park.")
            await coach.jobs.join()
            self.assertEqual(coach.states[(new, "a")], "no_suggestion")

    async def test_unverified_quotes_and_normalized_text_do_not_create_findings(self):
        async def bad_review(text):
            return Suggestion(12, "go", "went", "simple_past")

        async with OfflineCoach(bad_review) as coach:
            e = coach.connect()
            submit(coach, e, "a", "Yesterday I went to the park.")
            await coach.jobs.join()
            self.assertEqual(coach.states[(e, "a")], "unsupported_quote")
            self.assertEqual(coach.db.execute("SELECT count(*) FROM feedback").fetchone(), (0,))

    async def test_withdrawal_during_review_cannot_resurrect_a_mistake(self):
        started, finish = asyncio.Event(), asyncio.Event()

        async def wait_for_edit(text):
            started.set()
            await finish.wait()
            return await example_review(text)

        async with OfflineCoach(wait_for_edit) as coach:
            e = coach.connect()
            submit(coach, e, "a")
            await asyncio.wait_for(started.wait(), 1)
            coach.withdraw((e, "a"))
            finish.set()
            await coach.jobs.join()
            self.assertEqual(coach.states[(e, "a")], "withdrawn")
            self.assertEqual(coach.db.execute("SELECT count(*) FROM feedback").fetchone(), (0,))

    async def test_timeout_failure_and_full_queue_leave_the_worker_usable(self):
        async def reviewer(text):
            if text == "timeout":
                await asyncio.Event().wait()
            if text == "error":
                raise ValueError("test-only error")
            return await example_review(text)

        async with OfflineCoach(reviewer, capacity=1, timeout=0.05) as coach:
            e = coach.connect()
            submit(coach, e, "a", "timeout")
            submit(coach, e, "b")
            self.assertEqual(coach.states[(e, "b")], "skipped_full")
            await asyncio.wait_for(coach.jobs.join(), 1)
            self.assertEqual(coach.states[(e, "a")], "timeout")
            submit(coach, e, "c", "error")
            await coach.jobs.join()
            self.assertEqual(coach.states[(e, "c")], "failed")
            submit(coach, e, "d")
            await coach.jobs.join()
            self.assertEqual(coach.states[(e, "d")], "proposed")


if __name__ == "__main__":
    unittest.main()
