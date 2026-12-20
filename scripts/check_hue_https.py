"""Read-only Hue migration preflight. Run as a module before a planned rollout."""
import asyncio

from backend.services.hue_transport import HueBridge, valid_event_stream, validated_light_resources

_REQUIRED = frozenset(str(light_id) for light_id in range(1, 7))


async def _stream(client) -> bool:
    async with client.stream(
        "GET", "/eventstream/clip/v2", headers={"Accept": "text/event-stream"},
    ) as response:
        return valid_event_stream(response)


async def check(settings) -> bool:
    """No registration, ID persistence, polling, retargeting or light writes."""
    key = settings.HUE_USERNAME
    bridge = await asyncio.to_thread(
        HueBridge.connect, settings.HUE_BRIDGE_IP, key, settings.HUE_BRIDGE_ID, remember=False,
        required_power=_REQUIRED,
    )
    try:
        async with bridge.endpoint.v2_client(key) as rest:
            response = await rest.get("/light")
            if response.status_code != 200:
                return False
            rows = validated_light_resources(response.json())
            seen = {row["id_v1"].removeprefix("/lights/") for row in rows if "id_v1" in row}
            if not _REQUIRED.issubset(seen):
                return False
        async with bridge.endpoint.v2_client(key, stream=True) as stream:
            return await asyncio.wait_for(_stream(stream), timeout=10.0)
    finally:
        await asyncio.to_thread(bridge.close)


def main() -> int:
    try:
        from backend.config import settings

        if asyncio.run(check(settings)):
            print("Hue HTTPS verified. Lights 1 through 6 mapped on both APIs. Event stream opened.")
            return 0
    except KeyboardInterrupt:
        print("Hue HTTPS check cancelled. Leave the running service in place.")
        return 130
    except Exception:
        pass  # Never print configuration, remote bodies, addresses or credential-bearing URLs.
    print("Hue HTTPS check failed. Leave the running service in place. See docs/HUE_HTTPS.md.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
