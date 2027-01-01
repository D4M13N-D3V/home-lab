variable "file_server" {
  description = "File server, with the node it runs on, its number and its fixed address"
  type = object({
    node    = string
    id      = number
    address = string
  })
}

variable "file_server_size" {
  description = "Space for files, in GB"
  type        = number
  default     = 2000
}

resource "proxmox_virtual_environment_vm" "files" {
  name            = "files"
  node_name       = var.file_server.node
  vm_id           = var.file_server.id
  stop_on_destroy = true

  cpu {
    cores = 2
    type  = "host"
  }

  memory {
    dedicated = 4096
  }

  disk {
    datastore_id = "local-lvm"
    import_from  = proxmox_download_file.debian[var.file_server.node].id
    interface    = "scsi0"
    size         = 10
  }

  disk {
    datastore_id = "local-lvm"
    interface    = "scsi1"
    size         = var.file_server_size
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
        address = "${var.file_server.address}/24"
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
