import datetime

LYFTA_API_ROOT = "https://my.lyfta.app/api/v1/"
TEMPLATES_PATH = "templates"
TEMPLATE_PATH = "templates/{template_id}"
WORKOUTS_PATH = "workouts?from={start}&limit={limit}"
HISTORY_DAYS = 42
WORKOUTS_PER_REQUEST = 50
MAXIMUM_REQUEST_ROUNDS = 2
WEEKDAY_TAGS = ("(Mon)", "(Tue)", "(Wed)", "(Thu)", "(Fri)", "(Sat)", "(Sun)")
WARMUP_SET_TYPE = "1"
WEIGHT_STEP_KG = 2.5
STALL_SESSIONS = 3
DELOAD_SHARE = 0.9
DEFAULT_REP_RANGE = (6, 10)
BODYWEIGHT_TYPE = "full_bodyweight"
NO_WEIGHT = 0.0
NO_REPS = 0
MOVE_UP = "up"
MOVE_STALL = "stall"
MOVE_BEAT = "beat"
MOVE_NEW = "new"
MOVE_HARDER = "harder"
SET_SEPARATOR = ", "
LIFT_HEADER = "{title}\nTop of the range on every set = more weight next time.\n"
LIFT_LINES = {
    MOVE_UP: "↑ {name}: {sets}",
    MOVE_STALL: "⚠ {name}: stalled {sessions} sessions, back off: {sets}",
    MOVE_BEAT: "{name}: {sets} (last {last})",
    MOVE_NEW: "{name}: {sets}",
    MOVE_HARDER: "↑ {name}: top of the range, try a harder variation ({sets})",
}
WEIGHTED_SET = "{weight:g}×{reps}"
BODYWEIGHT_SET = "×{reps}"
NEW_SET_REPS = "{low}-{high}"
NO_DAY_TODAY = "No Lyfta day in {collection} today. /lift d3 picks one by name."
LYFTA_UNREACHABLE = "Lyfta didn't answer. Try /lift again in a minute."


def templates_url():
    return LYFTA_API_ROOT + TEMPLATES_PATH


def template_url(template_id):
    return LYFTA_API_ROOT + TEMPLATE_PATH.format(template_id=template_id)


def workouts_url(start_day):
    return LYFTA_API_ROOT + WORKOUTS_PATH.format(start=start_day, limit=WORKOUTS_PER_REQUEST)


def lift_call(collection, today, wanted, body_weight_kg):
    start_day = (today - datetime.timedelta(days=HISTORY_DAYS)).isoformat()

    return {"collection": collection, "weekday": today.weekday(), "wanted": wanted.strip().lower(),
            "start_day": start_day, "body_weight_kg": body_weight_kg}


def chosen_template(call, templates_answer):
    templates = [template for template in (templates_answer or {}).get("templates", [])
                 if template.get("collection_title") == call["collection"]]

    for template in templates:
        title = template["title"].lower()

        if call["wanted"] and title.startswith(call["wanted"]):
            return template

        if not call["wanted"] and WEEKDAY_TAGS[call["weekday"]].lower() in title:
            return template

    return None


def missing_urls(call, answers):
    first_round = [templates_url(), workouts_url(call["start_day"])]
    missing = [url for url in first_round if url not in answers]

    if missing:
        return missing

    template = chosen_template(call, answers[templates_url()])

    if template is None or template_url(template["id"]) in answers:
        return []

    return [template_url(template["id"])]


def number(text, default):
    try:
        return float(text)
    except (TypeError, ValueError):
        return default


def working_sets(sets):
    return [lifted for lifted in sets if str(lifted.get("set_type_id")) != WARMUP_SET_TYPE]


def rep_range(template_set):
    low, high = number(template_set.get("from_reps"), None), number(template_set.get("to_reps"), None)

    if low and high:
        return int(low), int(high)

    return DEFAULT_REP_RANGE


def performed(lifted):
    return number(lifted.get("weight"), NO_WEIGHT), int(number(lifted.get("reps"), NO_REPS))


