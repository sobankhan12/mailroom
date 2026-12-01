from pathlib import Path

import httpx
import pytest

from mailroom.delivery import SendResult, send_one_by_one
from mailroom.errors import DataFileError
from mailroom.issue import read_issue
from mailroom.mail import MailServer, Sender
from mailroom.plan import make_plan
from mailroom.sent import Report, make_report, read_sent, write_sent
from mailroom.subscribers import read_subscribers

# A fake sender stands in for the server, so these tests need no server.
SUBSCRIBERS = read_subscribers("data/subscribers.csv", "2026-12-07").subscribers
PLAN = make_plan(read_issue("issues/issue-01.md"), SUBSCRIBERS, "2026-12-07")
PATH = "outbox/test-sent.json"


class FakeSender(Sender):
    def __init__(self) -> None:
        self.count = 0

    def send(self, request: httpx.Request) -> httpx.Response:
        self.count += 1
        return httpx.Response(200, json={"id": "id-" + str(self.count)})


def report_after(results: list[SendResult]) -> Report:
    write_sent(results, "issue-01", "2026-12-07", PATH)
    return make_report(read_sent(PATH), SUBSCRIBERS)


def send_to_all() -> list[SendResult]:
    server = MailServer("http://localhost:4000", "re_practice")
    return send_one_by_one(FakeSender(), server, PLAN, 0)


def test_after_a_send_to_all_24_each_group_got_8() -> None:
    groups = report_after(send_to_all()).groups
    assert groups == {"shawl-lovers": 8, "gift-buyers": 8, "loyal-shoppers": 8}


def test_after_a_send_to_all_24_there_are_no_failures() -> None:
    assert report_after(send_to_all()).failures == []


def test_sent_file_has_each_id_recipient_and_status() -> None:
    write_sent(send_to_all(), "issue-01", "2026-12-07", PATH)
    emails = read_sent(PATH).emails
    assert len(emails) == 24
    assert emails[0].to == "ayesha.khan@example.com"
    assert emails[0].id == "id-1"
    assert emails[0].status == "sent"


def test_a_failed_email_is_a_failure_and_not_counted() -> None:
    results = send_to_all()
    results[0] = SendResult("ayesha.khan@example.com", None, "server says no")
    report = report_after(results)
    assert report.groups == {"shawl-lovers": 7, "gift-buyers": 8, "loyal-shoppers": 8}
    assert len(report.failures) == 1
    assert report.failures[0].to == "ayesha.khan@example.com"
    assert report.failures[0].problem == "server says no"


def test_a_group_that_got_nothing_shows_0() -> None:
    assert report_after([]).groups == {"shawl-lovers": 0, "gift-buyers": 0, "loyal-shoppers": 0}


def test_a_recipient_who_is_not_a_subscriber_is_counted_apart() -> None:
    results = [SendResult("delivered@resend.dev", "id-1", None)]
    assert report_after(results).groups["not a subscriber"] == 1


def test_no_sent_file_is_one_plain_sentence() -> None:
    with pytest.raises(DataFileError, match="mailroom send"):
        read_sent("outbox/no-such-file.json")


def test_a_damaged_sent_file_is_one_plain_sentence() -> None:
    Path("outbox").mkdir(exist_ok=True)
    Path("outbox/test-damaged.json").write_text("{", encoding="utf-8")
    with pytest.raises(DataFileError, match="damaged"):
        read_sent("outbox/test-damaged.json")
