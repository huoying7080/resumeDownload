#!/usr/bin/env bash
set -euo pipefail

target="${1:-${HOME}/.agents/skills/hire66-resume-summary}"
skill_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

mkdir -p "$(dirname "$target")"
rsync -a --exclude ".git" --exclude "__pycache__" "$skill_dir/" "$target/"

echo "Installed hire66-resume-summary to: $target"
echo "Install Python dependencies if needed:"
echo "  python3 -m pip install -r \"$target/requirements.txt\""
