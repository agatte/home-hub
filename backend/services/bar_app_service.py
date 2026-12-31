"""
Bar app integration — polls bar status from the Home Bar app on the LAN.
"""
import logging
import time
from typing import Any, Optional

import httpx
from fastapi import HTTPException

logger = logging.getLogger("home_hub.bar_app")

CACHE_TTL = 600  # 10 minutes


class BarAppService:
    """Polls the Home Bar app API for inventory and party status."""

    def __init__(self, api_url: str) -> None:
        self._api_url = api_url.rstrip("/")
        self.app_url: str = self._api_url
        self._cache: Optional[dict[str, Any]] = None
        self._cache_time: float = 0

    def invalidate(self) -> None:
        self._cache = None
        self._cache_time = 0

    async def _guest_request(self, path: str, order: dict | None = None) -> dict:
        """Do not cache live menus, echo upstream errors or replay a write."""
        try:
            async with httpx.AsyncClient(timeout=4.0, trust_env=False) as client:
                url = f"{self._api_url}{path}"
                if order is None:
                    response = await client.get(url)
                else:
                    response = await client.post(url, json=order)
                if response.status_code == 409:
                    raise HTTPException(409, "The menu changed. Refresh before ordering.")
                if response.status_code == 404:
                    raise HTTPException(404, "Bar item unavailable")
                response.raise_for_status()
                data = response.json()
                if not isinstance(data, dict):
                    raise ValueError
                return data
        except (httpx.HTTPError, ValueError) as exc:
            raise HTTPException(502, "Bar unavailable") from exc

    async def guest_menu(self) -> dict:
        return await self._guest_request("/api/party/guest-menu")

    async def place_guest_order(self, order: dict) -> dict:
        result = await self._guest_request("/api/orders", order)
        self.invalidate()
        return result

    async def guest_progress(self, order_id: int) -> dict:
        return await self._guest_request(f"/api/orders/{order_id}/progress")

    async def get_status(self) -> Optional[dict[str, Any]]:
        """Get bar status summary.

        Returns cached data if fresh (< 10 min old). Otherwise fetches
        from the bar app /api/status endpoint.

        Returns dict with total_bottles, makeable_count, party_mode, etc.
        or None on failure.
        """
        now = time.time()
        if self._cache and (now - self._cache_time) < CACHE_TTL:
            return self._cache

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(f"{self._api_url}/api/status")
                resp.raise_for_status()
                data = resp.json()

                summary = data.get("bar_summary")
                if isinstance(summary, dict) and summary:
                    self._cache = summary
                    self._cache_time = now
                    logger.info(
                        "Bar status updated: %s bottles, %s makeable, party=%s",
                        summary.get("total_bottles", 0),
                        summary.get("makeable_count", 0),
                        summary.get("party_mode", False),
                    )
                    return summary

                return None

        except Exception as e:
            logger.warning("Bar app fetch failed: %s", e)
            return {**self._cache, "stale": True} if self._cache else None

    async def notify_party_mode(self, activate: bool) -> bool:
        """Tell the bar app to activate or deactivate party mode.

        Only an explicit host Social request opens ordering. The host ends it in Home Bar.
        """
        endpoint = "/api/party/activate" if activate else "/api/party/deactivate"
        try:
            async with httpx.AsyncClient(timeout=4.0, trust_env=False) as client:
                resp = await client.post(f"{self._api_url}{endpoint}")
                resp.raise_for_status()
                if resp.json().get("active") is not activate:
                    return False
                self.invalidate()
                logger.info("Bar app party mode %s", "activated" if activate else "deactivated")
                return True
        except Exception as e:
            logger.warning("Bar app party notify failed: %s", e)
            return False
