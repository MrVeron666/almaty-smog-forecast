"""Клиенты внешних источников данных."""
import time

import httpx
import pandas as pd

_EPOCH = pd.Timestamp("1970-01-01", tz="UTC")


def to_unix(values) -> pd.Series:
    """Строки/даты -> секунды Unix (UTC). Не зависит от единиц datetime64 (в pandas 3 это микросекунды)."""
    stamps = pd.to_datetime(pd.Series(values), utc=True, errors="coerce")
    return ((stamps - _EPOCH) // pd.Timedelta(seconds=1)).astype("Int64")


def make_client(user_agent: str, timeout: float = 60.0) -> httpx.Client:
    return httpx.Client(headers={"User-Agent": user_agent}, timeout=timeout, follow_redirects=True)


def get_json(client: httpx.Client, url: str, *, params=None, headers=None, retries: int = 3):
    """GET с повторами при сетевых ошибках, 429 и 5xx."""
    for attempt in range(retries + 1):
        try:
            response = client.get(url, params=params, headers=headers)
        except httpx.TransportError:
            if attempt == retries:
                raise
            time.sleep(2 ** attempt)
            continue
        if response.status_code == 429 or response.status_code >= 500:
            if attempt == retries:
                response.raise_for_status()
            reset = response.headers.get("retry-after") or response.headers.get("x-ratelimit-reset")
            try:
                wait = min(float(reset), 60.0) if reset else 2 ** attempt * 5
            except ValueError:
                wait = 2 ** attempt * 5
            time.sleep(wait)
            continue
        response.raise_for_status()
        return response.json()
    raise RuntimeError("недостижимо")
