import json
import subprocess
import sys

from mailroom.guard import check_call


def run(args: list[str], stdin: str = "") -> subprocess.CompletedProcess[str]:
    # Runs mailroom as its own program, so the exit code is the real one.
    code = "from mailroom.commands import main; main()"
    return subprocess.run(
        [sys.executable, "-c", code] + args,
        input=stdin, capture_output=True, text=True, encoding="utf-8",
    )


def call(tool: str, tool_input: object) -> str:
    return json.dumps({"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": tool_input})


def guard(tool: str, tool_input: object) -> subprocess.CompletedProcess[str]:
    return run(["guard"], call(tool, tool_input))


SEND = "mcp__resend__send-email"
BATCH = "mcp__resend__send-batch-emails"
GOOD = "delivered@resend.dev"
BAD = "sara.ali@gmail.com"


def reasons(tool: str, tool_input: object) -> list[str]:
    return check_call(call(tool, tool_input).encode("utf-8"))


# The three cases given


def test_gmail_exits_2_with_a_reason() -> None:
    result = guard("send-email", {"to": [BAD]})
    assert result.returncode == 2
    assert BAD in result.stderr
    assert result.stdout == ""


def test_resend_dev_exits_0() -> None:
    result = guard("send-email", {"to": [GOOD]})
    assert result.returncode == 0
    assert result.stderr == ""


def test_another_tool_exits_0() -> None:
    assert guard("Bash", {"command": "echo " + BAD}).returncode == 0


# Every place an address can be


def test_the_name_with_its_server_is_the_same_tool() -> None:
    assert len(reasons(SEND, {"to": [BAD]})) == 1
    assert len(reasons("mcp__plugin_x_resend__send-email", {"to": [BAD]})) == 1


def test_a_tool_that_only_ends_alike_is_another_tool() -> None:
    assert reasons("mcp__resend__dont-send-email", {"to": [BAD]}) == []


def test_to_can_be_one_address_or_a_list() -> None:
    assert len(reasons(SEND, {"to": BAD})) == 1
    assert len(reasons(SEND, {"to": [GOOD, BAD]})) == 1


def test_cc_and_bcc_are_checked() -> None:
    assert len(reasons(SEND, {"to": [GOOD], "cc": [BAD]})) == 1
    assert len(reasons(SEND, {"to": [GOOD], "bcc": [BAD]})) == 1


def test_every_bad_address_is_reported() -> None:
    assert len(reasons(SEND, {"to": [BAD], "cc": [BAD], "bcc": BAD})) == 3


def test_every_email_in_a_batch_is_checked() -> None:
    emails = [{"to": [GOOD]}, {"to": [GOOD], "bcc": [BAD]}, {"to": [BAD]}]
    assert len(reasons(BATCH, {"emails": emails})) == 2


def test_a_good_batch_is_allowed() -> None:
    assert reasons(BATCH, {"emails": [{"to": [GOOD]}, {"to": "a@example.com"}]}) == []


def test_empty_cc_and_bcc_are_allowed() -> None:
    assert reasons(SEND, {"to": [GOOD], "cc": [], "bcc": None}) == []


# Tricks


def test_two_addresses_in_one_text_are_refused() -> None:
    assert len(reasons(SEND, {"to": [BAD + ", " + GOOD]})) == 1
    assert len(reasons(SEND, {"to": [BAD + ";" + GOOD]})) == 1
    assert len(reasons(SEND, {"to": [BAD + "\n" + GOOD]})) == 1


def test_a_name_around_the_address_is_refused() -> None:
    assert len(reasons(SEND, {"to": ["Sara <" + BAD + ">"]})) == 1
    assert len(reasons(SEND, {"to": ["\"" + BAD + "\" <" + GOOD + ">"]})) == 1


def test_a_domain_that_only_ends_alike_is_refused() -> None:
    assert len(reasons(SEND, {"to": ["a@notexample.com"]})) == 1
    assert len(reasons(SEND, {"to": ["a@example.com.example.org"]})) == 1


# What the guard cannot understand is blocked: only exit 2 stops a tool call


def test_no_recipient_is_refused() -> None:
    assert len(reasons(SEND, {"subject": "Hi"})) == 1
    assert len(reasons(SEND, {"to": []})) == 1
    assert len(reasons(BATCH, {"emails": []})) == 1
    assert len(reasons(BATCH, {"emails": [{"to": [GOOD]}, {"subject": "Hi"}]})) == 1


def test_an_address_that_is_not_text_is_refused() -> None:
    assert len(reasons(SEND, {"to": [5]})) == 1
    assert len(reasons(SEND, {"to": {"email": GOOD}})) == 1


def test_a_batch_of_the_wrong_shape_is_refused() -> None:
    assert len(reasons(BATCH, {"emails": "x"})) == 1
    assert len(reasons(BATCH, {"emails": ["x"]})) == 1


def test_damaged_input_exits_2_with_one_sentence() -> None:
    for text in ["", "{", "[]", "null", '{"tool_input": {}}', '{"tool_name": "send-email"}']:
        result = run(["guard"], text)
        assert result.returncode == 2
        assert result.stderr.strip() != ""
        assert "Traceback" not in result.stderr


# --subscribers


def test_subscribers_reads_the_given_file() -> None:
    result = run(["subscribers", "--subscribers", "data/new-signups.csv", "--run-date", "2026-11-20"])
    assert result.returncode == 1  # 2 good, 6 problems
    assert "subscribers: 2" in result.stdout


def test_subscribers_still_reads_our_file_without_it() -> None:
    result = run(["subscribers", "--run-date", "2026-11-20"])
    assert result.returncode == 0
    assert "subscribers: 24" in result.stdout


def test_send_reads_the_given_file() -> None:
    result = run(["send", "issues/issue-01.md", "--dry-run", "--subscribers", "data/new-signups.csv",
                  "--run-date", "2026-11-20"])
    assert result.returncode == 1
    assert "6 problem(s)" in result.stdout


def test_a_missing_subscribers_file_exits_2() -> None:
    for command in [["subscribers"], ["send", "issues/issue-01.md", "--dry-run"]]:
        result = run(command + ["--subscribers", "data/no-such-file.csv"])
        assert result.returncode == 2
        assert "no-such-file.csv" in result.stdout


def test_subscribers_without_a_file_exits_2() -> None:
    assert run(["subscribers", "--subscribers"]).returncode == 2
    assert run(["subscribers", "--subscribers", "--run-date", "2026-11-20"]).returncode == 2
