#!/usr/bin/env bash
# Uptime Kuma — lightweight self-hosted monitoring
# Runs on port 3002 to avoid conflict with SvelteKit dev (3001)
#
# Usage: cd ~/home-hub/docker/uptime-kuma && bash setup.sh
set -euo pipefail

cd "$(dirname "$0")"
docker compose up -d

echo ""
echo "Uptime Kuma is starting at http://$(hostname -I | awk '{print $1}'):3002"
echo ""
echo "Configure monitors from the container using the Latitude LAN address:"
echo "  1. Home Hub Backend — HTTP http://192.168.86.210:8000/health (60s)"
echo "  2. Pi-hole DNS      — DNS query for example.com via 192.168.86.210:53 (120s)"
echo "     The Pi-hole admin UI is only available on the host loopback."
echo "  3. Add a notification channel (Telegram, Pushover, etc.)"
