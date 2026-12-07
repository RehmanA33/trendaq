"""Exness Trader API error codes (PublicApiErrorCode in openapi/trading.public.yaml, v1.0.2).

`code` is the primary signal for automation; `error_message` is `<CATEGORY>_<REASON>`.
Per the spec, public errors are non-retryable by default. Only SYSTEM_* (platform throttling,
temporary outage) are worth an automatic retry with backoff. REQUEST_RATE_LIMIT (endpoint quota)
must be avoided with local request accounting, which the client does (see client.RateLimiter).
"""
from enum import IntEnum


class ExnessCode(IntEnum):
    SYSTEM_RATE_LIMIT = 1
    SYSTEM_TEMPORARY_UNAVAILABLE = 2
    SYSTEM_INTERNAL_ERROR = 3
    AUTH_INVALID_API_KEY = 1000
    AUTH_INVALID_SIGNATURE = 1001
    AUTH_PERMISSION_DENIED = 1002
    ACCOUNT_NOT_FOUND = 2000
    ACCOUNT_DISABLED = 2001
    ACCOUNT_CLOSE_ONLY = 2002
    REQUEST_INVALID = 3000
    REQUEST_INVALID_PARAMETERS = 3001
    REQUEST_INVALID_PRICE = 3002
    REQUEST_INVALID_TIMEFRAME = 3003
    REQUEST_INVALID_TIME_RANGE = 3004
    REQUEST_INVALID_COUNT = 3005
    REQUEST_INVALID_LIMIT = 3006
    REQUEST_INVALID_CURSOR = 3007
    REQUEST_INVALID_PRICE_TYPE = 3008
    REQUEST_INVALID_FILTER_COMBINATION = 3009
    REQUEST_UNSUPPORTED_MEDIA_TYPE = 3010
    REQUEST_METHOD_NOT_ALLOWED = 3011
    REQUEST_ORDER_NOT_FOUND = 3012
    REQUEST_POSITION_NOT_FOUND = 3013
    REQUEST_OPERATION_NOT_FOUND = 3014
    REQUEST_RATE_LIMIT = 3015
    MARKET_INSTRUMENT_NOT_FOUND = 4000
    MARKET_TRADE_DISABLED = 4001
    MARKET_CLOSE_ONLY = 4002
    MARKET_SESSION_CLOSED = 4003
    MARKET_NO_QUOTES = 4004
    TRADING_RULE_INVALID_VOLUME = 5000
    TRADING_RULE_VOLUME_TOO_SMALL = 5001
    TRADING_RULE_VOLUME_TOO_LARGE = 5002
    TRADING_RULE_INVALID_VOLUME_STEP = 5003
    TRADING_RULE_INVALID_REMAINING_VOLUME = 5004
    TRADING_RULE_INVALID_PRICE_LEVELS = 5005
    TRADING_RULE_INSUFFICIENT_MARGIN = 5006
    TRADING_RULE_MARGIN_LEVEL_TOO_LOW = 5007
    TRADING_RULE_OPERATION_RESTRICTED = 5008
    TRADING_RULE_TOO_MANY_PENDING_ORDERS = 5009
    TRADING_RULE_TOO_MANY_OPEN_POSITIONS = 5010
    EXECUTION_REQUOTE = 6000
    EXECUTION_REJECTED = 6001


# Codes worth an automatic retry (with backoff). Everything else needs the user or the request to change.
RETRYABLE = {ExnessCode.SYSTEM_RATE_LIMIT, ExnessCode.SYSTEM_TEMPORARY_UNAVAILABLE, ExnessCode.EXECUTION_REQUOTE}

