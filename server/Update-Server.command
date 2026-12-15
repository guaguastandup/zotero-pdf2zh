#!/bin/sh
exec /bin/sh "$(dirname -- "$0")/Start-Server.command" --upgrade-from-package "$@"
