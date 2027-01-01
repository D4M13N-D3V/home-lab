#!/bin/bash
# Gets a Mac ready to run this homelab: checks the tools, files and Keychain
# entries it needs, and offers to add what is missing. It asks before every
# change, never prints a secret, and never contacts the servers.
#
#   scripts/setup-mac.sh           check, and offer to fix what is missing
#   scripts/setup-mac.sh --check   only check, change nothing

set -u

repo="$(cd "$(dirname "$0")/.." && pwd)"
fix=true
missing=0

case "${1:-}" in
  "") ;;
  --check) fix=false ;;
  *) sed -n '2,7s/^# \{0,1\}//p' "$0"; exit 2 ;;
esac

ok()   { printf '  ok       %s\n' "$1"; }
note() { printf '  note     %s\n' "$1"; }
bad()  { printf '  MISSING  %s\n' "$1"; missing=$((missing + 1)); }

# Asks a yes/no question. Always "no" with --check.
ask() {
  local answer
  $fix || return 1
  read -r -p "           $1 [y/N] " answer || return 1
  [[ "$answer" == [yY]* ]]
}

if [ "$(uname)" != Darwin ]; then
  echo "This script is for macOS: the secrets live in the Mac's Keychain." >&2
  exit 1
fi

echo "Tools"

have_brew=true
if command -v brew >/dev/null; then
  ok "Homebrew"
else
  have_brew=false
  bad "Homebrew. Install it from https://brew.sh, then run this again"
fi

# tool <command> <Homebrew package>
tool() {
  if command -v "$1" >/dev/null; then
    ok "$1"
  elif $have_brew && ask "$1 is missing. Install $2 with Homebrew?" &&
    brew install "$2" && command -v "$1" >/dev/null; then
    ok "$1 (just installed)"
  else
    bad "$1. Install with: brew install $2"
  fi
}

tool git git
tool terraform hashicorp/tap/terraform
tool ansible-playbook ansible
tool kubectl kubernetes-cli
tool talosctl talosctl

# The full Homebrew "ansible" package includes both of these.
collections="$(ansible-galaxy collection list 2>/dev/null)"
for name in ansible.posix community.postgresql; do
  if grep -q "^$name " <<<"$collections"; then
    ok "Ansible collection $name"
  elif command -v ansible-galaxy >/dev/null && ask "Install the Ansible collection $name?" &&
    ansible-galaxy collection install "$name"; then
    ok "Ansible collection $name (just installed)"
  else
    bad "Ansible collection $name. Install with: ansible-galaxy collection install $name"
  fi
done

echo
echo "SSH key"

if [ -f ~/.ssh/homelab_proxmox ] && [ -f ~/.ssh/homelab_proxmox.pub ]; then
  ok "$HOME/.ssh/homelab_proxmox"
else
  # Not created here: on a replacement Mac you want the old key, not a new one.
  bad "$HOME/.ssh/homelab_proxmox and its .pub file. See \"Requirements\" in docs/runbook.md"
fi

echo
echo "Your private settings"

# settings <file> <example file>
settings() {
  if [ -f "$repo/$1" ]; then
    if grep -qE '192\.0\.2\.|proxmox-node-|your_user' "$repo/$1"; then
      bad "real values in $1. It still has placeholders"
    else
      ok "$1"
    fi
  elif ask "$1 is missing. Create it from the example?" && cp "$repo/$2" "$repo/$1"; then
    bad "real values in $1. Open it and replace the placeholders"
  else
    bad "$1. Copy it from $2 and fill it in"
  fi
}

settings ansible/inventory/hosts.yml ansible/inventory/hosts.example.yml
settings terraform/terraform.tfvars terraform/terraform.example.tfvars

if [ -f "$repo/terraform/terraform.tfstate" ]; then
  ok "terraform/terraform.tfstate"
else
  note "no terraform/terraform.tfstate. Fine for a first build. If the homelab"
  note "already exists, copy that file here before you run Terraform"
fi

echo
echo "Secrets in the Keychain (only whether they exist)"

stored() { security find-generic-password -s "$1" -a "$2" >/dev/null 2>&1; }

# secret <service> <account> <what it is>: one you paste in
secret() {
  if stored "$1" "$2"; then
    ok "$1 / $2"
  elif ask "$3 is missing. Paste it now? It stays hidden" &&
    security add-generic-password -s "$1" -a "$2" -w && stored "$1" "$2"; then
    ok "$1 / $2 (just saved)"
  else
    bad "$1 / $2: $3"
  fi
}

# generated <account> <openssl arguments>: an Infisical secret made at random
generated() {
  local account="$1" answer
  shift
  if stored homelab-infisical "$account"; then
    ok "homelab-infisical / $account"
    return
  fi
  if $fix; then
    echo "           Infisical's $account is missing."
    echo "           If Infisical already exists, paste the old value. A new one would not match it."
    read -r -p "           Type 'new' to generate, 'paste' to enter it, or Enter to skip: " answer || answer=""
    case "$answer" in
      new) security add-generic-password -s homelab-infisical -a "$account" -w "$(openssl rand "$@")" ;;
      paste) security add-generic-password -s homelab-infisical -a "$account" -w ;;
    esac
    if stored homelab-infisical "$account"; then
      ok "homelab-infisical / $account (just saved)"
      if [ "$account" = encryption-key ]; then
        note "save a copy in your password manager too. See step 7 in docs/runbook.md"
      fi
      return
    fi
  fi
  bad "homelab-infisical / $account"
}

secret homelab-proxmox-token terraform "Terraform's Proxmox token (runbook step 2)"
secret homelab-pihole pihole1 "pihole1's web password (runbook step 4)"
secret homelab-pihole pihole2 "pihole2's web password (runbook step 4)"
secret homelab-pihole pihole3 "pihole3's web password (runbook step 4)"
generated encryption-key -base64 32
generated auth-secret -base64 32
generated db-password -hex 24

if stored homelab-tailscale authkey; then
  note "homelab-tailscale / authkey is saved, but these keys expire after a day"
else
  note "no homelab-tailscale / authkey. Only needed when a machine joins (step 9)"
fi

echo
echo "Logins for the cluster"

# login <file>
login() {
  if [ ! -s "$1" ]; then
    note "no $1 yet. Step 5 in docs/runbook.md creates it"
  elif [ "$(stat -f %Lp "$1")" = 600 ]; then
    ok "$1"
  elif ask "$1 can be read by other users. Make it private?" && chmod 600 "$1"; then
    ok "$1 (now private)"
  else
    bad "private permissions on $1. Fix with: chmod 600 $1"
  fi
}

login "$HOME/.kube/homelab"
login "$HOME/.talos/config"

echo
echo "Terminal shortcut"

if grep -qE '^[[:space:]]*(function[[:space:]]+)?homelab[[:space:]]*\(\)' ~/.zshrc 2>/dev/null; then
  ok "the homelab command in ~/.zshrc"
elif ask "Add a 'homelab' command to ~/.zshrc that loads the variables?" &&
  printf '\n# Loads the homelab variables: %s\nhomelab() { source %q; }\n' \
    "docs/runbook.md" "$repo/scripts/env.sh" >>~/.zshrc; then
  ok "the homelab command (open a new terminal, then type: homelab)"
else
  note "no homelab command. You can always run: source scripts/env.sh"
fi

echo
if [ "$missing" -eq 0 ]; then
  echo "Everything is here. Type 'homelab' in a new terminal, or: source scripts/env.sh"
else
  echo "$missing thing(s) still missing. On a first build that is normal: the runbook"
  echo "creates some of them along the way. Run this again any time."
  exit 1
fi
