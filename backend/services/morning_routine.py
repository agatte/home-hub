"""
Morning routine service — replaces the Alexa 6:40 AM weekday routine.

Fetches weather and traffic data, generates a TTS greeting, plays it on
Sonos, and triggers the morning light ramp.

Also provides a sunrise_ramp() coroutine that gradually wakes the bedroom
lamp over 30 minutes before the routine fires — warm candlelight to daylight.
"""
import asyncio
import logging
from functools import partial
from typing import Optional

import httpx

from backend.services.scheduler import AsyncScheduler, ScheduledTask

logger = logging.getLogger("home_hub.morning")


class MorningRoutineService:
    """
    Executes the morning routine: weather + traffic TTS, light ramp.

    At 6:40 AM ET on weekdays:
    1. Fetch current weather from the NWS weather service
    2. Fetch commute traffic from Google Maps Directions API
    3. Generate TTS: "Good morning Anthony. It's 45 degrees and cloudy.
       Your commute is currently 28 minutes with light traffic."
    4. Play on Sonos via existing TTS service
    5. Trigger morning light ramp via automation engine
    """

    def __init__(
        self,
        tts_service,
        automation_engine,
        weather_service=None,
        google_maps_key: Optional[str] = None,
        home_address: str = "",
        work_address: str = "",
        morning_volume: int = 40,
    ) -> None:
        self._tts = tts_service
        self._automation = automation_engine
        self._weather_service = weather_service
        self._google_maps_key = google_maps_key
        self._home_address = home_address
        self._work_address = work_address
        self._morning_volume = morning_volume
        self._sunrise_active: asyncio.Task | None = None
        self._briefing_active = False
        self.schedule_lock = asyncio.Lock()
        self._revision = 0
        self.wake_job = ScheduledTask("morning_routine", 0, 0, persist_before_run=True)
        self.sunrise_job = ScheduledTask("sunrise_ramp", 0, 0, persist_before_run=True)

    def configure_schedule(
        self, scheduler: AsyncScheduler, *, hour: int, minute: int, enabled: bool, volume: int,
    ) -> None:
        """Publish both jobs without yielding or replacing their run history."""
        self._morning_volume = volume
        wake, sunrise = self.wake_job, self.sunrise_job
        if self._revision and (hour, minute, enabled) == (wake.hour, wake.minute, wake.enabled):
            return

        self._revision += 1
        # Cancel only the delayed lamp writer. An admitted Sonos interruption
        # must be allowed to finish duck/restore under its own ownership rules.
        if self._sunrise_active is not None and not self._sunrise_active.cancelling():
            self._sunrise_active.cancel()

        wake.hour, wake.minute = hour, minute
        wake.enabled = sunrise.enabled = enabled
        day_shift, start = divmod(hour * 60 + minute - 30, 1440)
        sunrise.hour, sunrise.minute = divmod(start, 60)
        sunrise.weekdays = sorted((day + day_shift) % 7 for day in wake.weekdays)
        wake.callback = partial(self.execute, revision=self._revision)
        sunrise.callback = partial(self.sunrise_ramp, revision=self._revision)
        if self._revision == 1:
            scheduler.add_task(sunrise)
            scheduler.add_task(wake)

    def _schedule_matches(self, revision: int) -> bool:
        return self.wake_job.enabled and revision == self._revision

    async def _current(self, revision: int | None) -> bool:
        # Manual Test ignores the weekday schedule but still waits for a
        # pending volume edit to finish before admitting speech.
        async with self.schedule_lock:
            return revision is None or self._schedule_matches(revision)

    async def execute(self, *, revision: int | None = None) -> bool:
        """Run one briefing and lighting pass. Never retry a partial effect."""
        async def allowed() -> bool:
            return await self._current(revision) and (
                self._automation is None or not self._automation.is_dnd_active()
            )

        if not await allowed() or self._briefing_active:
            return False
        self._briefing_active = True
        try:
            weather = await self._fetch_weather()
            traffic = await self._fetch_traffic()
            greeting = " ".join(part for part in ("Good morning Anthony.", weather, traffic) if part)
            if not await allowed():
                return False
            volume = self._morning_volume

            async def speech_allowed() -> bool:
                # TTS checks again after synthesis and at dispatch. A quieter
                # setting vetoes this queued clip without invalidating the lights.
                return await allowed() and volume <= self._morning_volume

            try:
                spoken = await self._tts.speak(
                    greeting, volume=volume, admission=speech_allowed,
                )
            except Exception:
                logger.exception("Morning TTS failed")
                return False

            if self._automation is None or not await allowed():
                return False
            try:
                schedule_current = None if revision is None else partial(self._schedule_matches, revision)
                result = await self._automation.apply_wake_lights(schedule_current)
            except Exception:
                logger.exception("Morning light ramp failed")
                return False
            return spoken is True and not result.failed and bool(result.successful or result.deduplicated)
        finally:
            self._briefing_active = False

    async def _fetch_weather(self) -> Optional[str]:
        """Fetch current weather from the NWS-backed weather service.

        Returns:
            Formatted weather string, or None if unavailable.
        """
        if not self._weather_service:
            logger.warning("No weather service — skipping weather")
            return None

        try:
            data = await self._weather_service.get_current()
            if not data:
                return None

            temp = data["temp"]
            feels_like = data["feels_like"]
            conditions = data["description"]

            result = f"It's {temp} degrees and {conditions}."
            if abs(temp - feels_like) >= 5:
                result += f" Feels like {feels_like}."

            return result

        except Exception as e:
            logger.error("Weather fetch failed: %s", e)
            return None

    async def sunrise_ramp(self, *, revision: int | None = None) -> bool:
        """
        Gradual 30-minute bedroom lamp ramp simulating sunrise.

        Runs 30 minutes before the morning routine. Over 15 steps (every 2 min):
        - Color temp:  500 mirek (2000K candlelight) → 250 mirek (4000K daylight)
        - Brightness:  1 (barely visible) → 150 (moderate)
        - Transition:  12 seconds per step for smooth blending

        Only controls light "2" (bedroom lamp). Other lights stay off.
        """
        # No await before claiming the guard: concurrent invocations must
        # return promptly, rather than queue a second thirty-minute ramp.
        if self._sunrise_active or self._automation is None:
            return False
        self._sunrise_active = asyncio.current_task()
        try:
            for step in range(16):
                if not await self._current(revision):
                    return False
                progress = step / 15
                state = {
                    "on": True,
                    "ct": int(500 + (250 - 500) * progress),
                    "bri": int(1 + (150 - 1) * progress),
                }
                result = await self._automation.apply_sunrise_light_step(
                    "2", state, transitiontime=120,
                )
                if (
                    "2" in result.skipped or "2" in result.failed
                    or "2" not in (result.successful | result.deduplicated)
                ):
                    logger.info("Sunrise ramp stopped - target not accepted")
                    return False
                if step < 15:
                    await asyncio.sleep(120)
            logger.info("Sunrise ramp complete - bedroom lamp at daylight brightness")
            return True
        except asyncio.CancelledError:
            logger.info("Sunrise ramp cancelled")
            raise
        except Exception:
            logger.exception("Sunrise ramp failed")
            return False
        finally:
            self._sunrise_active = None

    async def _fetch_traffic(self) -> Optional[str]:
        """
        Fetch commute traffic from Google Maps Directions API.

        Returns:
            Formatted traffic string, or None if unavailable.
        """
        if not self._google_maps_key or not self._home_address or not self._work_address:
            logger.warning("Missing Google Maps key or addresses — skipping traffic")
            return None

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(
                    "https://maps.googleapis.com/maps/api/directions/json",
                    params={
                        "origin": self._home_address,
                        "destination": self._work_address,
                        "departure_time": "now",
                        "key": self._google_maps_key,
                    },
                )
                resp.raise_for_status()
                data = resp.json()

            if data.get("status") != "OK" or not data.get("routes"):
                return None

            leg = data["routes"][0]["legs"][0]
            normal_seconds = leg["duration"]["value"]
            normal_minutes = round(normal_seconds / 60)

            # Traffic duration (may not always be available)
            traffic_duration = leg.get("duration_in_traffic", {})
            traffic_seconds = traffic_duration.get("value", normal_seconds)
            traffic_minutes = round(traffic_seconds / 60)

            delay = traffic_minutes - normal_minutes

            if delay <= 2:
                status = "with light traffic"
            elif delay <= 10:
                status = f"with moderate traffic, about {delay} minutes slower than usual"
            else:
                status = f"with heavy traffic, about {delay} minutes slower than usual"

            return f"Your commute to work is currently {traffic_minutes} minutes {status}."

        except Exception as e:
            logger.error(f"Traffic fetch failed: {e}")
            return None
