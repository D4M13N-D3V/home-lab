variable "monitor" {
  description = "Monitoring container, with the node it runs on, its number and its fixed address"
  type = object({
    node    = string
    id      = number
    address = string
  })
}

resource "proxmox_download_file" "debian_container_monitor" {
  node_name          = var.monitor.node
  datastore_id       = "local"
  content_type       = "vztmpl"
  url                = proxmox_download_file.debian_container.url
  checksum_algorithm = proxmox_download_file.debian_container.checksum_algorithm
  checksum           = proxmox_download_file.debian_container.checksum
}

resource "proxmox_virtual_environment_container" "monitor" {
  node_name    = var.monitor.node
  vm_id        = var.monitor.id
  unprivileged = true

  operating_system {
    template_file_id = proxmox_download_file.debian_container_monitor.id
    type             = "debian"
  }

  cpu {
    cores = 2
  }

  memory {
    dedicated = 2048
  }

  disk {
    datastore_id = "local-lvm"
    size         = 15
  }

  features {
    nesting = true
  }

  network_interface {
    name   = "eth0"
    bridge = "vmbr0"
  }

  initialization {
    hostname = "monitor"

    dns {
      servers = [for pihole in var.piholes : pihole.address]
    }

    ip_config {
      ipv4 {
        address = "${var.monitor.address}/24"
        gateway = var.gateway
      }
    }

    user_account {
      keys = [trimspace(file(pathexpand("~/.ssh/homelab_proxmox.pub")))]
    }
  }

  # Ansible adds Tailscale's network device, because only root can.
  lifecycle {
    ignore_changes = [device_passthrough]
  }
}
