import httpx

WAITS = [1.0, 2.0]  # seconds between the tries, so there are at most 3 tries


def may_succeed_later(response: httpx.Response) -> bool:
    # 429 means "too many requests", and 5xx means the server has trouble of its own.
    return response.status_code == 429 or response.status_code >= 500


def may_connect_later(error: httpx.RequestError) -> bool:
    return isinstance(error, (httpx.ConnectError, httpx.TimeoutException))
