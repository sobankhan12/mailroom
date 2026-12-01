from collections.abc import Mapping
from typing import Any

import httpx
import resend
from pydantic import ValidationError
from resend.exceptions import ResendError

from mailroom.errors import DataFileError
from mailroom.mail import SENDER, MailServer, Sender, SendReply, ask, check_recipient, check_server
from mailroom.plan import PlanEntry


class LocalClient(resend.HTTPClient):
    # The package's own client follows redirects and proxies, which could take an email
    # away from localhost. This one uses our Sender, which does neither.
    def __init__(self, sender: Sender) -> None:
        self.sender = sender

    def request(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str],
        json: dict[str, object] | list[object] | None = None,
        files: dict[str, Any] | None = None,
        data: dict[str, str] | None = None,
    ) -> tuple[bytes, int, Mapping[str, str]]:
        request = httpx.Request(method, url, headers=headers, json=json)
        try:
            response = ask(self.sender, request)
        except DataFileError as error:
            # A ResendError passes through the package unchanged.
            raise ResendError(0, "no_answer", str(error), "")
        return response.content, response.status_code, response.headers


def send_with_resend(sender: Sender, server: MailServer, email: PlanEntry) -> str:
    check_server(server)
    check_recipient(email)
    resend.api_url = server.url.rstrip("/")  # the package's default is the real server
    resend.api_key = server.key
    resend.default_http_client = LocalClient(sender)
    try:
        reply = resend.Emails.send(
            {"from": SENDER, "to": email.to, "subject": email.subject, "text": email.text},
            {"idempotency_key": email.key},
        )
        return SendReply.model_validate(reply).id
    except ResendError as error:
        if error.error_type == "no_answer":
            raise DataFileError(error.message)
        if str(error.code) == "409":
            raise DataFileError("The key was already used for a different email: " + error.message)
        if str(error.code) == "422":
            raise DataFileError("The server refused the email: " + error.message)
        raise DataFileError(
            "The server gave an unexpected answer, " + str(error.code) + ": " + error.message
        )
    except ValidationError:
        raise DataFileError("The server's answer had no id.")
