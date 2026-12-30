"""
Application configuration — reads from .env file.

All secrets and environment-specific values live in .env (never committed).
"""
import os
import stat
from typing import Optional

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from backend.paths import DATA_DIR, PROJECT_ROOT

STATIC_DIR = PROJECT_ROOT / "backend" / "static"
TTS_DIR = STATIC_DIR / "tts"
LOG_DIR = PROJECT_ROOT / "logs"


class Settings(BaseSettings):
    """Application settings loaded from environment variables / .env file."""

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # App
    APP_ENV: str = "development"
    HOME_HUB_DESK_HISTORY_ENABLED: bool = False
    PRESENCE_LITE_HOST: str = ""  # Optional private IPv4. Blank disables the owner preview.
    HOME_HUB_SERVER_TLS_CERTFILE: Optional[str] = None
    HOME_HUB_SERVER_TLS_KEYFILE: Optional[str] = None
    HOME_HUB_SERVER_TLS_HOST: str = "127.0.0.1"
    HOME_HUB_SERVER_TLS_PORT: int = 8443
    LOCAL_IP: str = "127.0.0.1"
    # Optional stable role for pc_agent activity reports: desktop or latitude.
    HOME_HUB_AGENT_DEVICE: Optional[str] = None
    # Relative path from PROJECT_ROOT to the SvelteKit static build directory.
    FRONTEND_BUILD: str = "frontend-svelte/build"
    # Optional absolute path to one trusted, self-contained offline walkthrough.
    HOME_HUB_APARTMENT_WALKTHROUGH_FILE: str = ""
    HOME_HUB_APARTMENT_MOTION_FILE: str = ""

    # Hue Bridge
    HUE_BRIDGE_IP: str = "192.168.86.50"
    HUE_USERNAME: str = ""
    HUE_BRIDGE_ID: str = ""

    # Sonos (auto-discovered if not set)
    SONOS_IP: Optional[str] = None

    # TTS
    TTS_VOICE: str = "en-US-GuyNeural"
    TTS_VOLUME: int = 10

    # Logging
    LOG_LEVEL: str = "INFO"

    # Morning routine — weather comes from NWS (api.weather.gov, no API
    # key needed); the OpenWeather setting from before that switch was
    # removed 2026-05-05 (audit). Don't re-add without a use case.
    GOOGLE_MAPS_API_KEY: Optional[str] = None
    HOME_ADDRESS: str = ""
    WORK_ADDRESS: str = ""
    MORNING_ROUTINE_HOUR: int = 6
    MORNING_ROUTINE_MINUTE: int = 40
    MORNING_VOLUME: int = 10
    TIMEZONE: str = "America/Indiana/Indianapolis"

    # Weather location is deliberately deployment configuration, not source
    # code. Set latitude and longitude together to enable NWS point discovery.
    WEATHER_LATITUDE: Optional[float] = None
    WEATHER_LONGITUDE: Optional[float] = None
    WEATHER_LOCATION_LABEL: str = "Home"
    # Comma-separated station IDs, tried before the NWS point station list.
    WEATHER_PREFERRED_STATIONS: str = ""

    # Music Discovery
    LASTFM_API_KEY: Optional[str] = None
    LASTFM_SHADOW_ENABLED: bool = False
    LASTFM_SHADOW_USERNAME: str = ""
    LASTFM_SHADOW_POLL_MINUTES: int = 15
    GAME_MUSIC_AUTOPLAY: bool = False
    APPLE_REPLAY_SYNC_ENABLED: bool = False

    # Plant App Integration
    PLANT_APP_API_URL: Optional[str] = None
    PLANT_APP_EMAIL: Optional[str] = None
    PLANT_APP_PASSWORD: Optional[str] = None
    # Escape hatch for the rare case the upstream Plant App API doesn't
    # support TLS. Default False forces https://; setting this to True
    # allows http:// but the service logs a WARNING on every login so
    # the insecure state stays visible. Never set in normal operation.
    PLANT_APP_ALLOW_INSECURE: bool = False

    # Home Bar Integration
    BAR_APP_URL: Optional[str] = None

    # Guest WiFi — surfaces a QR on the dashboard and /guest landing page.
    # When SSID/password are empty, the widget renders a "not configured"
    # state and the /api/guest/wifi route returns {configured: false}.
    GUEST_WIFI_SSID: str = ""
    GUEST_WIFI_PASSWORD: str = ""
    GUEST_WIFI_SECURITY: str = "WPA"  # WPA | WEP | nopass
    # Public guest gateway. Cloudflare terminates HTTPS at GUEST_PUBLIC_URL,
    # while the gateway itself binds loopback-only on GUEST_GATEWAY_INTERNAL_URL.
    GUEST_PUBLIC_URL: str = ""
    GUEST_GATEWAY_INTERNAL_URL: str = "http://127.0.0.1:8003"
    GUEST_INVITE_TTL_SECONDS: int = 600
    GUEST_SESSION_TTL_SECONDS: int = 43200

    # Pi-hole DNS ad blocker (optional — enables network stats widget)
    PIHOLE_API_URL: Optional[str] = None
    PIHOLE_API_KEY: Optional[str] = None

    # API-key auth on write endpoints. External/non-bypassed callers need a
    # matching X-API-Key; localhost, configured TRUSTED_LAN_IPS, and private
    # addresses use require_api_key()'s ordinary bypass. See backend/api/auth.py.
    HOME_HUB_API_KEY: Optional[str] = None
    HOME_HUB_OWNER_PASSWORD_VERIFIER: Optional[str] = None
    HOME_HUB_OWNER_ALLOWED_ORIGINS: str = ""
    HOME_HUB_DESK_READ_SHA256: str = ""
    # Comma-separated additional IPs that bypass X-API-Key. Private/LAN
    # addresses are already covered by require_api_key()'s ordinary bypass.
    TRUSTED_LAN_IPS: str = ""

    # Custom Alexa Skill — separate secret from HOME_HUB_API_KEY
    # so the Skill can be rotated independently. Required on tunneled
    # callers (X-Tunnel-Origin: cloudflare); ignored everywhere else.
    HOME_HUB_SKILL_TOKEN: Optional[str] = None

    # Legacy configuration compatibility only. The former bedroom rule
    # has no periodic caller. Desktop Bed supplies location alone.
    ZONE_POSTURE_RULE_APPLY: bool = True

    # #198 shadow-only camera challenger harness. Disabled by default.
    CAMERA_SHADOW_BAKEOFF_ENABLED: bool = False
    CAMERA_SHADOW_YOLO_ENABLED: bool = False
    CAMERA_SHADOW_YOLO_MODEL_PATH: str = ""
    CAMERA_SHADOW_YOLO_PERSON_CONFIDENCE: float = 0.05
    CAMERA_SHADOW_YOLO_KEYPOINT_CONFIDENCE: float = 0.25
    CAMERA_SHADOW_CAPTURE_LABEL: str = ""
    CAMERA_SHADOW_CAPTURE_DIR: str = "/tmp/homehub-camera-shadow"
    CAMERA_SHADOW_CAPTURE_MAX_RECORDS: int = 1000


    # Promoted #198 Latitude person-authority path. Disabled until an explicit
    # production rollout supplies the validated OpenVINO model artifact.
    CAMERA_YOLO_AUTHORITY_ENABLED: bool = False
    CAMERA_YOLO_AUTHORITY_MODEL_PATH: str = ""
    CAMERA_YOLO_AUTHORITY_PERSON_CONFIDENCE: float = 0.25
    CAMERA_YOLO_AUTHORITY_BLINDED_CONFIDENCE: float = 0.01
    CAMERA_YOLO_AUTHORITY_PRESENT_DWELL_FRAMES: int = 3

    # First #129/#130 living-room atmosphere slice. Default false keeps the
    # accepted implementation observable but does not change production Hue
    # behavior until the palette has been reviewed and rollout is explicit.
    LIVING_ROOM_ATMOSPHERE_ENABLED: bool = False

    # Sentry error reporting — DSN from sentry.io project. When unset,
    # sentry_sdk.init() is called with dsn=None which silently disables
    # ingestion (no events sent). Free tier = 10k events/month.
    SENTRY_DSN: Optional[str] = None

    # NotifierService — pushes "what just changed and why" to desktop +
    # phone. NTFY_TOPIC doubles as the auth boundary on the hosted ntfy.sh
    # service (anyone subscribed to the topic name gets the messages), so
    # treat it like an API key. When unset, the service still broadcasts
    # the "notification" WS event (desktop toast works), but skips the
    # phone push. NTFY_SERVER lets us point at a self-hosted instance
    # later without code changes.
    NTFY_TOPIC: Optional[str] = None
    NTFY_SERVER: str = "https://ntfy.sh"

    # Bounded auto-remediation (source-trust watchdog). Two-stage kill-switch:
    # REMEDIATION_ENABLED gates the whole subsystem (status endpoint + audit
    # log); REMEDIATION_AUTONOMOUS additionally permits the remediator agent to
    # *execute* whitelisted fixes. With ENABLED=true + AUTONOMOUS=false the
    # remediator runs propose-only: it records what it *would* do and notifies,
    # but mutates nothing. Ship propose-only; flip to autonomous per-action only
    # after the audit log shows clean proposals. Both default false → the
    # subsystem is inert until explicitly turned on.
    REMEDIATION_ENABLED: bool = False
    REMEDIATION_AUTONOMOUS: bool = False
    # Rate ceilings so a misfiring policy can't storm the apartment: at most N
    # auto-executed fixes per rolling 24h, and a per-action cooldown (seconds)
    # so the same fix can't repeat in a tight loop (mirrors the celebration
    # cooldown + rule-refractory patterns).
    REMEDIATION_MAX_AUTO_PER_DAY: int = 6
    REMEDIATION_ACTION_COOLDOWN_SECONDS: int = 1800

    # Game Day
    OPENAI_API_KEY: Optional[str] = None
    # AI Personality Layer Phase C - backend-side free-form vibe parser.
    # Deterministic phrase rules run first; Anthropic is only used for
    # ambiguous requests such as "set something low-key but social".
    ANTHROPIC_API_KEY: Optional[str] = None
    ANTHROPIC_MODEL: str = "claude-3-haiku-20240307"
    ESPN_POLL_INTERVAL: int = 5
    BIG_PLAY_YARD_THRESHOLD: int = 20
    FIELD_GOAL_YARD_THRESHOLD: int = 40
    MOMENTUM_WPA_THRESHOLD: float = 0.15  # |WPA| swing that fires a momentum celebration on non-scoring plays
    SEMANTIC_EVENT_MIN_WIN_PROBABILITY: float = 0.05  # lower bound for game-sensitive semantic reactions
    SEMANTIC_EVENT_MAX_WIN_PROBABILITY: float = 0.95  # upper bound; suppress once the game is effectively won

    @property
    def trusted_lan_ips_set(self) -> frozenset[str]:
        """Parsed view of TRUSTED_LAN_IPS as a frozenset for membership checks."""
        return frozenset(
            ip.strip() for ip in self.TRUSTED_LAN_IPS.split(",") if ip.strip()
        )

    @model_validator(mode="after")
    def weather_coordinates_are_paired(self) -> "Settings":
        if (self.WEATHER_LATITUDE is None) != (self.WEATHER_LONGITUDE is None):
            raise ValueError(
                "WEATHER_LATITUDE and WEATHER_LONGITUDE must be configured together"
            )
        if self.WEATHER_LATITUDE is not None and not -90 <= self.WEATHER_LATITUDE <= 90:
            raise ValueError("WEATHER_LATITUDE must be between -90 and 90")
        if self.WEATHER_LONGITUDE is not None and not -180 <= self.WEATHER_LONGITUDE <= 180:
            raise ValueError("WEATHER_LONGITUDE must be between -180 and 180")
        return self


def read_apple_replay_url() -> str | None:
    """Open the private grant file only after the Replay opt-in check."""
    path = DATA_DIR / "apple_replay_url"
    posix = os.name == "posix"
    max_url_bytes = 256

    def open_posix_grant(filename: str, flags: int) -> int:
        return os.open(filename, flags | os.O_NOFOLLOW | os.O_NONBLOCK)

    try:
        if not posix and (path.is_symlink() or not path.is_file()):
            return None
        with open(path, "rb", buffering=0, opener=open_posix_grant if posix else None) as grant:
            info = os.fstat(grant.fileno())
            if not stat.S_ISREG(info.st_mode):
                return None
            if posix and (info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) & ~0o600):
                return None
            # Bound the read to 256 URL bytes, a possible CRLF and one sentinel.
            read_limit = max_url_bytes + 3
            payload = grant.read(read_limit)
            if len(payload) == read_limit or grant.read(1):
                return None
        ending = b"\r\n" if payload.endswith(b"\r\n") else b"\n"
        url = payload.removesuffix(ending)
        return url.decode("ascii") if len(url) <= max_url_bytes else None
    except (AttributeError, OSError, UnicodeError):
        return None


settings = Settings()
