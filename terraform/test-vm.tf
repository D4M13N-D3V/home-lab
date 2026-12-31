resource "proxmox_download_file" "debian" {
  node_name    = var.test_node
  datastore_id = "local"
  content_type = "import"
  url          = "https://cloud.debian.org/images/cloud/trixie/latest/debian-13-genericcloud-amd64.qcow2"
}

resource "proxmox_virtual_environment_vm" "test" {
  name            = "test-vm"
  node_name       = var.test_node
  stop_on_destroy = true

  cpu {
    cores = 1
    type  = "host"
  }

  memory {
    dedicated = 2048
  }

  disk {
    datastore_id = "local-lvm"
    import_from  = proxmox_download_file.debian.id
    interface    = "scsi0"
    size         = 10
  }

  network_device {
    bridge = "vmbr0"
  }

  serial_device {}

  initialization {
    datastore_id = "local-lvm"

    ip_config {
      ipv4 {
        address = "dhcp"
      }
    }

    user_account {
      username = "damien"
      keys     = [trimspace(file(pathexpand("~/.ssh/homelab_proxmox.pub")))]
    }
  }
}