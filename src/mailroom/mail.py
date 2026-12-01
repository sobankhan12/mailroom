from dataclasses import dataclass

import httpx
from pydantic import BaseModel, ValidationError

from mailroom.errors import DataFileError
from mailroom.plan import PlanEntry

SENDER = "onboarding@resend.dev"
ALLOWED_DOMAINS = ["@example.com", "@resend.dev"]


@dataclass
class MailServer:
    url: str
    key: str


class SendReply(BaseModel):
    id: str


class StatusReply(BaseModel):
    status: str


def read_server(environment: dict[str, str]) -> MailServer:
    return MailServer(
        environment.get("RESEND_API_URL", "http://localhost:4000"),
        environment.get("RESEND_API_KEY", "re_practice"),
    )


def check_server(server: MailServer) -> None:
    # Guard 1. Compare the whole host: localhost.example.org is not localhost.
    try:
        url = httpx.URL(server.url)
    except httpx.InvalidURL:
        raise DataFileError(server.url + " is not a web address.")
    if url.host != "localhost" or (url.scheme != "http" and url.scheme != "https"):
        raise DataFileError("Refused: sending works only against localhost, not " + server.url + ".")


def check_recipient(email: PlanEntry) -> None:
    # Guard 2.
    for domain in ALLOWED_DOMAINS:
        if email.to[-len(domain) :] == domain:
            return
    raise DataFileError("Refused: " + email.to + " is not at @example.com or @resend.dev.")


def make_post_request(server: MailServer, email: PlanEntry) -> httpx.Request:
    # The only way to make a sending request, so nothing can skip the guards.
    check_server(server)
    check_recipient(email)
    return httpx.Request(
        "POST",
        server.url.rstrip("/") + "/emails",
        headers={"Authorization": "Bearer " + server.key},
        json={"from": SENDER, "to": email.to, "subject": email.subject, "text": email.text},
    )


def make_get_request(server: MailServer, email_id: str) -> httpx.Request:
    check_server(server)
    return httpx.Request(
        "GET",
        server.url.rstrip("/") + "/emails/" + email_id,
        headers={"Authorization": "Bearer " + server.key},
    )


def send_request(request: httpx.Request) -> httpx.Response:
    try:
        # trust_env=False: never go through a proxy, so the request stays on this computer.
        with httpx.Client(trust_env=False) as client:
            return client.send(request)
    except httpx.RequestError:
        raise DataFileError("No answer from " + str(request.url) + ": is the practice server running?")


def read_id(response: httpx.Response) -> str:
    try:
        return SendReply.model_validate_json(response.content).id
    except ValidationError:
        raise DataFileError("The server did not accept the email: " + response.text)


def read_status(response: httpx.Response) -> str:
    try:
        return StatusReply.model_validate_json(response.content).status
    except ValidationError:
        raise DataFileError("The server did not give the email's status: " + response.text)
