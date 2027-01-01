variable "media" {
  description = "Media stack VM, with the node it runs on, its number and its fixed address"
  type = object({
    node    = string
    id      = number
    address = string
  })
}

resource "proxmox_virtual_environment_vm" "media" {
  name            = "media"
  node_name       = var.media.node
  vm_id           = var.media.id
  stop_on_destroy = true

  cpu {
    cores = 6
    type  = "host"
  }

  memory {
    dedicated = 8192
  }

  disk {
    datastore_id = "local-lvm"
    import_from  = proxmox_download_file.debian[var.media.node].id
    interface    = "scsi0"
    size         = 100
    discard      = "on"
  }

  network_device {
    bridge = "vmbr0"
  }

  serial_device {}

  initialization {
    datastore_id = "local-lvm"

    dns {
      servers = [for pihole in var.piholes : pihole.address]
    }

    ip_config {
      ipv4 {
        address = "${var.media.address}/24"
        gateway = var.gateway
      }
    }

    user_account {
      username = "damien"
      keys     = [trimspace(file(pathexpand("~/.ssh/homelab_proxmox.pub")))]
    }
  }

  lifecycle {
    prevent_destroy = true
  }
}
