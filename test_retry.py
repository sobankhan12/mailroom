import asyncio

import httpx
import pytest

from mailroom.delivery import AsyncSender, send_at_once
from mailroom.errors import DataFileError
from mailroom.issue import read_issue
from mailroom.mail import MailServer, Sender, ask, make_post_request, read_id
from mailroom.mail_resend import send_with_resend
from mailroom.plan import Plan, PlanEntry, make_entry, make_key

# The fake senders stand in for the server and do not really wait.
LOCAL = MailServer("http://localhost:4000", "re_practice")
EMAIL = PlanEntry(to="a@example.com", subject="Hi", text="Hi", key="issue-01/a@example.com")
REQUEST = make_post_request(LOCAL, EMAIL)
GOOD = httpx.Response(200, json={"id": "abc"})


def reply(code: int) -> httpx.Response:
    return httpx.Response(code, json={"name": "x", "message": "server says no"})


class FakeSender(Sender):
    # Gives its answers in order, and the last one from then on.
    def __init__(self, answers: list[httpx.Response | httpx.RequestError]) -> None:
        self.answers = answers
        self.waits: list[float] = []
        self.keys: list[str] = []

    def next_answer(self, request: httpx.Request) -> httpx.Response:
        answer = self.answers[min(len(self.keys), len(self.answers) - 1)]
        self.keys.append(request.headers["Idempotency-Key"])
        if isinstance(answer, httpx.RequestError):
            raise answer
        return answer

    def send(self, request: httpx.Request) -> httpx.Response:
        return self.next_answer(request)

    def wait(self, seconds: float) -> None:
        self.waits.append(seconds)


class FakeAsyncSender(AsyncSender):
    def __init__(self, code: int) -> None:
        self.code = code
        self.count = 0
        self.waits: list[float] = []
        self.running = 0
        self.most_running = 0

    async def send(self, request: httpx.Request) -> httpx.Response:
        self.count += 1
        self.running += 1
        self.most_running = max(self.most_running, self.running)
        await asyncio.sleep(0.001)
        self.running -= 1
        return reply(self.code)

    async def wait(self, seconds: float) -> None:
        self.waits.append(seconds)
        await asyncio.sleep(0)

    async def close(self) -> None:
        pass


def tries_for_code(code: int) -> int:
    sender = FakeSender([reply(code)])
    ask(sender, REQUEST)
    return len(sender.keys)


def tries_for_error(error: httpx.RequestError) -> int:
    sender = FakeSender([error])
    with pytest.raises(DataFileError):
        ask(sender, REQUEST)
    return len(sender.keys)


def test_no_connection_is_tried_3_times() -> None:
    assert tries_for_error(httpx.ConnectError("refused")) == 3


def test_a_timeout_is_tried_3_times() -> None:
    assert tries_for_error(httpx.ReadTimeout("slow")) == 3
    assert tries_for_error(httpx.ConnectTimeout("slow")) == 3


def test_any_other_connection_trouble_is_not_retried() -> None:
    assert tries_for_error(httpx.ReadError("broken")) == 1


def test_429_is_tried_3_times() -> None:
    assert tries_for_code(429) == 3


def test_5xx_is_tried_3_times() -> None:
    for code in [500, 502, 503, 599]:
        assert tries_for_code(code) == 3


def test_any_other_4xx_is_never_retried() -> None:
    for code in [400, 401, 403, 404, 409, 422]:
        assert tries_for_code(code) == 1


def test_a_success_is_not_sent_again() -> None:
    assert tries_for_code(200) == 1


def test_the_waits_grow() -> None:
    sender = FakeSender([reply(503)])
    ask(sender, REQUEST)
    assert len(sender.waits) == 2  # between 3 tries
    assert sender.waits[0] > 0
    assert sender.waits[1] > sender.waits[0]


def test_a_second_try_can_succeed() -> None:
    sender = FakeSender([reply(503), GOOD])
    assert read_id(ask(sender, REQUEST)) == "abc"
    assert len(sender.keys) == 2


def test_every_try_has_the_same_key() -> None:
    sender = FakeSender([httpx.ReadTimeout("slow"), reply(503), GOOD])
    ask(sender, REQUEST)
    assert sender.keys == ["issue-01/a@example.com"] * 3


def send_plan_at_once(code: int, emails: int) -> FakeAsyncSender:
    entries: list[PlanEntry] = []
    for i in range(emails):
        to = "p" + str(i) + "@example.com"
        entries.append(PlanEntry(to=to, subject="Hi", text="Hi", key="issue-01/" + to))
    sender = FakeAsyncSender(code)
    asyncio.run(send_at_once(sender, LOCAL, Plan(run_date="2026-12-07", entries=entries), 0, 5))
    return sender


def test_at_once_also_tries_3_times_with_growing_waits() -> None:
    sender = send_plan_at_once(503, 1)
    assert sender.count == 3
    assert sender.waits[1] > sender.waits[0] > 0


def test_at_once_never_retries_a_422() -> None:
    assert send_plan_at_once(422, 1).count == 1


def test_never_more_than_5_at_once_while_retrying() -> None:
    sender = send_plan_at_once(503, 12)
    assert sender.count == 36
    assert sender.most_running == 5


def test_resend_version_retries_and_sends_the_same_key() -> None:
    sender = FakeSender([reply(503), GOOD])
    assert send_with_resend(sender, LOCAL, EMAIL) == "abc"
    assert sender.keys == ["issue-01/a@example.com"] * 2


def test_resend_version_never_retries_a_422() -> None:
    sender = FakeSender([reply(422)])
    with pytest.raises(DataFileError):
        send_with_resend(sender, LOCAL, EMAIL)
    assert len(sender.keys) == 1


def test_key_is_made_from_the_issue_and_the_recipient() -> None:
    entry = make_entry(read_issue("issues/issue-01.md"), "ayesha.khan@example.com", "Ayesha")
    assert entry.key == "issue-01/ayesha.khan@example.com"


def test_another_issue_or_recipient_has_another_key() -> None:
    assert make_key("issue-01", "a@example.com") != make_key("issue-02", "a@example.com")
    assert make_key("issue-01", "a@example.com") != make_key("issue-01", "b@example.com")


def test_a_key_the_server_cannot_take_is_one_plain_sentence() -> None:
    for name in ["", "x" * 256, "شمارہ"]:
        with pytest.raises(DataFileError):
            make_key(name, "a@example.com")


def test_409_says_the_key_belongs_to_a_different_email() -> None:
    with pytest.raises(DataFileError, match="different email"):
        read_id(reply(409))


def test_the_key_does_not_depend_on_how_the_domain_is_typed() -> None:
    issue = read_issue("issues/issue-01.md")
    assert make_entry(issue, "a@EXAMPLE.com", "A").key == make_entry(issue, "a@example.com", "A").key
