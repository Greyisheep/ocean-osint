"""Shared AISStream WebSocket session helpers (reconnect, ping, subscribe deadline)."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import websockets

from ocean_osint.infrastructure.sources.aisstream import build_subscription_message, cap_ship_mmsi_list
from ocean_osint.settings import AppSettings

logger = logging.getLogger(__name__)

DEFAULT_FILTER_MESSAGE_TYPES = ["PositionReport", "ShipStaticData"]


def filter_message_types_for_settings(settings: AppSettings) -> list[str]:
    raw = getattr(settings, "aisstream_filter_message_types", None)
    if not raw or not str(raw).strip():
        return list(DEFAULT_FILTER_MESSAGE_TYPES)
    return [part.strip() for part in str(raw).split(",") if part.strip()]


def websocket_connect_kwargs(settings: AppSettings) -> dict[str, Any]:
    kwargs: dict[str, Any] = {
        "ping_interval": settings.aisstream_ping_interval_seconds,
        "ping_timeout": settings.aisstream_ping_timeout_seconds,
        "close_timeout": settings.aisstream_close_timeout_seconds,
        "open_timeout": settings.aisstream_open_timeout_seconds,
    }
    if settings.aisstream_max_message_bytes is not None:
        kwargs["max_size"] = settings.aisstream_max_message_bytes
    return kwargs


def build_live_subscription(
    settings: AppSettings,
    *,
    bounding_boxes: list[list[list[float]]] | None = None,
    ship_mmsi: list[str] | None = None,
) -> dict[str, Any]:
    """Subscription payload for live capture; respects MMSI cap and message-type filters."""
    mmsi = None
    overflow: list[str] = []
    if ship_mmsi:
        mmsi, overflow = cap_ship_mmsi_list(ship_mmsi)
        if overflow:
            logger.warning(
                "AISStream MMSI filter capped at %s; %s MMSI not subscribed in this session",
                len(mmsi),
                len(overflow),
            )
    boxes = bounding_boxes if bounding_boxes is not None else [[[-90, -180], [90, 180]]]
    return build_subscription_message(
        settings.aisstream_api_key or "",
        bounding_boxes=boxes,
        message_types=filter_message_types_for_settings(settings),
        ship_mmsi=mmsi,
        cap_mmsi=False,
    )


async def send_subscription(
    websocket: Any,
    subscription: dict[str, Any],
    *,
    subscribe_timeout_seconds: float,
) -> None:
    await asyncio.wait_for(websocket.send(json.dumps(subscription)), timeout=subscribe_timeout_seconds)


async def recv_json_line(
    websocket: Any,
    *,
    recv_timeout_seconds: float,
) -> dict[str, Any]:
    raw = await asyncio.wait_for(websocket.recv(), timeout=recv_timeout_seconds)
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8")
    return json.loads(raw)


async def capture_aisstream_messages(
    *,
    settings: AppSettings,
    message_count: int,
    ship_mmsi: list[str] | None = None,
    bounding_boxes: list[list[list[float]]] | None = None,
) -> list[dict[str, Any]]:
    """
    Collect up to message_count JSON messages with reconnect and subscribe deadline.
    """
    if not settings.aisstream_api_key:
        raise ValueError("AISSTREAM_API_KEY is required for live AISstream capture.")

    subscription = build_live_subscription(settings, bounding_boxes=bounding_boxes, ship_mmsi=ship_mmsi)
    url = settings.aisstream_websocket_url
    connect_kw = websocket_connect_kwargs(settings)
    subscribe_timeout = settings.aisstream_subscribe_timeout_seconds
    max_attempts = max(1, settings.aisstream_max_reconnect_attempts)

    messages: list[dict[str, Any]] = []
    last_error: BaseException | None = None

    for attempt in range(max_attempts):
        try:
            async with websockets.connect(url, **connect_kw) as websocket:
                await send_subscription(websocket, subscription, subscribe_timeout_seconds=subscribe_timeout)
                recv_timeout = float(
                    settings.aisstream_recv_timeout_seconds
                    if settings.aisstream_recv_timeout_seconds > 0
                    else settings.http_timeout_seconds
                )
                while len(messages) < message_count:
                    msg = await recv_json_line(websocket, recv_timeout_seconds=max(5.0, recv_timeout))
                    messages.append(msg)
            return messages
        except Exception as exc:
            last_error = exc
            logger.warning("AISStream capture attempt %s/%s failed: %s", attempt + 1, max_attempts, exc)
            if attempt + 1 < max_attempts:
                await asyncio.sleep(0.5 * (attempt + 1))

    assert last_error is not None
    raise last_error
