# HomeHub

HomeHub runs the lights and music in my apartment. When I leave my desk
to watch a movie, the path lights can brighten while I move and dim once
I'm on the couch. I can adjust each lamp from my phone.

I use the same dashboard on my phone and a kiosk to control music, change
scenes and check the Journal when a light comes on unexpectedly.

## A few things it does

- **At the desk**, two lamps pick up colors from the edges of the screen.
  A gradient lamp brings out highlights, like the orange glow of a campfire.
- **On NFL game days**, HomeHub follows my team's game, announces plays and
  celebrates scores with lights and sound. The desk lights can still follow
  a movie or game while the rest of the room stays in Game Day mode.
- **On the Home screen**, an illustrated bedroom follows activity between
  the desk and projector. The glow on the wall reflects the colors and
  brightness reported by the lights.

## Try the lighting controls

The preview uses simulated rooms and lights. It runs without the server,
a lighting bridge or a local configuration file. With Node.js 22 installed, run
these commands from the repository root.

```sh
cd frontend-svelte
npm ci
npm run dev:lighting
```

Open [the preview](http://127.0.0.1:4176) and try changing a lamp's brightness.

## How it runs

An Ubuntu server hosts the [FastAPI backend](backend/),
a SQLite database and the [SvelteKit dashboard](frontend-svelte/).
The backend decides when to act, sends commands to Hue and Sonos, and
pushes updates to the dashboard over WebSockets.

[Companion apps on Windows](backend/services/pc_agent/) report desktop
activity, screen colors and presence. The dashboard and basic controls
still work when the desktop is off.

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

HomeHub is an independent personal project. The companies and sports
organizations mentioned here do not sponsor or endorse it. This repository
has no license file.
