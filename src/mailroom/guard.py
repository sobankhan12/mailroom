from typing import Any

from pydantic import BaseModel, EmailStr, ValidationError

from mailroom.errors import DataFileError
from mailroom.mail import check_address

SEND_TOOL = "send-email"
BATCH_TOOL = "send-batch-emails"


class ToolCall(BaseModel):
    tool_name: str
    tool_input: Any = None


class Address(BaseModel):
    email: EmailStr


def is_tool(full_name: str, tool: str) -> bool:
    # Claude Code calls it mcp__resend__send-email: the tool's name comes after the last __
    return full_name.split("__")[-1] == tool


def check_one(where: str, address: Any) -> list[str]:
    # Only a bare address: no name around it, and never two in one text.
    try:
        clean = Address(email=address).email
    except ValidationError:
        return [where + ": " + repr(address) + " is not one valid email address."]
    if clean.lower() != address.lower():
        return [where + ": " + repr(address) + " must be a bare email address."]
    try:
        check_address(clean)
    except DataFileError as error:
        return [where + ": " + str(error)]
    return []


def check_email(where: str, email: Any) -> list[str]:
    if not isinstance(email, dict):
        return [where + " has no recipient."]
    problems: list[str] = []
    count = 0
    for field in ["to", "cc", "bcc"]:
        value = email.get(field)
        if value is None:
            continue
        addresses = value if isinstance(value, list) else [value]
        for address in addresses:
            count += 1
            for problem in check_one(where + " " + field, address):
                problems.append(problem)
    if count == 0:
        problems.append(where + " has no recipient.")
    return problems


def check_call(text: bytes) -> list[str]:
    # Returns why the call is refused. An empty list means it may go ahead.
    try:
        call = ToolCall.model_validate_json(text)
    except ValidationError:
        return ["The tool call could not be read, so it is refused."]
    if is_tool(call.tool_name, SEND_TOOL):
        return check_email("email", call.tool_input)
    if not is_tool(call.tool_name, BATCH_TOOL):
        return []
    emails = call.tool_input.get("emails") if isinstance(call.tool_input, dict) else None
    if not isinstance(emails, list) or len(emails) == 0:
        return ["The batch has no list of emails, so it is refused."]
    problems: list[str] = []
    for i in range(len(emails)):
        for problem in check_email("email " + str(i + 1), emails[i]):
            problems.append(problem)
    return problems
