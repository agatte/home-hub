# HomeHub

HomeHub runs the lights and music in my apartment. When I leave my desk
to watch something on the projector, the path lights can brighten while
I move and dim once I'm on the couch. I can also adjust each lamp from my phone.

The dashboard runs on a kiosk and my phone. I use it to change the
lights, control Sonos and look back through the Journal when an automation
does something unexpected.

## A few things it does

- **At the desk**, two lamps pick up colors from the edges of the screen.
  A gradient lamp brings out highlights, like a fire in Valheim.
- **On Colts game days**, HomeHub follows the game, announces plays and
  celebrates scores with lights and sound. The desk can keep following a
  game or movie while the rest of the room stays in Game Day mode.
- **On the Home screen**, an illustrated view of the bedroom moves between
  the desk and projector as activity changes. The light on the wall comes
  from Hue readings. The view uses rendered artwork.

## Try the lighting controls

The preview uses simulated rooms and lights. It runs without the server,
a Hue bridge or a local configuration file. With Node.js 22 installed, run
these commands from the repository root.

```sh
cd frontend-svelte
npm ci
npm run dev:lighting
```

Open [the preview](http://127.0.0.1:4176) and try changing a lamp's brightness.

## How it runs

A Dell Latitude running Ubuntu hosts the [FastAPI backend](backend/),
a SQLite database and the [SvelteKit dashboard](frontend-svelte/).
The backend decides when to act, sends commands to Hue and Sonos, and
pushes updates to the dashboard over WebSockets.

[Companion apps on Windows](backend/services/pc_agent/) report desktop
activity, screen colors and presence at the desk or bed. The Latitude
covers the living room. The dashboard and basic controls still work when
the desktop is off.

## Run the full app

This setup is specific to my apartment. The full server listens on port
8000 on all interfaces and can control configured devices. Use a trusted
development network and keep real credentials out of test setups.

Start at the repository root with Python 3.13 and Node.js 22. Create a
virtual environment and activate it in your shell.

```sh
python -m venv .venv
```

| Shell | Activate |
| --- | --- |
| PowerShell | `.\.venv\Scripts\Activate.ps1` |
| Bash or zsh | `source .venv/bin/activate` |

If you need local settings, copy [`.env.example`](.env.example) to `.env`
only if that file doesn't already exist. Configure the integrations you use.
Keep credentials and private artwork out of Git.

```sh
python -m pip install -r requirements.txt
cd frontend-svelte
npm ci
npm run build
cd ..
python run.py
```

Open [HomeHub](http://localhost:8000). For frontend work, run `npm run dev`
from `frontend-svelte` in a second terminal. [Vite](http://localhost:3001)
forwards API and WebSocket requests to the backend.

## Checks

Run these from the repository root with the virtual environment active.

```sh
python -m ruff check backend
python -m pytest tests
cd frontend-svelte
npm run check
npm run test:unit
npm run build
```

## Further reading

[How the apartment works](docs/PROJECT_SPEC.md) · [Game Day](docs/GAMEDAY_SPEC.md) · [Documentation](docs/README.md) · [Current work](docs/PROJECT_ADMIN_HUB.md)

HomeHub is a personal project. It has no affiliation with Philips Hue, Sonos,
Apple, ESPN, the Indianapolis Colts or the NFL. This repository has no license file.
