# The OPNsense firewall. Ansible prepares the server's network ports and the disk image
# first (playbooks/firewall.yml --tags host), and fills in the settings afterwards.
variable "firewall" {
  description = "Firewall VM, with the node it runs on and its number"
  type = object({
    node = string
    id   = number
  })
}

resource "proxmox_virtual_environment_vm" "firewall" {
  name            = "firewall"
  node_name       = var.firewall.node
  vm_id           = var.firewall.id
  stop_on_destroy = true

  # Ansible starts it the first time, with its settings on a virtual CD.
  started = false
  on_boot = true

  cpu {
    cores = 4
    type  = "host"
  }

  memory {
    dedicated = 4096
  }

  operating_system {
    type = "other"
  }

  scsi_hardware = "virtio-scsi-single"
  boot_order    = ["scsi0"] # never from the network, which here is the internet

  disk {
    datastore_id = "local-lvm"
    import_from  = "local:import/OPNsense-26.7.raw"
    interface    = "scsi0"
    size         = 20
    discard      = "on"
  }

  # Port 2: the internet, from the fiber box
  network_device {
    bridge = "vmbr1"
  }

  # Port 3: the router
  network_device {
    bridge = "vmbr2"
  }

  # The home network, only for managing the firewall
  network_device {
    bridge = "vmbr0"
  }

  serial_device {}

  lifecycle {
    prevent_destroy = true

    # started: it's running after the first start, and Terraform shouldn't stop it.
    # startup: Ansible sets it, because only an administrator can.
    # network_device: the firewall-vlan command can change these.
    # import_from: the image only matters when the VM is made.
    ignore_changes = [started, startup, network_device, disk[0].import_from]
  }
}
