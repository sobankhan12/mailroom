import json

import httpx
import pytest

from mailroom.errors import DataFileError
from mailroom.issue import read_issue
from mailroom.mail import (
    MailServer,
    make_get_request,
    make_post_request,
    read_id,
    read_server,
    read_status,
)
from mailroom.plan import PlanEntry, make_entry

# These tests build requests and replies, but never send anything, so they need no server.
LOCAL = MailServer("http://localhost:4000", "re_practice")


def email_to(address: str) -> PlanEntry:
    return make_entry(read_issue("issues/issue-01.md"), address, "there")


def test_address_and_key_have_defaults() -> None:
    assert read_server({}) == LOCAL


def test_address_and_key_come_from_the_environment() -> None:
    environment = {"RESEND_API_URL": "http://localhost:4008", "RESEND_API_KEY": "re_other"}
    assert read_server(environment) == MailServer("http://localhost:4008", "re_other")


def test_request_is_post_emails_with_the_key_as_bearer() -> None:
    request = make_post_request(LOCAL, email_to("delivered@resend.dev"))
    assert request.method == "POST"
    assert str(request.url) == "http://localhost:4000/emails"
    assert request.headers["Authorization"] == "Bearer re_practice"


def test_request_has_from_to_subject_and_text() -> None:
    email = email_to("delivered@resend.dev")
    body = json.loads(make_post_request(LOCAL, email).content)
    assert body == {
        "from": "onboarding@resend.dev",
        "to": "delivered@resend.dev",
        "subject": "Charm of Winter 2026 opens Monday",
        "text": email.text,
    }


def test_refuses_the_real_resend_server() -> None:
    with pytest.raises(DataFileError):
        make_post_request(MailServer("https://api.resend.com", "k"), email_to("a@example.com"))


def test_refuses_an_address_that_only_starts_with_localhost() -> None:
    with pytest.raises(DataFileError):
        make_post_request(MailServer("http://localhost.example.org", "k"), email_to("a@example.com"))


def test_refuses_localhost_used_as_a_user_name() -> None:
    with pytest.raises(DataFileError):
        make_post_request(MailServer("http://localhost@example.org", "k"), email_to("a@example.com"))


def test_get_request_also_refuses_another_server() -> None:
    with pytest.raises(DataFileError):
        make_get_request(MailServer("https://api.resend.com", "k"), "some-id")


def test_recipient_at_example_com_is_allowed() -> None:
    assert make_post_request(LOCAL, email_to("a@example.com")).method == "POST"


def test_refuses_a_recipient_anywhere_else() -> None:
    with pytest.raises(DataFileError):
        make_post_request(LOCAL, email_to("a@example.org"))


def test_refuses_a_recipient_that_only_ends_like_ours() -> None:
    with pytest.raises(DataFileError):
        make_post_request(LOCAL, email_to("a@notexample.com"))


def test_refuses_two_recipients_in_one() -> None:
    with pytest.raises(DataFileError):
        email_to("a@example.org,b@example.com")


def test_id_is_read_from_the_reply() -> None:
    assert read_id(httpx.Response(200, json={"id": "abc"})) == "abc"


def test_reply_without_an_id_is_one_plain_sentence() -> None:
    with pytest.raises(DataFileError):
        read_id(httpx.Response(401, json={"message": "no"}))


def test_status_is_read_from_the_email() -> None:
    assert read_status(httpx.Response(200, json={"id": "abc", "status": "delivered"})) == "delivered"
