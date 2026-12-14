import datetime
import unittest

from rep.lyfta import (LYFTA_UNREACHABLE, MAXIMUM_REQUEST_ROUNDS, NO_DAY_TODAY, lift_call, lift_text, missing_urls,
                       template_url, templates_url, workouts_url)

COLLECTION = "Upper Priority v2"
OTHER_COLLECTION = "Old Split"
MONDAY = datetime.date(2026, 12, 14)
WEDNESDAY = datetime.date(2026, 12, 16)
BODY_WEIGHT_KG = 90
MONDAY_TEMPLATE_ID = 11
THURSDAY_TEMPLATE_ID = 12
MONDAY_TITLE = "D1 Upper Strength (Mon)"
THURSDAY_TITLE = "D3 Upper Hypertrophy (Thu)"
BENCH_ID = 117
ARCHER_ID = 300
CRUNCH_ID = 400
NORMAL_SET = "0"
WARMUP_SET = "1"
BODYWEIGHT_TYPE = "full_bodyweight"
WEIGHTED_TYPE = "weight_reps"


def planned_set(weight, low, high, set_type=NORMAL_SET):
    return {"weight": str(weight), "reps": "", "from_reps": str(low), "to_reps": str(high), "set_type_id": set_type}


def logged_set(weight, reps, set_type=NORMAL_SET):
    return {"weight": str(weight), "reps": str(reps), "set_type_id": set_type}


def exercise(exercise_id, name, sets, exercise_type=WEIGHTED_TYPE):
    return {"exercise_id": exercise_id, "excercise_name": name, "exercise_type": exercise_type, "sets": sets}


def workout(day, exercises, title=MONDAY_TITLE):
    return {"title": title, "workout_perform_date": f"{day} 17:00:00", "exercises": exercises}


def templates_answer():
    return {"templates": [
        {"id": MONDAY_TEMPLATE_ID, "title": MONDAY_TITLE, "collection_title": COLLECTION},
        {"id": THURSDAY_TEMPLATE_ID, "title": THURSDAY_TITLE, "collection_title": COLLECTION},
        {"id": 99, "title": "Push (Mon)", "collection_title": OTHER_COLLECTION},
    ]}


def monday_template(*exercises):
    return {"data": {"title": MONDAY_TITLE, "exercises": list(exercises)}}


def bench_template():
    return exercise(BENCH_ID, "Dumbbell Bench Press", [planned_set(20, 1, 1, WARMUP_SET), planned_set(45, 6, 8),
                                                       planned_set(45, 6, 8)])


def answers_for(call, workouts, template):
    return {templates_url(): templates_answer(), workouts_url(call["start_day"]): {"workouts": workouts},
            template_url(MONDAY_TEMPLATE_ID): template}


def monday_call(wanted=""):
    return lift_call(COLLECTION, MONDAY, wanted, BODY_WEIGHT_KG)


def text_after(workouts, *exercises):
    call = monday_call()

    return lift_text(call, answers_for(call, workouts, monday_template(*exercises)))


