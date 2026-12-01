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


class ErrorReply(BaseModel):
    message: str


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


class Sender:
    def __init__(self) -> None:
        # trust_env=False: never go through a proxy, so the request stays on this computer.
        self.client = httpx.Client(trust_env=False)

    def send(self, request: httpx.Request) -> httpx.Response:
        return self.client.send(request)


def explain(error: httpx.RequestError, request: httpx.Request) -> DataFileError:
    if isinstance(error, (httpx.ConnectError, httpx.ConnectTimeout)):
        return DataFileError(
            "The practice server is not running at " + str(request.url)
            + ". Start it with: npx emulate start --service resend"
        )
    return DataFileError(
        "The answer to " + request.method + " " + str(request.url) + " was lost."
        + " A sent email may have been accepted: check before sending it again."
    )


def ask(sender: Sender, request: httpx.Request) -> httpx.Response:
    # Asks once. A 4xx is an answer, and asking again would get the same one.
    try:
        return sender.send(request)
    except httpx.RequestError as error:
        raise explain(error, request)


def server_message(response: httpx.Response) -> str:
    try:
        return ErrorReply.model_validate_json(response.content).message
    except ValidationError:
        return response.text


def unexpected(response: httpx.Response) -> DataFileError:
    return DataFileError(
        "The server gave an unexpected answer, "
        + str(response.status_code) + ": " + server_message(response)
    )


def read_id(response: httpx.Response) -> str:
    if response.status_code == 422:
        raise DataFileError("The server refused the email: " + server_message(response))
    if response.status_code != 200:
        raise unexpected(response)
    try:
        return SendReply.model_validate_json(response.content).id
    except ValidationError:
        raise unexpected(response)


def read_status(response: httpx.Response, email_id: str) -> str:
    if response.status_code == 404:
        raise DataFileError("The id " + email_id + " is unknown to the server.")
    if response.status_code != 200:
        raise unexpected(response)
    try:
        return StatusReply.model_validate_json(response.content).status
    except ValidationError:
        raise unexpected(response)
