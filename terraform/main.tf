terraform {
  required_providers {
    proxmox={
        source = "bpg/proxmox",
        version = "~> 0.127.0"
    }
  }
}

provider "proxmox" {
  insecure=true
}

data "proxmox_virtual_environment_nodes" "all" {}

output "node_names" {
    value = data.proxmox_virtual_environment_nodes.all.names
}