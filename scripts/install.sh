#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
plugin_name="hermes-session-bridge"
plugin_source="$repo_root/.hermes/plugins/$plugin_name"
plugins_dir="${HERMES_PLUGINS_DIR:-$HOME/.hermes/hermes-agent/plugins}"
plugin_target="$plugins_dir/$plugin_name"
extension_dist="$repo_root/apps/extension/dist"

echo "Hermes Session Bridge installer"
echo "repo: $repo_root"

"$repo_root/scripts/check-requirements.sh"

if [[ ! -d "$extension_dist" || ! -f "$extension_dist/manifest.json" ]]; then
  echo "missing: $extension_dist"
  echo "The public package must include the prebuilt unpacked extension."
  exit 1
fi

mkdir -p "$plugins_dir"
rm -rf "$plugin_target"
cp -R "$plugin_source" "$plugin_target"

if [[ ! -f "$repo_root/.env" ]]; then
  cp "$repo_root/.env.example" "$repo_root/.env"
  echo "created: $repo_root/.env"
fi

echo
echo "Installed Hermes plugin at:"
echo "  $plugin_target"
echo
echo "Next steps:"
echo "  1. Enable the plugin in Hermes:"
echo "     hermes plugins enable hermes-session-bridge"
echo "  2. Ask Hermes to run:"
echo "     browser_bridge_setup_wizard"
echo "  3. Load the unpacked extension from:"
echo "     $repo_root/apps/extension/dist"
