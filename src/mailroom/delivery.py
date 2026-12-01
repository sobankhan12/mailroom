import asyncio
import time
from dataclasses import dataclass

import httpx

from mailroom.errors import DataFileError
from mailroom.mail import MailServer, Sender, ask, explain, make_post_request, read_id
from mailroom.plan import Plan


@dataclass
class SendResult:
    to: str
    id: str | None  # None means the email was not confirmed
    problem: str | None  # None means it was accepted


class AsyncSender:
    def __init__(self) -> None:
        self.client = httpx.AsyncClient(trust_env=False)  # never go through a proxy

    async def send(self, request: httpx.Request) -> httpx.Response:
        return await self.client.send(request)

    async def close(self) -> None:
        await self.client.aclose()


def read_latency(text: str) -> float:
    try:
        latency = float(text)
    except ValueError:
        raise DataFileError("--latency must be a number of seconds, like 0.3.")
    if not (latency >= 0 and latency <= 60):
        raise DataFileError("--latency must be from 0 to 60 seconds.")
    return latency


def read_at_once(text: str) -> int:
    try:
        limit = int(text)
    except ValueError:
        raise DataFileError("--at-once must be a whole number, like 5.")
    if limit < 1 or limit > 100:
        raise DataFileError("--at-once must be from 1 to 100.")
    return limit


def make_requests(server: MailServer, plan: Plan) -> list[httpx.Request]:
    # Every request passes the guards before the first email is sent.
    requests: list[httpx.Request] = []
    for entry in plan.entries:
        requests.append(make_post_request(server, entry))
    return requests


def send_one_by_one(
    sender: Sender, server: MailServer, plan: Plan, latency: float
) -> list[SendResult]:
    requests = make_requests(server, plan)
    results: list[SendResult] = []
    for i in range(len(requests)):
        to = plan.entries[i].to
        time.sleep(latency)
        try:
            results.append(SendResult(to, read_id(ask(sender, requests[i])), None))
        except DataFileError as error:
            results.append(SendResult(to, None, str(error)))
    return results


async def send_async(
    sender: AsyncSender, request: httpx.Request, to: str, latency: float
) -> SendResult:
    # Asks once, like ask in mail.py.
    await asyncio.sleep(latency)
    try:
        return SendResult(to, read_id(await sender.send(request)), None)
    except httpx.RequestError as error:
        return SendResult(to, None, str(explain(error, request)))
    except DataFileError as error:
        return SendResult(to, None, str(error))


async def send_at_once(
    sender: AsyncSender, server: MailServer, plan: Plan, latency: float, limit: int
) -> list[SendResult]:
    # Groups of at most limit: the next group starts when the whole group is done.
    requests = make_requests(server, plan)
    results: list[SendResult] = []
    start = 0
    while start < len(requests):
        group = []
        for i in range(start, min(start + limit, len(requests))):
            group.append(send_async(sender, requests[i], plan.entries[i].to, latency))
        for result in await asyncio.gather(*group):  # answers in the order of the group
            results.append(result)
        start += limit
    await sender.close()
    return results