# What the trader sees
MESSAGES: dict[ExnessCode, str] = {
    ExnessCode.SYSTEM_RATE_LIMIT: "Exness is receiving too many requests right now. Try again shortly.",
    ExnessCode.SYSTEM_TEMPORARY_UNAVAILABLE: "The Exness service is temporarily unavailable. Try again later.",
    ExnessCode.SYSTEM_INTERNAL_ERROR: "Exness returned an internal error. Try again.",
    ExnessCode.AUTH_INVALID_API_KEY: "The API key is invalid or revoked. Add a new key in Accounts.",
    ExnessCode.AUTH_INVALID_SIGNATURE: "The secret key does not match. Enter the correct secret key in Accounts (also check the server clock).",
    ExnessCode.AUTH_PERMISSION_DENIED: "This API key is not allowed to do that (the key must be of type 'Trading' and created for this account).",
    ExnessCode.ACCOUNT_NOT_FOUND: "This Account ID was not found for this API key.",
    ExnessCode.ACCOUNT_DISABLED: "The Exness account is disabled.",
    ExnessCode.ACCOUNT_CLOSE_ONLY: "The account is in close-only mode: positions can be closed, no new trades.",
    ExnessCode.REQUEST_INVALID: "A field in the request is invalid.",
    ExnessCode.REQUEST_INVALID_PARAMETERS: "Invalid request parameters.",
    ExnessCode.REQUEST_INVALID_PRICE: "Invalid price (check the digits or value).",
    ExnessCode.REQUEST_INVALID_TIMEFRAME: "This timeframe is not supported.",
    ExnessCode.REQUEST_INVALID_TIME_RANGE: "Invalid date range (history is limited to 30 days).",
    ExnessCode.REQUEST_INVALID_COUNT: "Invalid candle count (max 1000 per request).",
    ExnessCode.REQUEST_INVALID_LIMIT: "Invalid limit (1 to 200).",
    ExnessCode.REQUEST_INVALID_CURSOR: "The history page token expired. Reload.",
    ExnessCode.REQUEST_INVALID_PRICE_TYPE: "Invalid price type.",
    ExnessCode.REQUEST_INVALID_FILTER_COMBINATION: "This filter combination is not allowed.",
    ExnessCode.REQUEST_UNSUPPORTED_MEDIA_TYPE: "Invalid request format.",
    ExnessCode.REQUEST_METHOD_NOT_ALLOWED: "This operation is not allowed.",
    ExnessCode.REQUEST_ORDER_NOT_FOUND: "Order not found (it may already be filled or cancelled).",
    ExnessCode.REQUEST_POSITION_NOT_FOUND: "Position not found (it may already be closed).",
    ExnessCode.REQUEST_OPERATION_NOT_FOUND: "Operation not found.",
    ExnessCode.REQUEST_RATE_LIMIT: "Too many requests. Wait a second and try again.",
    ExnessCode.MARKET_INSTRUMENT_NOT_FOUND: "This symbol is not available on this Exness account.",
    ExnessCode.MARKET_TRADE_DISABLED: "Trading is disabled on this symbol right now.",
    ExnessCode.MARKET_CLOSE_ONLY: "This symbol is close-only: positions can be closed, no new trades.",
    ExnessCode.MARKET_SESSION_CLOSED: "The market is closed (session closed). Try again when it opens.",
    ExnessCode.MARKET_NO_QUOTES: "No quotes for this symbol right now.",
    ExnessCode.TRADING_RULE_INVALID_VOLUME: "Invalid lot size.",
    ExnessCode.TRADING_RULE_VOLUME_TOO_SMALL: "Lot size is below the minimum.",
    ExnessCode.TRADING_RULE_VOLUME_TOO_LARGE: "Lot size is above the maximum.",
    ExnessCode.TRADING_RULE_INVALID_VOLUME_STEP: "Lot size does not match the volume step (e.g. 0.01).",
    ExnessCode.TRADING_RULE_INVALID_REMAINING_VOLUME: "The remaining lot is not allowed (check the partial close).",
    ExnessCode.TRADING_RULE_INVALID_PRICE_LEVELS: "Price, SL or TP is at an invalid level (the market moved or it is too close). Check and try again.",
    ExnessCode.TRADING_RULE_INSUFFICIENT_MARGIN: "Not enough margin for this lot. Exness raises gold margin before news and weekends (HMR). Lower the lot or add balance.",
    ExnessCode.TRADING_RULE_MARGIN_LEVEL_TOO_LOW: "Margin level is too low. Close a position or add balance.",
    ExnessCode.TRADING_RULE_OPERATION_RESTRICTED: "Exness has restricted this operation on the account.",
    ExnessCode.TRADING_RULE_TOO_MANY_PENDING_ORDERS: "Pending order limit reached. Cancel some orders.",
    ExnessCode.TRADING_RULE_TOO_MANY_OPEN_POSITIONS: "Open position limit reached.",
    ExnessCode.EXECUTION_REQUOTE: "Price changed (requote). Try again.",
    ExnessCode.EXECUTION_REJECTED: "Exness rejected the order.",
}

# OrderReason from the orders history: why an order ended the way it did
ORDER_REASONS = {
    "margin_check_failed": "insufficient margin (Exness margin check failed on trigger)",
    "sl": "stop loss hit",
    "tp": "take profit hit",
    "so": "stop out (margin level too low)",
    "dealer": "closed by the dealer",
    "close_by": "closed by an opposite position",
    "stock_split": "stock split",
    "trading_server": "closed by the Exness trading server",
}


def lookup(code: int | None = None, message: str | None = None) -> ExnessCode | None:
    if code is not None:
        try:
            return ExnessCode(int(code))
        except (ValueError, TypeError):
            pass
    for c in ExnessCode:
        if message and c.name in message:
            return c
    return None


def explain(code: int | None = None, message: str | None = None) -> str:
    """Plain message for a code / `<CATEGORY>_<REASON>` string; falls back to the raw message."""
    c = lookup(code, message)
    return MESSAGES.get(c, message or "Exness error") if c else (message or "Exness error")


def retryable(code: int | None = None, message: str | None = None) -> bool:
    return lookup(code, message) in RETRYABLE
