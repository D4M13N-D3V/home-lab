# Copy to terraform.tfvars, which git ignores, and replace the placeholder values.
# "node" is the server's name as Proxmox shows it, not node1 from the Ansible inventory.

gateway     = "192.0.2.1"
cluster_vip = "192.0.2.40"

# The order of servers matches the real setup: pihole1 on node 2, pihole2 on
# node 3 and pihole3 on node 1.
piholes = {
  pihole1 = { node = "proxmox-node-2", address = "192.0.2.21" }
  pihole2 = { node = "proxmox-node-3", address = "192.0.2.22" }
  pihole3 = { node = "proxmox-node-1", address = "192.0.2.23" }
}

# Keep id 120 and node 3, or change ansible/playbooks/infisical.yml to match.
infisical = { node = "proxmox-node-3", id = 120, address = "192.0.2.31" }

# Every name must be different. Two entries with the same name silently become one.
talos_nodes = {
  talos-cp1     = { node = "proxmox-node-1", address = "192.0.2.41", role = "controlplane" }
  talos-worker1 = { node = "proxmox-node-1", address = "192.0.2.51", role = "worker" }
  talos-worker2 = { node = "proxmox-node-1", address = "192.0.2.52", role = "worker" }
  talos-worker3 = { node = "proxmox-node-1", address = "192.0.2.53", role = "worker" }

  talos-cp2     = { node = "proxmox-node-2", address = "192.0.2.42", role = "controlplane" }
  talos-worker4 = { node = "proxmox-node-2", address = "192.0.2.54", role = "worker" }
  talos-worker5 = { node = "proxmox-node-2", address = "192.0.2.55", role = "worker" }
  talos-worker6 = { node = "proxmox-node-2", address = "192.0.2.56", role = "worker" }

  talos-cp3     = { node = "proxmox-node-3", address = "192.0.2.43", role = "controlplane" }
  talos-worker7 = { node = "proxmox-node-3", address = "192.0.2.57", role = "worker" }
  talos-worker8 = { node = "proxmox-node-3", address = "192.0.2.58", role = "worker" }
  talos-worker9 = { node = "proxmox-node-3", address = "192.0.2.59", role = "worker" }
}

monitor     = { node = "proxmox-node-2", id = 121, address = "192.0.2.32" }
file_server = { node = "proxmox-node-2", id = 122, address = "192.0.2.33" }
media       = { node = "proxmox-node-2", id = 123, address = "192.0.2.34" }
