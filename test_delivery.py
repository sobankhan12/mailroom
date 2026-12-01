import asyncio
import json

import httpx
import pytest

from mailroom.delivery import (
    AsyncSender,
    read_at_once,
    read_latency,
    send_at_once,
    send_one_by_one,
)
from mailroom.errors import DataFileError
from mailroom.issue import read_issue
from mailroom.mail import MailServer, Sender
from mailroom.plan import Plan, PlanEntry, make_plan
from mailroom.subscribers import read_subscribers

# Fake senders stand in for the server, so these tests need no server.
LOCAL = MailServer("http://localhost:4000", "re_practice")
SUBSCRIBERS = read_subscribers("data/subscribers.csv", "2026-12-07").subscribers
PLAN = make_plan(read_issue("issues/issue-01.md"), SUBSCRIBERS, "2026-12-07")


def answer(request: httpx.Request) -> httpx.Response:
    # The id is the recipient, so a test can see which email an answer belongs to.
    to = json.loads(request.content)["to"]
    if to == "bad@example.com":
        return httpx.Response(422, json={"message": "no good"})
    return httpx.Response(200, json={"id": "id of " + to})


class FakeSender(Sender):
    def __init__(self) -> None:
        self.count = 0

    def send(self, request: httpx.Request) -> httpx.Response:
        self.count += 1
        return answer(request)


class FakeAsyncSender(AsyncSender):
    def __init__(self) -> None:
        self.count = 0
        self.running = 0
        self.most_running = 0
        self.finished: list[str] = []

    async def send(self, request: httpx.Request) -> httpx.Response:
        self.count += 1
        self.running += 1
        if self.running > self.most_running:
            self.most_running = self.running
        # The earlier it starts, the longer it takes, so they finish in another order.
        await asyncio.sleep(0.05 / self.count)
        self.running -= 1
        self.finished.append(json.loads(request.content)["to"])
        return answer(request)

    async def close(self) -> None:
        pass


def plan_order() -> list[str]:
    order: list[str] = []
    for entry in PLAN.entries:
        order.append(entry.to)
    return order


def test_one_by_one_keeps_the_plans_order() -> None:
    results = send_one_by_one(FakeSender(), LOCAL, PLAN, 0)
    assert len(results) == 24
    for i in range(24):
        assert results[i].to == plan_order()[i]
        assert results[i].id == "id of " + plan_order()[i]


def test_at_once_keeps_the_plans_order() -> None:
    sender = FakeAsyncSender()
    results = asyncio.run(send_at_once(sender, LOCAL, PLAN, 0, 5))
    assert sender.finished != plan_order()  # they really finished in another order
    assert len(results) == 24
    for i in range(24):
        assert results[i].to == plan_order()[i]
        assert results[i].id == "id of " + plan_order()[i]


def test_never_more_than_5_run_at_once() -> None:
    sender = FakeAsyncSender()
    asyncio.run(send_at_once(sender, LOCAL, PLAN, 0, 5))
    assert sender.most_running == 5  # 5 really do overlap, and never 6


def test_each_email_is_sent_once() -> None:
    sender = FakeAsyncSender()
    asyncio.run(send_at_once(sender, LOCAL, PLAN, 0, 5))
    assert sender.count == 24


def bad_second() -> Plan:
    entries: list[PlanEntry] = []
    for to in ["a@example.com", "bad@example.com", "c@example.com"]:
        entries.append(PlanEntry(to=to, subject="Hi", text="Hi", key="issue-01/" + to))
    return Plan(run_date="2026-12-07", entries=entries)


def test_one_by_one_reports_a_refused_email_and_sends_the_rest() -> None:
    results = send_one_by_one(FakeSender(), LOCAL, bad_second(), 0)
    assert results[0].problem is None
    assert results[1].problem is not None
    assert results[2].problem is None


def test_at_once_reports_a_refused_email_and_sends_the_rest() -> None:
    results = asyncio.run(send_at_once(FakeAsyncSender(), LOCAL, bad_second(), 0, 5))
    assert results[0].problem is None
    assert results[1].problem is not None
    assert results[2].problem is None


def test_a_recipient_the_guard_refuses_stops_the_plan_before_any_email() -> None:
    plan = bad_second()
    plan.entries[2].to = "a@example.org"
    sender = FakeSender()
    with pytest.raises(DataFileError):
        send_one_by_one(sender, LOCAL, plan, 0)
    assert sender.count == 0


def test_latency_must_be_a_number_from_0_to_60() -> None:
    for text in ["abc", "-1", "nan", "inf", "61"]:
        with pytest.raises(DataFileError):
            read_latency(text)
    assert read_latency("0.3") == 0.3


def test_at_once_must_be_a_whole_number_from_1_to_100() -> None:
    for text in ["abc", "0", "-5", "2.5", "101"]:
        with pytest.raises(DataFileError):
            read_at_once(text)
    assert read_at_once("5") == 5
