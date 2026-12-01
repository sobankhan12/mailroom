from pathlib import Path

from pydantic import BaseModel, EmailStr, ValidationError

from mailroom.checks import check_issue
from mailroom.errors import DataFileError
from mailroom.issue import Issue, fill_in
from mailroom.subscribers import Subscriber

COMPANY_ADDRESS = "12 Leaf Lane, Portland, OR 97201"
UNSUBSCRIBE_URL = "https://gulahmed.example/unsubscribe"


class PlanEntry(BaseModel):
    to: EmailStr
    subject: str
    text: str
    key: str


class Plan(BaseModel):
    run_date: str
    entries: list[PlanEntry]


def fill_company(text: str) -> str:
    text = fill_in(text, "{{company_address}}", COMPANY_ADDRESS)
    return fill_in(text, "{{unsubscribe_url}}", UNSUBSCRIBE_URL)


def make_key(issue_name: str, to: str) -> str:
    # The same issue to the same person always has the same key, so it is sent only once.
    key = issue_name + "/" + to
    if issue_name == "" or len(key) > 256 or not key.isascii():
        raise DataFileError(
            "Cannot make a key from " + key + ": rename the issue file with plain letters, 100 at most."
        )
    return key


def make_entry(issue: Issue, to: str, first_name: str) -> PlanEntry:
    subject = fill_in(issue.subject or "", "{{first_name}}", first_name)
    text = issue.personalize(first_name).strip()
    try:
        entry = PlanEntry(
            to=to, subject=fill_company(subject), text=fill_company(text), key=""
        )
    except ValidationError:
        raise DataFileError(to + " is not one valid email address.")
    entry.key = make_key(issue.name, entry.to)
    return entry


def make_plan(issue: Issue, subscribers: list[Subscriber], run_date: str) -> Plan:
    entries: list[PlanEntry] = []
    for subscriber in subscribers:
        entries.append(make_entry(issue, subscriber.email, subscriber.first_name))
    return Plan(run_date=run_date, entries=entries)


def write_plan(
    issue: Issue, subscribers: list[Subscriber], run_date: str, path: str
) -> list[str]:
    # Returns the issue's problems. Writes the plan only when there are none.
    problems = check_issue(issue)
    if len(problems) == 0:
        plan = make_plan(issue, subscribers, run_date)
        Path(path).parent.mkdir(exist_ok=True)
        Path(path).write_text(plan.model_dump_json(indent=2), encoding="utf-8")
    return problems
