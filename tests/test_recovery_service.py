"""The Recovery Center: what is stored, and what is deliberately not.

Several of these tests exist to hold a line rather than to check a feature:
no diagnosis, no combined score, no instruction to push through anything.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from pulse.data.context import DataContext
from pulse.data.models import CheckIn
from pulse.services.recovery_service import (
    HISTORY_DAYS,
    NOT_MEDICAL,
    SCALES,
    RecoveryService,
    scale_for,
)

TODAY = date(2026, 3, 11)


@pytest.fixture
def recovery(context: DataContext) -> RecoveryService:
    return RecoveryService(context)


def _save(recovery: RecoveryService, *, day: date = TODAY, **fields) -> CheckIn:
    return recovery.save(CheckIn(entry_date=day, **fields))


# ------------------------------------------------------------------ storing


def test_a_check_in_is_kept_as_it_was_given(recovery: RecoveryService) -> None:
    saved = _save(recovery, energy=2, sleep_quality=3, readiness=2, soreness=4,
                  notes="Legs heavy")

    stored = recovery.for_day(TODAY)

    assert stored.exists
    assert stored.entry is not None
    assert stored.entry.energy == 2
    assert stored.entry.soreness == 4
    assert stored.entry.notes == "Legs heavy"
    assert saved.id == stored.entry.id


def test_a_day_has_one_check_in_and_the_second_edit_wins(
    recovery: RecoveryService, context: DataContext
) -> None:
    _save(recovery, energy=2, notes="Rough start")
    _save(recovery, energy=4, notes="Better by the afternoon")

    assert context.checkins.count() == 1
    entry = recovery.for_day(TODAY).entry
    assert entry is not None
    assert entry.energy == 4
    assert entry.notes == "Better by the afternoon"
    assert entry.updated_at is not None


def test_a_check_in_with_one_answer_is_still_a_check_in(
    recovery: RecoveryService,
) -> None:
    _save(recovery, soreness=3)

    day = recovery.for_day(TODAY)

    assert day.exists
    assert day.summary == "soreness noticeable"
    assert [answer.display for answer in day.answers].count("Not said") == 3


def test_nothing_said_is_not_a_check_in(recovery: RecoveryService) -> None:
    assert CheckIn(entry_date=TODAY).is_empty
    assert not recovery.for_day(TODAY).exists
    assert recovery.for_day(TODAY).summary == "Nothing said about this day"


def test_a_rating_outside_the_scale_is_refused(recovery: RecoveryService) -> None:
    with pytest.raises(ValueError):
        CheckIn(entry_date=TODAY, energy=7)


def test_a_check_in_can_be_taken_back(
    recovery: RecoveryService, context: DataContext
) -> None:
    _save(recovery, energy=3)

    assert recovery.delete_for(TODAY) is True
    assert context.checkins.count() == 0
    assert recovery.delete_for(TODAY) is False


# ------------------------------------------------------------- reading back


def test_the_history_holds_only_the_days_that_were_answered(
    recovery: RecoveryService,
) -> None:
    _save(recovery, day=TODAY, energy=3)
    _save(recovery, day=TODAY - timedelta(days=3), energy=5)

    history = recovery.history(today=TODAY)

    assert [day.day for day in history] == [TODAY, TODAY - timedelta(days=3)]
    assert all(day.exists for day in history)


def test_a_day_that_was_never_answered_is_blank_rather_than_zero(
    recovery: RecoveryService,
) -> None:
    """A missing day is missing. Pulse does not fill it in as "nothing"."""
    _save(recovery, day=TODAY, energy=4)

    trend = recovery.trend(today=TODAY)

    assert len(trend) == HISTORY_DAYS
    assert trend[-1] == (TODAY, 4)
    assert all(value == 0 for _, value in trend[:-1])
    assert recovery.overview(today=TODAY).days_recorded == 1


def test_the_summary_says_the_words_and_adds_nothing_up(
    recovery: RecoveryService,
) -> None:
    _save(recovery, energy=2, sleep_quality=1, readiness=2, soreness=5)

    summary = recovery.for_day(TODAY).summary

    assert summary == "energy low, sleep badly, ready to move not really, soreness very sore"
    assert "%" not in summary
    assert not any(character.isdigit() for character in summary)


def test_there_is_no_combined_score_anywhere_in_the_overview(
    recovery: RecoveryService,
) -> None:
    """Four self-reports averaged into one number would look medical."""
    _save(recovery, energy=2, sleep_quality=2, readiness=2, soreness=4)

    overview = recovery.overview(today=TODAY)

    for forbidden in ("score", "index", "readiness_score", "total", "average"):
        assert not hasattr(overview, forbidden)
        assert not hasattr(overview.today, forbidden)


# ------------------------------------------------------------- the wording


def test_every_scale_has_a_word_for_each_step() -> None:
    for scale in SCALES:
        assert len(scale.words) == 5
        assert scale.word_for(None) == "Not said"
        assert scale.word_for(1) == scale.words[0]
        assert scale.word_for(5) == scale.words[4]
    assert scale_for("energy") is not None
    assert scale_for("mood") is None


def test_high_soreness_points_at_a_person_not_a_diagnosis(
    recovery: RecoveryService,
) -> None:
    _save(recovery, soreness=5)

    suggestions = recovery.suggestions(day=TODAY)

    assert len(suggestions) == 1
    text = suggestions[0].text
    assert "rest day" in text
    assert "talk to someone who can look at it" in text
    assert suggestions[0].because == "you rated soreness 5 of 5"


def test_low_energy_is_answered_with_less_and_never_with_more(
    recovery: RecoveryService,
) -> None:
    _save(recovery, energy=1)

    suggestion = recovery.suggestions(day=TODAY)[0]

    assert "shorter session" in suggestion.text
    assert "no streak, no points lost" in suggestion.text


def test_poor_sleep_is_never_answered_with_training_through_it(
    recovery: RecoveryService,
) -> None:
    _save(recovery, sleep_quality=1)

    suggestion = recovery.suggestions(day=TODAY)[0]

    assert "go to bed early" in suggestion.text
    assert "never suggest trading sleep for training" in suggestion.text


def test_feeling_ready_is_not_turned_into_a_reason_to_do_more(
    recovery: RecoveryService,
) -> None:
    _save(recovery, readiness=5, soreness=1)

    suggestion = recovery.suggestions(day=TODAY)[0]

    assert "not a reason to do more than you planned" in suggestion.text


def test_no_suggestion_tells_anyone_to_push_through(recovery: RecoveryService) -> None:
    banned = ("push through", "no excuses", "toughen", "earn it", "pain is")
    for values in (
        {"energy": 1},
        {"sleep_quality": 1},
        {"soreness": 5},
        {"readiness": 5},
        {"energy": 1, "sleep_quality": 1, "soreness": 5, "readiness": 5},
    ):
        recovery.delete_for(TODAY)
        _save(recovery, **values)
        for suggestion in recovery.suggestions(day=TODAY):
            lowered = suggestion.text.lower()
            assert not any(phrase in lowered for phrase in banned)


def test_every_suggestion_names_the_answer_it_came_from(
    recovery: RecoveryService,
) -> None:
    _save(recovery, energy=2, sleep_quality=2, soreness=4)

    suggestions = recovery.suggestions(day=TODAY)

    assert len(suggestions) == 3
    assert all(suggestion.because.startswith("you rated") for suggestion in suggestions)


def test_nothing_is_suggested_when_nothing_was_said(recovery: RecoveryService) -> None:
    assert recovery.suggestions(day=TODAY) == ()
    _save(recovery, notes="Busy day, no ratings")
    assert recovery.suggestions(day=TODAY) == ()


def test_the_page_says_in_writing_that_this_is_not_medical() -> None:
    assert "not a medical assessment" in NOT_MEDICAL
    assert "cannot tell you what is wrong" in NOT_MEDICAL


def test_a_lighter_day_is_wanted_only_when_the_student_said_so(
    recovery: RecoveryService,
) -> None:
    assert recovery.lighter_day_wanted(day=TODAY) is False

    _save(recovery, energy=4, sleep_quality=4, soreness=2)
    assert recovery.lighter_day_wanted(day=TODAY) is False

    recovery.delete_for(TODAY)
    _save(recovery, energy=1)
    assert recovery.lighter_day_wanted(day=TODAY) is True
