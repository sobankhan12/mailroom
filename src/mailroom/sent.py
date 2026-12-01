from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, EmailStr, ValidationError

from mailroom.delivery import SendResult
from mailroom.errors import DataFileError
from mailroom.subscribers import Subscriber

NOT_A_SUBSCRIBER = "not a subscriber"


class SentEmail(BaseModel):
    id: str | None  # None means the server did not confirm it
    to: EmailStr
    status: Literal["sent", "failed"]
    problem: str | None


class SentFile(BaseModel):
    issue: str
    run_date: str
    emails: list[SentEmail]


@dataclass
class Report:
    groups: dict[str, int]  # how many emails each group got
    failures: list[SentEmail]


def write_sent(results: list[SendResult], issue_name: str, run_date: str, path: str) -> None:
    emails: list[SentEmail] = []
    for result in results:
        status = "sent" if result.problem is None else "failed"
        emails.append(
            SentEmail(id=result.id, to=result.to, status=status, problem=result.problem)
        )
    sent = SentFile(issue=issue_name, run_date=run_date, emails=emails)
    Path(path).parent.mkdir(exist_ok=True)
    Path(path).write_text(sent.model_dump_json(indent=2), encoding="utf-8")


def read_sent(path: str) -> SentFile:
    if not Path(path).is_file():
        raise DataFileError("There is no file at " + path + ": run mailroom send first.")
    try:
        return SentFile.model_validate_json(Path(path).read_bytes())
    except ValidationError:
        raise DataFileError(path + " is damaged: run mailroom send again to write it new.")


def make_report(sent: SentFile, subscribers: list[Subscriber]) -> Report:
    group_of: dict[str, str] = {}
    groups: dict[str, int] = {}
    for subscriber in subscribers:
        group_of[subscriber.email] = subscriber.group
        groups[subscriber.group] = 0
    failures: list[SentEmail] = []
    for email in sent.emails:
        if email.status == "failed":
            failures.append(email)
        else:
            group = group_of.get(email.to, NOT_A_SUBSCRIBER)
            groups[group] = groups.get(group, 0) + 1
    return Report(groups, failures)
