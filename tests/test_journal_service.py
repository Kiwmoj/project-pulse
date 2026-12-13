"""The Fitness Journal: storage, tags, search and what editing keeps.

The journal holds prose rather than numbers, so most of these tests are
about not losing it: an edit keeps the date, a delete takes the tags with
it, and nothing in the module writes an entry nobody typed.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from pulse.data.context import DataContext
from pulse.data.models import MAX_TAGS, Activity, JournalEntry, clean_tag, clean_tags
from pulse.services.journal_service import JournalService, mood_word

TODAY = date(2026, 3, 11)


@pytest.fixture
def journal(context: DataContext) -> JournalService:
    return JournalService(context)


# ------------------------------------------------------------------- tags


def test_a_tag_is_tidied_before_it_is_stored() -> None:
    """"Hills", "hills " and "#Hills" have to become one tag, not three."""
    assert clean_tag("  #Hills ") == "hills"
    assert clean_tag("LONG RUN") == "long run"
    assert clean_tag("n!!o&&pe") == "nope"
    assert clean_tag("   ") == ""
    assert len(clean_tag("x" * 40)) == 24


def test_tags_are_de_duplicated_sorted_and_capped() -> None:
    tags = clean_tags(["hills", "Hills", "#hills ", "zebra", "apple"])

    assert tags == ("apple", "hills", "zebra")
    assert len(clean_tags(str(number) for number in range(20))) == MAX_TAGS


def test_tags_are_stored_in_their_own_table_and_counted(
    journal: JournalService, context: DataContext
) -> None:
    journal.create(body="Eight hill reps.", day=TODAY, tags=["hills", "hard"])
    journal.create(body="Easy jog.", day=TODAY, tags=["hills"])

    assert journal.tags() == (("hills", 2), ("hard", 1))
    assert context.db.query_all("SELECT tag FROM journal_tags") != []


def test_filtering_by_tag_matches_the_whole_tag_only(
    journal: JournalService,
) -> None:
    """A join, not a LIKE: "hill" must not pull back "hills"."""
    journal.create(body="Hill reps.", day=TODAY, tags=["hills"])
    journal.create(body="One hill.", day=TODAY, tags=["hill"])

    assert [card.entry.body for card in journal.entries(tag="hill", today=TODAY)] == [
        "One hill."
    ]


# ---------------------------------------------------------------- writing


def test_an_entry_keeps_exactly_what_was_written(journal: JournalService) -> None:
    entry = journal.create(
        body="  Legs heavy, head fine.  ",
        day=TODAY,
        title="  Tuesday  ",
        mood=4,
        tags=["easy"],
    )

    assert entry.body == "Legs heavy, head fine."
    assert entry.title == "Tuesday"
    assert entry.mood == 4
    assert entry.tags == ("easy",)
    assert entry.entry_date == TODAY


def test_an_entry_with_no_text_is_refused(journal: JournalService) -> None:
    with pytest.raises(ValueError):
        journal.create(body="   ", day=TODAY)


def test_the_heading_falls_back_to_the_first_line() -> None:
    entry = JournalEntry(entry_date=TODAY, body="Short easy jog.\nThen stretching.")

    assert entry.heading == "Short easy jog."

    long_line = JournalEntry(entry_date=TODAY, body="word " * 30)
    assert len(long_line.heading) <= 60
    assert long_line.heading.endswith("...")


def test_editing_keeps_the_date_and_says_it_was_edited(
    journal: JournalService,
) -> None:
    entry = journal.create(body="First thoughts.", day=TODAY, tags=["run"])

    edited = journal.update(
        entry.model_copy(update={"body": "Second thoughts.", "tags": ("run", "pb")})
    )

    assert edited.id == entry.id
    assert edited.entry_date == TODAY
    assert edited.body == "Second thoughts."
    assert edited.tags == ("pb", "run")
    assert edited.was_edited


def test_editing_replaces_the_tags_rather_than_adding_to_them(
    journal: JournalService, context: DataContext
) -> None:
    entry = journal.create(body="Reps.", day=TODAY, tags=["hills", "hard"])

    journal.update(entry.model_copy(update={"tags": ("easy",)}))

    stored = journal.get(entry.id or 0)
    assert stored is not None and stored.tags == ("easy",)
    assert len(context.db.query_all("SELECT tag FROM journal_tags")) == 1


def test_deleting_an_entry_takes_its_tags_with_it(
    journal: JournalService, context: DataContext
) -> None:
    """A tag left behind would still be offered as a filter that finds nothing."""
    entry = journal.create(body="Reps.", day=TODAY, tags=["hills", "hard"])
    kept = journal.create(body="Jog.", day=TODAY, tags=["easy"])

    assert journal.remove(entry.id or 0) is True

    rows = context.db.query_all("SELECT entry_id FROM journal_tags")
    assert {int(row["entry_id"]) for row in rows} == {kept.id}
    assert journal.tags() == (("easy", 1),)


def test_removing_something_that_is_not_there_says_so(
    journal: JournalService,
) -> None:
    assert journal.remove(999) is False


# ------------------------------------------------------------- milestones


def test_a_milestone_is_an_entry_somebody_wrote_something_about(
    journal: JournalService,
) -> None:
    entry = journal.create(body="First 10k without stopping.", day=TODAY)

    journal.mark_milestone(entry.id or 0)

    marked = journal.get(entry.id or 0)
    assert marked is not None and marked.is_milestone
    assert [card.heading for card in journal.milestones()] == [
        "First 10k without stopping."
    ]

    journal.mark_milestone(entry.id or 0, False)
    assert journal.milestones() == ()


# -------------------------------------------------------- finding it again


def test_search_covers_the_title_the_body_and_the_tags(
    journal: JournalService,
) -> None:
    journal.create(body="Nothing special.", day=TODAY, title="Hill repeats")
    journal.create(body="Up the hill twice.", day=TODAY)
    journal.create(body="Swimming.", day=TODAY, tags=["hills"])
    journal.create(body="Rest day.", day=TODAY)

    found = journal.entries(search="hill", today=TODAY)

    assert len(found) == 3
    assert "Rest day." not in [card.entry.body for card in found]


def test_search_ignores_case_and_surrounding_space(journal: JournalService) -> None:
    journal.create(body="Parkrun PB.", day=TODAY)

    assert len(journal.entries(search="  pb ", today=TODAY)) == 1


def test_the_period_filter_counts_back_from_today(journal: JournalService) -> None:
    journal.create(body="Today.", day=TODAY)
    journal.create(body="Three weeks ago.", day=TODAY - timedelta(days=21))
    journal.create(body="Last year.", day=date(TODAY.year - 1, 12, 20))

    assert len(journal.entries(period="30", today=TODAY)) == 2
    # 90 days back from March reaches into last December, and "this year"
    # does not: the two filters are different questions.
    assert len(journal.entries(period="90", today=TODAY)) == 3
    assert len(journal.entries(period="year", today=TODAY)) == 2
    assert len(journal.entries(period="all", today=TODAY)) == 3


def test_entries_come_back_newest_first(journal: JournalService) -> None:
    for offset in (5, 0, 2):
        journal.create(body=f"Entry {offset}", day=TODAY - timedelta(days=offset))

    days = [card.entry.entry_date for card in journal.entries(today=TODAY)]

    assert days == sorted(days, reverse=True)


def test_the_overview_knows_when_the_filters_hid_everything(
    journal: JournalService,
) -> None:
    journal.create(body="Something.", day=TODAY)

    overview = journal.overview(search="nothing like this", today=TODAY)

    assert overview.filtered_out
    assert not overview.is_empty
    assert overview.total_entries == 1


def test_an_empty_journal_says_so(journal: JournalService) -> None:
    overview = journal.overview(today=TODAY)

    assert overview.is_empty
    assert not overview.filtered_out
    assert overview.summary == "Nothing written yet"


def test_the_summary_counts_entries_days_and_milestones(
    journal: JournalService,
) -> None:
    journal.create(body="One.", day=TODAY)
    journal.create(body="Two.", day=TODAY)
    journal.create(body="Three.", day=TODAY - timedelta(days=1), is_milestone=True)

    assert (
        journal.overview(today=TODAY).summary
        == "3 entries across 2 days, one marked as a milestone"
    )


# --------------------------------------------------- reflecting on a session


def test_an_entry_can_point_at_something_that_was_recorded(
    journal: JournalService, context: DataContext
) -> None:
    activity = context.activities.add(
        Activity(
            title="Hill repeats",
            activity_type="run",
            occurred_on=TODAY,
            duration_minutes=42,
        )
    )

    entry = journal.create(body="Eight reps.", day=TODAY, activity_id=activity.id)
    card = journal.entries(today=TODAY)[0]

    assert entry.activity_id == activity.id
    assert card.activity_label == "after a run"
    assert "after a run" in card.meta


def test_deleting_the_activity_keeps_the_writing(
    journal: JournalService, context: DataContext
) -> None:
    """The reflection was the point; it does not go with the row it mentions."""
    activity = context.activities.add(
        Activity(
            title="Hill repeats",
            activity_type="run",
            occurred_on=TODAY,
            duration_minutes=42,
        )
    )
    entry = journal.create(body="Eight reps.", day=TODAY, activity_id=activity.id)

    context.activities.delete(activity.id or 0)

    kept = journal.get(entry.id or 0)
    assert kept is not None
    assert kept.body == "Eight reps."
    assert kept.activity_id is None


def test_the_form_is_offered_the_days_own_activities(
    journal: JournalService, context: DataContext
) -> None:
    context.activities.add(
        Activity(
            title="Hill repeats",
            activity_type="run",
            occurred_on=TODAY,
            duration_minutes=42,
        )
    )
    context.activities.add(
        Activity(
            title="Yesterday's walk",
            activity_type="walk",
            occurred_on=TODAY - timedelta(days=1),
            duration_minutes=20,
        )
    )

    offered = journal.day_activities(TODAY)

    assert [label for _id, label in offered] == ["Hill repeats (42 min)"]


def test_moods_are_words_rather_than_a_number_on_its_own() -> None:
    assert mood_word(None) == "Not said"
    assert mood_word(1) == "Rough"
    assert mood_word(5) == "Brilliant"
