#!/bin/sh
# Start Loghi-studio (when it is not running yet) and open it in the browser. Stop it with ./stop_loghi_studio.sh.
cd "$(dirname "$0")" || exit 1
for py in python3 python; do
  if command -v "$py" >/dev/null 2>&1 && "$py" -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" 2>/dev/null; then
    PYTHONIOENCODING=utf-8 exec "$py" launch.py start "$@"
  fi
done
echo "Loghi-studio needs Python 3.10 or newer, and it was not found on this computer: https://www.python.org/downloads/"
exit 1
