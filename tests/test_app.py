import datetime
import tempfile
import unittest
from pathlib import Path

from rep.app import ANSWER_DONE, ANSWER_LATER, ANSWER_SKIP, COMMAND_TAKEN, STAGE_RATE, STATUS_ALREADY_TAKEN, App
from rep.away import HOME
from rep.paths import Paths
from rep.progression import RATING_EASY, Challenge, KIND_HARD, target_of
from rep.charts import phone_stats_text, stats_text
from rep.store import EVENT_CREATINE, EVENT_SESSION, EVENT_SET, EVENT_SKIP, FileStore, load_events
from tests.helpers import FIXED_NOW, config_with, default_pack, seeded_random

NO_CHECKS = {"pause_files": [], "check_microphone": False, "check_screen_share": False}
PUSH_CHALLENGE = Challenge(KIND_HARD, "push", "push_up", "clap_push_up")
REPS_DONE = 30
REST_DAYS = 3
AWAY_HOUR = "14"
OLD_AWAY_DAY = "2026-11-01"
TODAY = FIXED_NOW.date()
ONE_DAY = datetime.timedelta(days=1)
YESTERDAY = (TODAY - ONE_DAY).isoformat()
TWO_DAYS_AGO = (TODAY - 2 * ONE_DAY).isoformat()
TOMORROW = (TODAY + ONE_DAY).isoformat()
UNREADABLE_DAY = "someday"
CREATINE = "creatine"
REMINDER_OFF = "off"
ONE_DAY_STREAK = 1
THREE_DAY_STREAK = 3
ONE_DAY_STREAK_LINE = "Creatine streak 1 days"


class RecordingNotifier:
    def __init__(self):
        self.cards = []

    def show(self, card):
        self.cards.append(card)


class AppTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        root = Path(self.directory.name)
        self.paths = Paths(root / "config", root / "state")
        self.notifier = RecordingNotifier()
        self.app = self.fresh_app()

    def tearDown(self):
        self.directory.cleanup()

    def fresh_app(self):
        config = config_with(conditions=NO_CHECKS, display={"notifier": "terminal", "quickshell_kind": "workout",
                                                             "line_command": ""})

        return App(FileStore(self.paths), config, default_pack(), self.notifier, seeded_random(), clock=lambda: FIXED_NOW)

    def token(self):
        return self.app.state["pending"]["token"]

    def test_done_then_a_rating_logs_exactly_one_set_even_when_clicked_twice(self):
        self.app.start_challenge(PUSH_CHALLENGE)
        token = self.token()

        self.app.answer(token, ANSWER_DONE)
        self.app.answer(token, ANSWER_DONE)
        self.fresh_app().rate(token, RATING_EASY)
        result = self.fresh_app().rate(token, RATING_EASY)

        sets = [event for event in load_events(self.paths) if event["type"] == EVENT_SET]
        self.assertEqual(len(sets), 1)
        self.assertTrue(result.startswith("ignored"))

    def test_the_reps_actually_done_are_logged_and_the_next_target_grows_from_them(self):
        self.app.start_challenge(PUSH_CHALLENGE)
        token = self.token()

        self.app.answer(token, ANSWER_DONE)
        self.fresh_app().rate(token, RATING_EASY, REPS_DONE)

        sets = [event for event in load_events(self.paths) if event["type"] == EVENT_SET]
        self.assertEqual(sets[0]["amount"], REPS_DONE)
        step = self.app.pack.exercises["clap_push_up"].step
        self.assertEqual(self.fresh_app().state["targets"]["clap_push_up"], REPS_DONE + step)

    def test_the_rating_card_asks_for_the_reps_done_starting_from_the_target(self):
        self.app.start_challenge(PUSH_CHALLENGE)
        target = target_of(self.app.state, self.app.pack, "clap_push_up", self.app.scale)

        self.app.answer(self.token(), ANSWER_DONE)

        self.assertEqual(self.notifier.cards[-1].done_prompt, target)

    def test_an_answer_with_an_old_token_is_ignored(self):
        self.app.start_challenge(PUSH_CHALLENGE)

        result = self.app.answer("stale-token", ANSWER_SKIP)

        self.assertTrue(result.startswith("ignored"))
        self.assertIsNotNone(self.app.state["pending"])

    def test_later_keeps_the_challenge_and_moves_it_by_the_snooze_time(self):
        self.app.start_challenge(PUSH_CHALLENGE)

        self.app.answer(self.token(), ANSWER_LATER)

        snooze_seconds = self.app.config["schedule"]["snooze_minutes"] * 60
        self.assertEqual(self.app.state["next_due"], FIXED_NOW.timestamp() + snooze_seconds)
        self.assertEqual(self.app.state["pending"]["exercise"], "clap_push_up")

    def test_skip_logs_a_skip_and_clears_the_challenge(self):
        self.app.start_challenge(PUSH_CHALLENGE)

        self.app.answer(self.token(), ANSWER_SKIP)

        self.assertIsNone(self.app.state["pending"])
        self.assertEqual([event["type"] for event in load_events(self.paths)], [EVENT_SKIP])

    def test_a_session_is_logged_and_unknown_sessions_are_refused(self):
        self.assertEqual(self.app.log_session("upper"), "logged")
        self.assertTrue(self.app.log_session("arms").startswith("unknown"))

    def test_a_routine_replaces_the_built_in_sessions(self):
        config = config_with(conditions=NO_CHECKS, training={"routine": {"push": ["chest", "biceps"]}})
        app = App(FileStore(self.paths), config, default_pack(), self.notifier, seeded_random(), clock=lambda: FIXED_NOW)

        self.assertEqual(app.log_session("push"), "logged")
        self.assertTrue(app.log_session("upper").startswith("unknown"))
        self.assertEqual(app.today()["sessions"], {"push": "chest + biceps"})
        self.assertEqual(app.today()["trained"], ["push"])

        self.assertEqual([event["type"] for event in load_events(self.paths)], [EVENT_SESSION])

    def test_an_away_day_is_kept_once_and_past_away_days_are_dropped(self):
        self.app.state["away_days"] = {OLD_AWAY_DAY: 9}

        self.app.away("friday", AWAY_HOUR)
        reply = self.fresh_app().away("friday", AWAY_HOUR)

        self.assertEqual(self.fresh_app().state["away_days"], {"2026-11-20": 14})
        self.assertIn("14:00", reply)
        self.fresh_app().away("friday", HOME.capitalize())
        self.assertEqual(self.fresh_app().state["away_days"], {"2026-11-20": None})

    def test_an_away_day_needs_a_known_day_and_an_hour(self):
        self.assertTrue(self.app.away("someday", AWAY_HOUR).startswith("ignored"))
        self.assertTrue(self.app.away("friday", "25").startswith("ignored"))
        self.assertEqual(self.fresh_app().state["away_days"], {})

    def test_a_group_rests_for_some_days_and_zero_days_bring_it_back(self):
        self.app.state["rested"] = {"legs": "2026-11-01"}

        self.app.rest("push", REST_DAYS)
        self.assertEqual(self.fresh_app().state["rested"], {"push": "2026-11-21"})
        self.fresh_app().rest("push", 0)

        self.assertEqual(self.fresh_app().state["rested"], {})
        self.assertTrue(self.app.rest("arms", REST_DAYS).startswith("ignored"))

    def test_a_set_logged_in_one_go_from_the_card_question_records_one_set(self):
        self.app.start_challenge(PUSH_CHALLENGE)
        token = self.token()

        self.app.log_set(token, RATING_EASY, REPS_DONE)
        repeated = self.fresh_app().log_set(token, RATING_EASY, REPS_DONE)

        sets = [event for event in load_events(self.paths) if event["type"] == EVENT_SET]
        self.assertEqual([event["amount"] for event in sets], [REPS_DONE])
        self.assertTrue(repeated.startswith("ignored"))

    def test_noted_reps_move_the_card_to_its_rating_and_wait_for_it(self):
        self.app.start_challenge(PUSH_CHALLENGE)
        token = self.token()

        self.app.note_reps(token, REPS_DONE)

        pending = self.fresh_app().state["pending"]
        self.assertEqual((pending["stage"], pending["typed"]), (STAGE_RATE, REPS_DONE))
        self.assertEqual(self.notifier.cards[-1].title, "How many reps were left?")

    def test_the_state_survives_a_restart_between_the_two_answer_steps(self):
        self.app.start_challenge(PUSH_CHALLENGE)
        token = self.token()
        self.app.answer(token, ANSWER_DONE)

        restarted = self.fresh_app()

        self.assertEqual(restarted.rate(token, RATING_EASY), "rated")


    def creatine_days(self):
        return [event["day"] for event in load_events(self.paths) if event["type"] == EVENT_CREATINE]

    def test_the_creatine_reminder_carries_a_taken_button_for_its_own_day(self):
        self.app.show_nudge(CREATINE)

        buttons = self.notifier.cards[-1].buttons
        self.assertEqual([button.arguments for button in buttons], [(COMMAND_TAKEN, TODAY.isoformat())])

    def test_taken_tapped_twice_logs_the_day_once(self):
        self.app.take_creatine(TODAY.isoformat())
        repeated = self.fresh_app().take_creatine(TODAY.isoformat())

        self.assertEqual(self.creatine_days(), [TODAY.isoformat()])
        self.assertEqual(repeated, STATUS_ALREADY_TAKEN)

    def test_the_creatine_streak_counts_consecutive_taken_days_and_a_missed_day_breaks_it(self):
        self.app.take_creatine(TWO_DAYS_AGO)
        self.app.take_creatine(TODAY.isoformat())

        self.assertEqual(self.fresh_app().creatine_streak(TODAY), ONE_DAY_STREAK)

        self.app.take_creatine(YESTERDAY)

        self.assertEqual(self.fresh_app().creatine_streak(TODAY), THREE_DAY_STREAK)

    def test_the_creatine_streak_holds_until_today_is_taken(self):
        self.app.take_creatine(YESTERDAY)

        self.assertEqual(self.fresh_app().creatine_streak(TODAY), ONE_DAY_STREAK)

    def test_a_future_or_unreadable_day_logs_nothing(self):
        for day_text in (TOMORROW, UNREADABLE_DAY):
            self.assertTrue(self.app.take_creatine(day_text).startswith("ignored"))

        self.assertEqual(self.creatine_days(), [])

    def test_stats_show_the_creatine_streak_unless_the_reminder_is_off(self):
        self.app.take_creatine(TODAY.isoformat())

        self.assertIn(ONE_DAY_STREAK_LINE, stats_text(self.app))
        self.assertIn(ONE_DAY_STREAK_LINE, phone_stats_text(self.app))

        self.app.config["nudges"][CREATINE] = REMINDER_OFF

        self.assertNotIn(ONE_DAY_STREAK_LINE, stats_text(self.app))


if __name__ == "__main__":
    unittest.main()
