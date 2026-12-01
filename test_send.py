from pathlib import Path

from mailroom.checks import count_text
from mailroom.issue import Issue, read_issue
from mailroom.plan import make_plan, write_plan
from mailroom.subscribers import read_subscribers

SUBSCRIBERS = read_subscribers("data/subscribers.csv", "2026-12-07").subscribers


PLAN = make_plan(read_issue("issues/issue-01.md"), SUBSCRIBERS, "2026-12-07")


def test_plan_has_24_entries() -> None:
    assert len(PLAN.entries) == 24


def test_first_plan_entry_is_to_ayesha_and_says_hi_ayesha() -> None:
    assert PLAN.entries[0].to == "ayesha.khan@example.com"
    assert count_text(PLAN.entries[0].text, "Hi Ayesha") == 1


def test_issue_that_fails_the_check_writes_no_plan() -> None:
    bad_issue = Issue("Subject: \n\nHi there,")
    problems = write_plan(bad_issue, SUBSCRIBERS, "2026-12-07", "outbox/test-bad-issue.json")
    assert len(problems) > 0
    assert not Path("outbox/test-bad-issue.json").is_file()
