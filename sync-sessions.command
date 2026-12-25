#!/bin/bash
# Mirror Claude Code session lists across all signed-in accounts, then restart
# Claude Desktop. Double-click this in Finder -- NOT from inside the app,
# because the restart closes any session running there.
cd "$(dirname "$0")" || exit 1
/usr/bin/python3 ./claude-session-sync.py sync --restart-app
echo
read -n 1 -s -r -p "Press any key to close..."
