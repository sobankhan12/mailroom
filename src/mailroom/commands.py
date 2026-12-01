import asyncio
import os
import sys
import time
from datetime import date

from mailroom.checks import check_issue
from mailroom.delivery import (
    AsyncSender,
    SendResult,
    read_at_once,
    read_latency,
    send_at_once,
    send_one_by_one,
)
from mailroom.errors import DataFileError
from mailroom.guard import check_call
from mailroom.issue import read_issue
from mailroom.mail import (
    Sender,
    ask,
    make_get_request,
    make_post_request,
    read_id,
    read_server,
    read_status,
)
from mailroom.plan import make_entry, make_plan, write_plan
from mailroom.sent import make_report, read_sent, write_sent
from mailroom.subscribers import (
    SubscriberReport,
    check_run_date,
    count_by_group,
    count_joined_since,
    count_subscribers,
    next_send,
    read_subscribers,
)


PLAN_PATH = "outbox/plan.json"
SENT_PATH = "outbox/sent.json"
SUBSCRIBERS_PATH = "data/subscribers.csv"


def has_flag(args: list[str], name: str) -> bool:
    for arg in args:
        if arg == name:
            return True
    return False


def get_option(args: list[str], name: str) -> str:
    i = 0
    while i < len(args) - 1:
        if args[i] == name:
            return args[i + 1]
        i += 1
    return ""


def get_file(args: list[str], command: str) -> str:
    # The file comes right after the command, e.g. mailroom import data/new-signups.csv
    if len(args) < 3 or args[2][0:2] == "--":
        stop("Give a file: mailroom " + command + " <file>")
    return args[2]


def stop(sentence: str) -> None:
    # A user's mistake: one plain sentence, no traceback, exit 2.
    print(sentence)
    sys.exit(2)


def print_problems(report: SubscriberReport) -> None:
    print(str(len(report.problems)) + " problem(s):")
    for problem in report.problems:
        print("  row " + str(problem.row) + ", " + problem.field + ": " + problem.message)


def print_results(results: list[SendResult], seconds: float) -> None:
    sent = 0
    for result in results:
        if result.problem is None:
            sent += 1
            print(result.to + ": " + str(result.id))
        else:
            print(result.to + ": " + result.problem)
    print("sent", sent, "of", len(results), "in", round(seconds, 1), "seconds")
    if sent < len(results):
        sys.exit(1)


def run_guard() -> None:
    # Claude Code stops the tool call only on exit 2, so any trouble here must end in 2.
    try:
        problems = check_call(sys.stdin.buffer.read())
    except Exception:
        problems = ["The guard could not check the tool call, so it is refused."]
    if len(problems) > 0:
        try:
            for problem in problems:
                print(problem, file=sys.stderr)
        finally:
            sys.exit(2)


def get_subscribers_path(args: list[str]) -> str:
    if not has_flag(args, "--subscribers"):
        return SUBSCRIBERS_PATH
    path = get_option(args, "--subscribers")
    if path == "" or path[0:2] == "--":
        stop("Give a file: --subscribers data/subscribers.csv")
    return path


# The command line. Only this part may read today's date, and only this module prints.
def main() -> None:
    if len(sys.argv) > 1:
        command = sys.argv[1]
        if command == "guard":
            run_guard()
            return
        run_date = get_option(sys.argv, "--run-date") or date.today().isoformat()
        try:
            check_run_date(run_date)
            run_command(command, run_date)
        except DataFileError as error:
            stop(str(error))


