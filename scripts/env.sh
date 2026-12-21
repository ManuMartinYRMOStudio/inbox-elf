# Shared environment for the demo (source me). Everything stays inside the project dir.
export DEMO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")/.." && pwd)"
export XDG_CONFIG_HOME="$DEMO_ROOT/.state/xdg-config"
export XDG_STATE_HOME="$DEMO_ROOT/.state/xdg-state"
export XDG_DATA_HOME="$DEMO_ROOT/.state/xdg-data"
export PATH="$DEMO_ROOT/.tools/openshell:$DEMO_ROOT/.tools/bin:$PATH"
export OPENSHELL_GATEWAY=clawmas
export OPENSHELL_GW_PORT=19670
export OC_PROFILE=clawmas
export OC_PORT=19789
export MAILPIT_SMTP_PORT=11025
export MAILPIT_UI_PORT=18025
