"""Reads our MT5 accounts through the Myfxbook API (`A0-account-source`): `GET` requests only.

The login sends the password in the URL, so no error, chain or log carries a request URL or an
`httpx` exception's text (spec 7.1)."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from assistant.app.accounts import AccountSourceError
from assistant.domain.accounts import (
    AccountInfo,
    ClosedTrade,
    Position,
    Side,
    SourceAccount,
    Transfer,
    clean,
    source_time,
)

BASE_URL = "https://www.myfxbook.com/api/"
TIMEOUT_S = 30  # AC-15
DATE_FORMAT = "%m/%d/%Y %H:%M"

# `httpx` logs each request's URL at INFO.
logging.getLogger("httpx").setLevel(logging.WARNING)


class Myfxbook:
    """Every call raises `AccountSourceError`."""

    def __init__(
        self,
        email: str,
        password: str,
        zone: ZoneInfo | None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._email = email
        self._password = password
        self._zone = zone
        self._http = httpx.Client(base_url=BASE_URL, timeout=TIMEOUT_S, transport=transport)
        self._session: str | None = None
        self._accounts: dict[str, dict[str, Any]] | None = None

    def refresh(self) -> None:
        """Reads the account list again at the next call; the session is kept."""
        self._accounts = None

    def accounts(self) -> list[SourceAccount]:
        return [
            SourceAccount(
                id=account_id,
                login=_string(raw.get("accountId")),
                server=_string(_object(raw.get("server")).get("name")),
                name=_string(raw.get("name")),
            )
            for account_id, raw in self._my_accounts().items()
        ]

    def info(self, account_id: str) -> AccountInfo:
        raw = self._account(account_id)
        return AccountInfo(
            currency=_string(raw.get("currency")),
            balance=_decimal(raw.get("balance")),
            equity=_decimal(raw.get("equity")),
            updated=self._update_time(raw.get("lastUpdateDate")),
        )

    def positions(self, account_id: str) -> list[Position]:
        self._account(account_id)
        return [
            Position(
                symbol=_string(raw.get("symbol")),
                side=_side(raw.get("action")),
                volume=_lots(raw.get("sizing")),
                opened=self._time(raw.get("openTime")),
                open_price=_price(raw.get("openPrice")),
                stop_loss=_decimal(raw.get("sl")),  # 0 is none (`A2-discipline` AC-39)
                take_profit=_decimal(raw.get("tp")),
                swap=_decimal(raw.get("swap")),
                profit=_decimal(raw.get("profit")),
            )
            for raw in self._rows("get-open-trades.json", "openTrades", id=account_id)
        ]

    def history(
        self, account_id: str, start: datetime, end: datetime
    ) -> list[ClosedTrade | Transfer]:
        """Myfxbook takes no range and returns at most its last 50 entries."""
        self._account(account_id)
        rows = self._rows("get-history.json", "history", id=account_id)
        return [self._entry(raw) for raw in rows]

    def _entry(self, raw: dict[str, Any]) -> ClosedTrade | Transfer:
        action = (_string(raw.get("action")) or "").lower()
        opened = self._time(raw.get("openTime"))
        closed = self._time(raw.get("closeTime"))
        if "deposit" in action or "withdraw" in action:
            return Transfer(
                kind="deposit" if "deposit" in action else "withdrawal",
                at=closed or opened,
                amount=_decimal(raw.get("profit")),
            )
        return ClosedTrade(
            symbol=_string(raw.get("symbol")),
            side=_side(action),
            volume=_lots(raw.get("sizing")),
            opened=opened,
            closed=closed,
            open_price=_price(raw.get("openPrice")),
            close_price=_price(raw.get("closePrice")),
            profit=_decimal(raw.get("profit")),
            commission=_decimal(raw.get("commission")),
            swap=_decimal(raw.get("interest")),
            stop_loss=_decimal(raw.get("sl")),
            take_profit=_decimal(raw.get("tp")),
        )

    def _time(self, value: Any) -> datetime | None:
        naive = _naive(value)
        return None if naive is None else source_time(naive, self._zone)

    def _update_time(self, value: Any) -> datetime | None:
        # lastUpdateDate is UTC; trade times are broker time (docs/guides/account-source.md).
        naive = _naive(value)
        return None if naive is None else naive.replace(tzinfo=UTC)

    def _account(self, account_id: str) -> dict[str, Any]:
        raw = self._my_accounts().get(account_id)
        if raw is None:
            raise AccountSourceError("unknown_account", "not among the accounts of our login")
        return raw

    def _my_accounts(self) -> dict[str, dict[str, Any]]:
        """Read once until `refresh`, so a probe stays at four requests."""
        if self._accounts is None:
            rows = self._rows("get-my-accounts.json", "accounts")
            self._accounts = {_string(raw.get("id")) or "": raw for raw in rows}
        return self._accounts

    def _rows(self, method: str, key: str, **params: str) -> list[dict[str, Any]]:
        """One method's list, logging in first; an expired session logs in again once."""
        if self._session is None:
            self._login()
        answer = self._get(method, session=self._session, **params)
        if answer.get("error") and "invalid session" in self._message(answer).lower():
            self._login()
            answer = self._get(method, session=self._session, **params)
        if answer.get("error"):
            message = self._message(answer)
            kind = "unknown_account" if "invalid account" in message.lower() else "unavailable"
            raise AccountSourceError(kind, message)
        rows = answer.get(key)
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            raise AccountSourceError("unavailable", f"unexpected answer to {method}")
        return rows

    def _login(self) -> None:
        answer = self._get("login.json", email=self._email, password=self._password)
        if answer.get("error"):
            raise AccountSourceError("refused", self._message(answer))
        session = answer.get("session")
        if not isinstance(session, str) or not session:
            raise AccountSourceError("unavailable", "no session in the answer to login.json")
        self._session = session

    def _message(self, answer: dict[str, Any]) -> str:
        """The source's own message, without anything of ours it may echo."""
        message = clean(_string(answer.get("message")) or "")
        for secret in (self._password, self._email, self._session):
            if secret:
                message = message.replace(secret, "***")
        return message

    def _get(self, method: str, **params: str | None) -> dict[str, Any]:
        try:
            response = self._http.get(method, params=params)
        except httpx.TimeoutException:
            raise AccountSourceError("unavailable", f"no answer within {TIMEOUT_S} s") from None
        except httpx.HTTPError:
            raise AccountSourceError("unavailable", "the connection failed") from None
        if response.status_code != 200:
            raise AccountSourceError("unavailable", f"HTTP {response.status_code}")
        try:
            answer = json.loads(response.content, parse_float=Decimal)
        except ValueError:
            answer = None
        if not isinstance(answer, dict):
            raise AccountSourceError("unavailable", f"unexpected answer to {method}")
        return answer


def _object(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _string(value: Any) -> str | None:
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        return None
    return str(value) or None


def _decimal(value: Any) -> Decimal | None:
    if isinstance(value, bool) or not isinstance(value, (str, int, Decimal)):
        return None
    try:
        number = Decimal(value)
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


def _price(value: Any) -> Decimal | None:
    """0 is Myfxbook's mark of an unset price, never a price."""
    return _decimal(value) or None


def _lots(sizing: Any) -> Decimal | None:
    """Only a size in lots is a volume; OANDA accounts give units."""
    sizing = _object(sizing)
    return _decimal(sizing.get("value")) if sizing.get("type") == "lots" else None


def _side(action: Any) -> Side | None:
    """`Buy`, `Sell`, and a filled order such as `Buy Limit`."""
    words = action.lower().split() if isinstance(action, str) else []
    first = words[0] if words else ""
    return "buy" if first == "buy" else "sell" if first == "sell" else None


def _naive(value: Any) -> datetime | None:
    try:
        return datetime.strptime(value, DATE_FORMAT)
    except (TypeError, ValueError):
        return None