class LyftaTests(unittest.TestCase):
    def test_the_first_round_asks_for_the_templates_and_the_recent_workouts(self):
        call = monday_call()

        self.assertEqual(missing_urls(call, {}), [templates_url(), workouts_url("2026-11-02")])

    def test_the_second_round_asks_only_for_the_template_of_the_day_in_the_collection(self):
        call = monday_call()
        answers = {templates_url(): templates_answer(), workouts_url(call["start_day"]): {"workouts": []}}

        self.assertEqual(missing_urls(call, answers), [template_url(MONDAY_TEMPLATE_ID)])

    def test_every_answer_asked_for_ends_the_requests_within_the_round_limit(self):
        call = monday_call()
        answers = {}

        for request_round in range(MAXIMUM_REQUEST_ROUNDS):
            for url in missing_urls(call, answers):
                answers[url] = None if url == templates_url() else {"workouts": []}

        self.assertEqual(missing_urls(call, answers), [])

    def test_a_day_named_in_the_command_beats_the_weekday(self):
        call = monday_call("d3")
        answers = {templates_url(): templates_answer(), workouts_url(call["start_day"]): {"workouts": []}}

        self.assertEqual(missing_urls(call, answers), [template_url(THURSDAY_TEMPLATE_ID)])

    def test_a_weekday_without_a_template_says_so(self):
        call = lift_call(COLLECTION, WEDNESDAY, "", BODY_WEIGHT_KG)
        answers = {templates_url(): templates_answer(), workouts_url(call["start_day"]): {"workouts": []}}

        self.assertEqual(lift_text(call, answers), NO_DAY_TODAY.format(collection=COLLECTION))

    def test_a_missing_answer_from_lyfta_says_to_try_again(self):
        self.assertEqual(lift_text(monday_call(), {}), LYFTA_UNREACHABLE)

    def test_every_set_at_the_top_of_its_range_adds_weight_next_time(self):
        workouts = [workout("2026-12-07", [exercise(BENCH_ID, "Dumbbell Bench Press",
                                                    [logged_set(20, 10, WARMUP_SET), logged_set(45, 8),
                                                     logged_set(45, 8)])])]

        self.assertIn("↑ Dumbbell Bench Press: 47.5×6-8, 47.5×6-8", text_after(workouts, bench_template()))

    def test_a_set_short_of_the_top_asks_for_one_more_rep_at_the_same_weight(self):
        workouts = [workout("2026-12-07", [exercise(BENCH_ID, "Dumbbell Bench Press",
                                                    [logged_set(45, 8), logged_set(45, 7)])])]

        self.assertIn("Dumbbell Bench Press: 45×8, 45×8 (last 8, 7)", text_after(workouts, bench_template()))

    def test_three_sessions_without_more_reps_at_the_same_weight_back_off_ten_percent(self):
        flat = [exercise(CRUNCH_ID, "Cable Crunch", [logged_set(45, 8), logged_set(45, 7)])]
        workouts = [workout(day, flat) for day in ("2026-11-23", "2026-11-30", "2026-12-07")]
        crunch = exercise(CRUNCH_ID, "Cable Crunch", [planned_set(45, 8, 10), planned_set(45, 8, 10)])

        self.assertIn("⚠ Cable Crunch: stalled 3 sessions, back off: 40×8-10, 40×8-10", text_after(workouts, crunch))

    def test_more_reps_in_the_last_session_is_not_a_stall(self):
        older = [exercise(CRUNCH_ID, "Cable Crunch", [logged_set(45, 8), logged_set(45, 7)])]
        newest = [exercise(CRUNCH_ID, "Cable Crunch", [logged_set(45, 9), logged_set(45, 7)])]
        workouts = [workout("2026-11-23", older), workout("2026-11-30", older), workout("2026-12-07", newest)]
        crunch = exercise(CRUNCH_ID, "Cable Crunch", [planned_set(45, 8, 10), planned_set(45, 8, 10)])

        self.assertIn("Cable Crunch: 45×10, 45×8 (last 9, 7)", text_after(workouts, crunch))

    def test_a_bodyweight_exercise_at_the_top_asks_for_a_harder_variation_not_more_weight(self):
        archer = exercise(ARCHER_ID, "Archer Pull up", [planned_set(BODY_WEIGHT_KG, 3, 5)], BODYWEIGHT_TYPE)
        workouts = [workout("2026-12-07", [exercise(ARCHER_ID, "Archer Pull up", [logged_set(BODY_WEIGHT_KG, 5)],
                                                    BODYWEIGHT_TYPE)])]

        self.assertIn("↑ Archer Pull up: top of the range, try a harder variation (×3-5)", text_after(workouts, archer))

    def test_an_exercise_never_logged_shows_the_template_weight_and_range(self):
        self.assertIn("Dumbbell Bench Press: 45×6-8, 45×6-8", text_after([], bench_template()))

    def test_only_workouts_of_the_same_day_count_as_history(self):
        other_day = [workout("2026-12-10", [exercise(BENCH_ID, "Dumbbell Bench Press",
                                                     [logged_set(45, 8), logged_set(45, 8)])], THURSDAY_TITLE)]

        self.assertNotIn("↑", text_after(other_day, bench_template()))