def run_command(command: str, run_date: str) -> None:
    if command == "subscribers":
        report = read_subscribers(get_subscribers_path(sys.argv), run_date)
        subscribers = report.subscribers
        since_days = get_option(sys.argv, "--since-days")
        if since_days:
            count = count_joined_since(subscribers, run_date, int(since_days))
            print("joined in the last", since_days, "days before", run_date + ":", count)
        else:
            print("subscribers:", count_subscribers(subscribers))
            groups = count_by_group(subscribers)
            for group in groups:
                print("  " + group + ":", groups[group])
        if len(report.problems) > 0:
            print_problems(report)
            sys.exit(1)

    if command == "next-send":
        print("next send:", next_send(run_date))

    if command == "check":
        issue_path = get_file(sys.argv, command)
        issue = read_issue(issue_path)
        problems = check_issue(issue)
        if len(problems) == 0:
            print(issue_path + ": OK")
        else:
            print(issue_path + ": " + str(len(problems)) + " problem(s)")
            for problem in problems:
                print("  " + problem)
            sys.exit(1)

    if command == "import":
        report = read_subscribers(get_file(sys.argv, command), run_date)
        for subscriber in report.subscribers:
            print("accepted:", subscriber.first_name)
        if len(report.problems) > 0:
            print_problems(report)
            sys.exit(1)

    if command == "send":
        issue_path = get_file(sys.argv, command)
        latency = 0.0
        if has_flag(sys.argv, "--latency"):
            latency = read_latency(get_option(sys.argv, "--latency"))
        limit = 1
        if has_flag(sys.argv, "--at-once"):
            limit = read_at_once(get_option(sys.argv, "--at-once"))
        issue = read_issue(issue_path)
        report = read_subscribers(get_subscribers_path(sys.argv), run_date)
        if len(report.problems) > 0:
            print_problems(report)
            sys.exit(1)
        if has_flag(sys.argv, "--dry-run"):
            problems = write_plan(issue, report.subscribers, run_date, PLAN_PATH)
        else:
            problems = check_issue(issue)
        if len(problems) > 0:
            print(issue_path + ": " + str(len(problems)) + " problem(s), no plan written, nothing sent")
            for problem in problems:
                print("  " + problem)
            sys.exit(1)
        if has_flag(sys.argv, "--dry-run"):
            print("wrote " + PLAN_PATH + ": " + str(len(report.subscribers)) + " entries")
            return
        plan = make_plan(issue, report.subscribers, run_date)
        server = read_server(dict(os.environ))
        started = time.perf_counter()
        if has_flag(sys.argv, "--at-once"):
            results = asyncio.run(send_at_once(AsyncSender(), server, plan, latency, limit))
        else:
            results = send_one_by_one(Sender(), server, plan, latency)
        seconds = time.perf_counter() - started
        write_sent(results, issue.name, run_date, SENT_PATH)
        print_results(results, seconds)

    if command == "send-one":
        issue_path = get_file(sys.argv, command)
        to = get_option(sys.argv, "--to")
        if to == "":
            stop("Give a recipient: mailroom send-one <issue> --to delivered@resend.dev")
        issue = read_issue(issue_path)
        problems = check_issue(issue)
        if len(problems) > 0:
            print(issue_path + ": " + str(len(problems)) + " problem(s), nothing sent")
            for problem in problems:
                print("  " + problem)
            sys.exit(1)
        server = read_server(dict(os.environ))
        email = make_entry(issue, to, "there")  # a practice address has no first name
        sender = Sender()
        response = ask(sender, make_post_request(server, email))
        print("status code:", response.status_code)
        email_id = read_id(response)
        print("id:", email_id)
        answer = ask(sender, make_get_request(server, email_id))
        print("status:", read_status(answer, email_id))

    if command == "report":
        sent = read_sent(SENT_PATH)
        check_run_date(sent.run_date)
        subscriber_report = read_subscribers(get_subscribers_path(sys.argv), sent.run_date)
        if len(subscriber_report.problems) > 0:
            print_problems(subscriber_report)
            sys.exit(1)
        result = make_report(sent, subscriber_report.subscribers)
        print(sent.issue + ", run date " + sent.run_date)
        for group in result.groups:
            print("  " + group + ":", result.groups[group])
        if len(result.failures) == 0:
            print("no failures")
        else:
            print(str(len(result.failures)) + " failure(s):")
            for failure in result.failures:
                print("  " + failure.to + ": " + str(failure.problem))
            sys.exit(1)
