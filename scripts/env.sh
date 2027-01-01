# shellcheck shell=bash
# Sets the environment variables Terraform, kubectl and talosctl need.
# Load it into your terminal; running it as a normal script does nothing useful:
#
#   source scripts/env.sh
#
# No secret or address is written here. The address comes from your Ansible
# inventory and the token from the Mac's Keychain.

_homelab_env() {
  local repo inventory address token
  repo="$1"
  inventory="$repo/ansible/inventory/hosts.yml"

  export KUBECONFIG="$HOME/.kube/homelab"
  export TALOSCONFIG="$HOME/.talos/config"

  if [ ! -f "$inventory" ]; then
    echo "homelab: $inventory is missing. Run scripts/setup-mac.sh." >&2
    return 1
  fi

  address="$(ansible-inventory -i "$inventory" --host node1 2>/dev/null |
    sed -n 's/.*"ansible_host": "\([^"]*\)".*/\1/p')"
  if [ -z "$address" ]; then
    echo "homelab: could not read node1's address from $inventory." >&2
    return 1
  fi

  if ! token="$(security find-generic-password -s homelab-proxmox-token -a terraform -w 2>/dev/null)"; then
    echo "homelab: the Proxmox token is not in the Keychain. See docs/runbook.md, step 2." >&2
    return 1
  fi

  export PROXMOX_VE_ENDPOINT="https://$address:8006/"
  export PROXMOX_VE_API_TOKEN="terraform@pve!terraform=$token"
  echo "homelab: Terraform, kubectl and talosctl are ready in this terminal."
}

# The first form finds this file in bash, the second in zsh.
# shellcheck disable=SC2296
_homelab_env "$(cd "$(dirname "${BASH_SOURCE[0]:-${(%):-%x}}")/.." && pwd)"
