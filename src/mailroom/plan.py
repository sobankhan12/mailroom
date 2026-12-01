from pathlib import Path

from pydantic import BaseModel

from mailroom.checks import check_issue
from mailroom.issue import Issue, fill_in
from mailroom.subscribers import Subscriber

COMPANY_ADDRESS = "12 Leaf Lane, Portland, OR 97201"
UNSUBSCRIBE_URL = "https://gulahmed.example/unsubscribe"


class PlanEntry(BaseModel):
    to: str
    subject: str
    text: str


class Plan(BaseModel):
    run_date: str
    entries: list[PlanEntry]


def fill_company(text: str) -> str:
    text = fill_in(text, "{{company_address}}", COMPANY_ADDRESS)
    return fill_in(text, "{{unsubscribe_url}}", UNSUBSCRIBE_URL)


def make_plan(issue: Issue, subscribers: list[Subscriber], run_date: str) -> Plan:
    entries: list[PlanEntry] = []
    for subscriber in subscribers:
        subject = fill_in(issue.subject or "", "{{first_name}}", subscriber.first_name)
        text = issue.personalize(subscriber.first_name).strip()
        entries.append(
            PlanEntry(
                to=subscriber.email, subject=fill_company(subject), text=fill_company(text)
            )
        )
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
