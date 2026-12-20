#!/usr/bin/env bash
set -euo pipefail
source_dir=$(dirname "$(realpath "${BASH_SOURCE[0]}")")
config="${XDG_CONFIG_HOME:-$HOME/.config}"
id=bsantos.mesh
dest="$config/omarchy/plugins/$id"
mode=""
prepare=0
auto=0
pt=0
[[ ${LC_ALL:-${LC_MESSAGES:-${LANG:-en}}} == pt* ]] && pt=1
say() { if (( pt )); then printf '%s\n' "$1"; else printf '%s\n' "$2"; fi; }
case ${1:-} in
  --startup)
    if command -v python3 >/dev/null; then
      exec python3 -B "$source_dir/mesh.py" status welcome
    fi
    if [[ ! -s "$config/omarchy-mesh-public/network.json" && ! -s "$config/omarchy-mesh/config.json" ]]; then
      printf '%s\n' '{"network":{},"peers":[],"kvm":"missing","welcome":true}'
    else
      printf '%s\n' '"missingTool"'
    fi
    exit ;;
  --auto|--interactive) prepare=1; auto=1; mode=${2:?} ;;
  --prepare) prepare=1; mode=${2:?} ;;
  --lan) mode=lan ;;
  --tailscale) mode=tailscale ;;
  --keep) mode=keep ;;
  "") ;;
  *) echo "Usage: bash install.sh [--lan|--tailscale|--keep]" >&2; exit 2 ;;
esac
if (( prepare )) && [[ -t 0 ]]; then
  trap 'result=$?; if (( result )); then say "Falha. Pressione Enter para fechar." "Failed. Press Enter to close."; read -r || true; fi' EXIT
fi
if ! omarchy-shell shell ping >/dev/null; then
  say "Abra um terminal na sessão do Omarchy." "Open a terminal in your Omarchy session." >&2
  exit 1
fi
if [[ -z $mode ]]; then
  if [[ -s "$config/omarchy-mesh-public/network.json" || ( -x "$HOME/.local/bin/omarchy-mesh" && -s "$HOME/.config/omarchy-mesh/config.json" ) ]]; then
    mode=keep
  else
    local_label=$(say "Rede local  ·  Mesmo Wi-Fi ou cabo, sem conta" "Local network  ·  Same Wi-Fi or Ethernet, no account")
    tail_label=$(say "Tailscale   ·  Redes diferentes, requer login nos dois PCs" "Tailscale      ·  Different networks, sign in on both PCs")
    selected=$(gum choose --header="$(say "Como os computadores se conectam?" "How do the computers connect?")" "$local_label" "$tail_label") || exit 130
    case $selected in
      "$local_label") mode=lan ;;
      "$tail_label") mode=tailscale ;;
      *) exit 130 ;;
    esac
  fi
fi
packages=(python jq lan-mouse kdeconnect kconfig zenity wl-clipboard iputils iproute2 procps-ng inotify-tools dbus openssl syncthing)
case $mode in
  lan|keep) ;;
  tailscale) packages+=(tailscale) ;;
  *) exit 2 ;;
esac
missing=()
for pkg in "${packages[@]}"; do
  pacman -Q -- "$pkg" &>/dev/null || missing+=("$pkg")
done
if [[ ${1:-} == --auto && ( ${#missing[@]} -gt 0 || $mode == tailscale ) ]]; then
  exec omarchy-launch-terminal -e bash "$source_dir/install.sh" --interactive "$mode"
fi
if (( ${#missing[@]} )); then
  say "Instalando dependências" "Installing dependencies"
  printf '  %s\n' "${missing[*]}"
  omarchy pkg add "${missing[@]}"
fi
if [[ $mode == tailscale ]]; then
  if ! systemctl is-active --quiet tailscaled.service; then
    sudo systemctl enable --now tailscaled.service
  fi
  if ! tailscale status --json | jq -e '.BackendState == "Running"' >/dev/null; then
    say "Faça login no Tailscale. Use a mesma rede privada nos dois PCs." "Sign in to the same Tailscale network on both computers."
    sudo tailscale up
  fi
fi
if (( ! prepare )); then
  omarchy plugin validate "$source_dir"
  if [[ -L "$dest" || -d "$dest/.git" ]]; then
    say "Use omarchy plugin update bsantos.mesh para esta instalação." "Use omarchy plugin update bsantos.mesh for this installation." >&2
    exit 1
  fi
  mkdir -p "$config/omarchy/plugins"
  stage=$(mktemp -d "$config/omarchy/.mesh-install.XXXXXXXX")
  trap 'rm -rf -- "$stage"' EXIT
  cp -R "$source_dir"/{Panel.qml,MeshPanel.qml,LayoutEditor.qml,Service.qml,mesh.py,connection.py,pairing.py,reconciliation.py,manifest.json,install.sh,i18n} "$stage/"
  omarchy plugin validate "$stage"
  version=$(jq -r '.version' "$stage/manifest.json")
  grep -Fqx "  readonly property string pluginVersion: \"$version\"" "$stage/Panel.qml" || { echo "Panel version mismatch" >&2; exit 1; }
  if [[ -d "$dest" ]]; then
    if ! diff -qr "$stage" "$dest" >/dev/null; then
      [[ $(jq -r '.id' "$dest/manifest.json") == "$id" ]] || exit 1
      trap - EXIT
      mv --exchange -T "$stage" "$dest"
      echo "Backup $stage"
    fi
  else
    mv -T -- "$stage" "$dest"
    trap - EXIT
  fi
fi
if [[ $mode != keep ]]; then
  runtime="$dest"
  if (( prepare )); then
    runtime="$source_dir"
  fi
  if (( auto )); then
    result=$(python3 -B "$runtime/mesh.py" enroll "$mode")
    case $result in
      '"refresh"'|'"cancel"') ;;
      *) zenity --warning --title="Omarchy Mesh" --text="$(say "Verifique a rede, feche o Lan Mouse e tente de novo nos dois PCs." "Check the network, close Lan Mouse and retry on both PCs.")" || true ;;
    esac
  else
    result=$(python3 -B "$runtime/mesh.py" "$mode")
  fi
  if [[ $result != '"refresh"' ]]; then
    say "Conclua a conexão na aba Telas." "Finish connecting under Screens."
    echo "$result"
  fi
fi
if (( prepare )); then
  omarchy-shell "$id" refresh
  omarchy-shell "$id" open
  exit
fi
open_mesh() {
  for attempt in {1..20}; do
    if [[ $(omarchy-shell "$id" uiVersion 2>/dev/null) == "$version" ]] &&
       omarchy-shell "$id" open 2>/dev/null; then
      return 0
    fi
    sleep 0.3
  done
  return 1
}
omarchy-shell shell rescanPlugins
omarchy plugin enable "$id"
omarchy-shell shell reloadPlugins
if ! open_mesh; then
  say "Reiniciando a interface do Omarchy…" "Restarting the Omarchy shell…"
  omarchy restart shell
  open_mesh || { echo "Mesh $version unavailable" >&2; exit 1; }
fi
previous=io.github.brunovski3.mesh
if [[ -d "$config/omarchy/plugins/$previous" ]]; then
  omarchy plugin disable "$previous"
fi
python3 -B "$dest/mesh.py" announce | grep -qx '"ok"' || say "Falha ao anunciar a versão." "Could not announce release."
say "Mesh $version instalado. Abra pelo ícone na barra." "Mesh $version installed. Open it from the bar."
