#!/bin/zsh
set -euo pipefail

LABEL="com.zotero-bilingual-pdf.service"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"

launchctl bootout "gui/$UID/$LABEL" 2>/dev/null || true
rm -f "$PLIST"
echo "Service LaunchAgent removed. The virtual environment and job data were retained."

