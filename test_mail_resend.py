import json

import httpx
import pytest
import resend

from mailroom.errors import DataFileError
from mailroom.mail import MailServer, Sender
from mailroom.mail_resend import send_with_resend
from mailroom.plan import PlanEntry

# The fake senders stand in for the server, so these tests need no server.
LOCAL = MailServer("http://localhost:4000", "re_practice")
EMAIL = PlanEntry(to="delivered@resend.dev", subject="Hi", text="Hi there", key="issue-01/delivered@resend.dev")


class FakeSender(Sender):
    def __init__(self, response: httpx.Response) -> None:
        self.response = response
        self.requests: list[httpx.Request] = []

    def send(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.response


class FailingSender(Sender):
    def __init__(self, error: httpx.RequestError) -> None:
        self.error = error

    def send(self, request: httpx.Request) -> httpx.Response:
        raise self.error

    def wait(self, seconds: float) -> None:
        pass



def good() -> FakeSender:
    return FakeSender(httpx.Response(200, json={"id": "abc"}))


def no_subject() -> FakeSender:
    body = {"statusCode": 422, "name": "validation_error", "message": "Missing required field: subject"}
    return FakeSender(httpx.Response(422, json=body))


def test_returns_the_id() -> None:
    assert send_with_resend(good(), LOCAL, EMAIL) == "abc"


def test_sends_the_same_request_as_the_httpx_version() -> None:
    sender = good()
    send_with_resend(sender, LOCAL, EMAIL)
    request = sender.requests[0]
    assert request.method == "POST"
    assert str(request.url) == "http://localhost:4000/emails"
    assert request.headers["Authorization"] == "Bearer re_practice"
    assert json.loads(request.content) == {
        "from": "onboarding@resend.dev",
        "to": "delivered@resend.dev",
        "subject": "Hi",
        "text": "Hi there",
    }


def test_points_the_package_at_the_practice_server() -> None:
    send_with_resend(good(), MailServer("http://localhost:4008", "k"), EMAIL)
    assert resend.api_url == "http://localhost:4008"


def test_refuses_another_server() -> None:
    sender = good()
    with pytest.raises(DataFileError):
        send_with_resend(sender, MailServer("https://api.resend.com", "k"), EMAIL)
    assert len(sender.requests) == 0


def test_refuses_another_recipient() -> None:
    sender = good()
    with pytest.raises(DataFileError):
        send_with_resend(sender, LOCAL, PlanEntry(to="a@example.org", subject="Hi", text="Hi", key="issue-01/a"))
    assert len(sender.requests) == 0


def test_422_shows_the_servers_message() -> None:
    with pytest.raises(DataFileError, match="Missing required field: subject"):
        send_with_resend(no_subject(), LOCAL, EMAIL)


def test_422_is_never_retried() -> None:
    sender = no_subject()
    with pytest.raises(DataFileError):
        send_with_resend(sender, LOCAL, EMAIL)
    assert len(sender.requests) == 1


def test_a_redirect_is_not_followed() -> None:
    sender = FakeSender(httpx.Response(307, headers={"Location": "http://example.org/"}))
    with pytest.raises(DataFileError):
        send_with_resend(sender, LOCAL, EMAIL)
    assert len(sender.requests) == 1


def test_no_connection_says_how_to_start_the_server() -> None:
    with pytest.raises(DataFileError, match="not running.*npx emulate start --service resend"):
        send_with_resend(FailingSender(httpx.ConnectError("refused")), LOCAL, EMAIL)


def test_a_lost_answer_says_it_may_have_been_accepted() -> None:
    with pytest.raises(DataFileError, match="may have been accepted"):
        send_with_resend(FailingSender(httpx.ReadTimeout("slow")), LOCAL, EMAIL)
