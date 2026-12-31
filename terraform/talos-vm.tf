locals {
  talos_version = "v1.14.9"

  talos_sizes = {
    controlplane = { cores = 2, memory = 4096 }
    worker       = { cores = 8, memory = 32768 }
  }
}

resource "talos_image_factory_schematic" "this" {
  schematic = yamlencode({
    customization = {
      systemExtensions = {
        officialExtensions = [
          "siderolabs/iscsi-tools",
          "siderolabs/util-linux-tools",
        ]
      }
    }
  })
}

data "talos_image_factory_urls" "this" {
  talos_version     = local.talos_version
  schematic_id      = talos_image_factory_schematic.this.id
  platform          = "nocloud"
  disk_image_format = "qcow2"
}

resource "proxmox_download_file" "talos" {
  for_each = toset([for vm in var.talos_nodes : vm.node])

  node_name    = each.key
  datastore_id = "local"
  content_type = "import"
  file_name    = "talos-${local.talos_version}.qcow2"
  url          = data.talos_image_factory_urls.this.urls.disk_image
}

resource "proxmox_virtual_environment_vm" "talos" {
  for_each = var.talos_nodes

  name            = each.key
  node_name       = each.value.node
  stop_on_destroy = true

  cpu {
    cores = local.talos_sizes[each.value.role].cores
    type  = "host"
  }

  memory {
    dedicated = local.talos_sizes[each.value.role].memory
  }

  disk {
    datastore_id = "local-lvm"
    import_from  = proxmox_download_file.talos[each.value.node].id
    interface    = "scsi0"
    size         = 40
  }

  dynamic "disk" {
    for_each = each.value.role == "worker" ? [1] : []

    content {
      datastore_id = "local-lvm"
      interface    = "scsi1"
      size         = 500
    }
  }

  network_device {
    bridge = "vmbr0"
  }

  initialization {
    datastore_id = "local-lvm"

    dns {
      servers = [for vm in var.piholes : vm.address]
    }

    ip_config {
      ipv4 {
        address = "${each.value.address}/24"
        gateway = var.gateway
      }
    }
  }
}