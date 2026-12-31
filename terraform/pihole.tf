resource "proxmox_download_file" "debian" {
  for_each     = toset([for vm in var.piholes : vm.node])
  node_name    = each.key
  datastore_id = "local"
  content_type = "import"
  url          = "https://cloud.debian.org/images/cloud/trixie/latest/debian-13-genericcloud-amd64.qcow2"
}

resource "proxmox_virtual_environment_vm" "pihole" {
  for_each = var.piholes

  name            = each.key
  node_name       = each.value.node
  stop_on_destroy = true

  cpu {
    cores = 1
    type  = "host"
  }

  memory {
    dedicated = 1024
  }

  disk {
    datastore_id = "local-lvm"
    import_from  = proxmox_download_file.debian[each.value.node].id
    interface    = "scsi0"
    size         = 10
  }

  network_device {
    bridge = "vmbr0"
  }

  serial_device {}

  initialization {
    datastore_id = "local-lvm"

    dns {
      servers = ["1.1.1.1", "9.9.9.9"]
    }

    ip_config {
      ipv4 {
        address = "${each.value.address}/24"
        gateway = var.gateway
      }
    }

    user_account {
      username = "damien"
      keys     = [trimspace(file(pathexpand("~/.ssh/homelab_proxmox.pub")))]
    }
  }
}