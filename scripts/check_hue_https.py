"""Read-only Hue migration preflight. Run as a module before a planned rollout."""
import asyncio

from backend.services.hue_transport import HueBridge

_REQUIRED = {str(light_id) for light_id in range(1, 7)}


async def _stream(client) -> bool:
    async with client.stream(
        "GET", "/eventstream/clip/v2", headers={"Accept": "text/event-stream"},
    ) as response:
        content_type = response.headers.get("content-type", "").partition(";")[0]
        return response.status_code == 200 and content_type.strip().lower() == "text/event-stream"


async def check(settings) -> bool:
    """No registration, ID persistence, polling, retargeting or light writes."""
    key = settings.HUE_USERNAME
    bridge = await asyncio.to_thread(
        HueBridge.connect, settings.HUE_BRIDGE_IP, key, settings.HUE_BRIDGE_ID, remember=False,
    )
    try:
        lights = (await asyncio.to_thread(bridge.get_api))["lights"]
        if not _REQUIRED.issubset(lights):
            return False
        async with bridge.endpoint.v2_client(key) as rest:
            response = await rest.get("/light")
            response.raise_for_status()
            body = response.json()
            if body.get("errors") != [] or not isinstance(body.get("data"), list):
                return False
            seen = {}
            for row in body["data"]:
                if not isinstance(row, dict) or row.get("type") != "light":
                    return False
                ref = row.get("id_v1", "")
                if not isinstance(ref, str) or not ref.startswith("/lights/"):
                    continue  # Other v2-only resources need no legacy ID.
                light_id = ref.removeprefix("/lights/")
                rid = row.get("id")
                if (not isinstance(rid, str) or not rid or light_id in seen or rid in seen.values()):
                    return False
                seen[light_id] = rid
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
