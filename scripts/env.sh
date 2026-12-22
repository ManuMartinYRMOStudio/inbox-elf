# Shared environment for the demo (source me). Everything stays inside the project dir.
export DEMO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")/.." && pwd)"
export XDG_CONFIG_HOME="$DEMO_ROOT/.state/xdg-config"
export XDG_STATE_HOME="$DEMO_ROOT/.state/xdg-state"
export XDG_DATA_HOME="$DEMO_ROOT/.state/xdg-data"
export PATH="$DEMO_ROOT/.tools/openshell:$DEMO_ROOT/.tools/bin:$PATH"
export OPENSHELL_GATEWAY=clawmas
export OC_PROFILE=clawmas
# Ports: export another value BEFORE ./setup.sh and ./start.sh if one is taken (all of them listen on 127.0.0.1 only).
export OPENSHELL_GW_PORT="${OPENSHELL_GW_PORT:-19670}"
export OC_PORT="${OC_PORT:-19789}"
export MAILPIT_SMTP_PORT="${MAILPIT_SMTP_PORT:-11025}"
export MAILPIT_UI_PORT="${MAILPIT_UI_PORT:-18025}"

# Path of the Docker socket the docker CLI is using (Docker Desktop, Docker Engine, rootless...): DOCKER_HOST or the current context.
docker_sock() {
  local h="${DOCKER_HOST:-$(docker context inspect --format '{{.Endpoints.docker.Host}}' 2>/dev/null)}"
  case "$h" in unix://*) echo "${h#unix://}";; *) echo /var/run/docker.sock;; esac
}
