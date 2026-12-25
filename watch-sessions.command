#!/bin/bash
# Keep running in the background: every time Claude Desktop writes a session
# index file, mirror it into the other account folders a few seconds later.
# New conversations then show up for both accounts after the next app restart.
cd "$(dirname "$0")" || exit 1
/usr/bin/python3 ./claude-session-sync.py watch
