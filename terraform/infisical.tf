variable "infisical" {
  description = "Infisical container, with the node it runs on, its number and its fixed address"
  type = object({
    node    = string
    id      = number
    address = string
  })
}

resource "proxmox_download_file" "debian_container" {
  node_name          = var.infisical.node
  datastore_id       = "local"
  content_type       = "vztmpl"
  url                = "http://download.proxmox.com/images/system/debian-13-standard_13.6-1_amd64.tar.zst"
  checksum_algorithm = "sha512"
  checksum           = "4c0c27ca6ceab5ef0b84db57825a00f26157ef1854bafe97297813e1cbe8ecb8cc9c453cab6b3b0efe1ba193a50c47ece1e41d950e411b8730b835b71e9e754b"
}

resource "proxmox_virtual_environment_container" "infisical" {
  node_name    = var.infisical.node
  vm_id        = var.infisical.id
  unprivileged = true

  operating_system {
    template_file_id = proxmox_download_file.debian_container.id
    type             = "debian"
  }

  cpu {
    cores = 2
  }

  memory {
    dedicated = 4096
  }

  disk {
    datastore_id = "local-lvm"
    size         = 20
  }

  features {
    nesting = true
  }

  network_interface {
    name   = "eth0"
    bridge = "vmbr0"
  }

  initialization {
    hostname = "infisical"

    dns {
      servers = ["1.1.1.1", "9.9.9.9"]
    }

    ip_config {
      ipv4 {
        address = "${var.infisical.address}/24"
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