def sessions_of(exercise_id, title, workouts):
    ordered = sorted((workout for workout in workouts if workout.get("title") == title),
                     key=lambda workout: workout.get("workout_perform_date", ""), reverse=True)
    sessions = []

    for workout in ordered:
        for exercise in workout.get("exercises", []):
            sets = working_sets(exercise.get("sets", []))

            if exercise.get("exercise_id") == exercise_id and sets:
                sessions.append([performed(lifted) for lifted in sets])

                break

    return sessions


def rounded_to_step(weight):
    return round(weight / WEIGHT_STEP_KG) * WEIGHT_STEP_KG


def stalled(sessions):
    if len(sessions) < STALL_SESSIONS:
        return False

    recent = sessions[:STALL_SESSIONS]
    top_weights = {max(weight for weight, reps in session) for session in recent}
    totals = [sum(reps for weight, reps in session) for session in recent]

    return len(top_weights) == 1 and totals[0] <= max(totals[1:])


def set_text(weight, reps):
    return WEIGHTED_SET.format(weight=weight, reps=reps) if weight else BODYWEIGHT_SET.format(reps=reps)


def bodyweight_only(exercise, last, body_weight_kg):
    heaviest = max(weight for weight, reps in last)

    return exercise.get("exercise_type") == BODYWEIGHT_TYPE and heaviest <= body_weight_kg + WEIGHT_STEP_KG / 2


def exercise_plan(exercise, sessions, body_weight_kg):
    ranges = [rep_range(planned) for planned in working_sets(exercise.get("sets", []))] or [DEFAULT_REP_RANGE]

    if not sessions:
        planned_weights = [performed(planned)[0] for planned in working_sets(exercise.get("sets", []))]
        sets = [set_text(weight, NEW_SET_REPS.format(low=low, high=high))
                for weight, (low, high) in zip(planned_weights or [NO_WEIGHT] * len(ranges), ranges)]

        return MOVE_NEW, sets

    last = sessions[0]
    paired = [(last[min(index, len(last) - 1)], ranges[min(index, len(ranges) - 1)])
              for index in range(max(len(ranges), len(last)))]

    at_top = all(reps >= high for (weight, reps), (low, high) in paired)

    if at_top and bodyweight_only(exercise, last, body_weight_kg):
        return MOVE_HARDER, [set_text(NO_WEIGHT, NEW_SET_REPS.format(low=low, high=high)) for lifted, (low, high) in paired]

    if at_top:
        return MOVE_UP, [set_text(weight + WEIGHT_STEP_KG if weight else weight,
                                  NEW_SET_REPS.format(low=low, high=high)) for (weight, reps), (low, high) in paired]

    if stalled(sessions):
        return MOVE_STALL, [set_text(rounded_to_step(weight * DELOAD_SHARE),
                                     NEW_SET_REPS.format(low=low, high=high)) for (weight, reps), (low, high) in paired]

    return MOVE_BEAT, [set_text(weight, min(reps + 1, high)) for (weight, reps), (low, high) in paired]


def exercise_line(exercise, sessions, body_weight_kg):
    move, sets = exercise_plan(exercise, sessions, body_weight_kg)
    last = SET_SEPARATOR.join(str(reps) for weight, reps in sessions[0]) if sessions else ""

    return LIFT_LINES[move].format(name=exercise.get("excercise_name", ""), sets=SET_SEPARATOR.join(sets),
                                   sessions=STALL_SESSIONS, last=last)


def lift_text(call, answers):
    templates_answer = answers.get(templates_url())
    workouts_answer = answers.get(workouts_url(call["start_day"]))

    if templates_answer is None or workouts_answer is None:
        return LYFTA_UNREACHABLE

    template = chosen_template(call, templates_answer)

    if template is None:
        return NO_DAY_TODAY.format(collection=call["collection"])

    detail = (answers.get(template_url(template["id"])) or {}).get("data")

    if not detail:
        return LYFTA_UNREACHABLE

    workouts = workouts_answer.get("workouts", [])
    lines = [exercise_line(exercise, sessions_of(exercise.get("exercise_id"), detail["title"], workouts),
                           call["body_weight_kg"])
             for exercise in detail.get("exercises", [])]

    return LIFT_HEADER.format(title=detail["title"]) + "\n".join(lines)
