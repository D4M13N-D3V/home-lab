locals {
  cluster_name = "homelab"

  controlplanes = {
    for name, vm in var.talos_nodes : name => vm if vm.role == "controlplane"
  }

  first_controlplane = local.controlplanes[sort(keys(local.controlplanes))[0]].address
}

resource "talos_machine_secrets" "this" {
  talos_version = local.talos_version
}

data "talos_machine_configuration" "this" {
  for_each = toset(["controlplane", "worker"])

  cluster_name     = local.cluster_name
  cluster_endpoint = "https://${var.cluster_vip}:6443"
  machine_type     = each.key
  machine_secrets  = talos_machine_secrets.this.machine_secrets
  talos_version    = local.talos_version
}

resource "talos_machine_configuration_apply" "this" {
  for_each   = var.talos_nodes
  depends_on = [proxmox_virtual_environment_vm.talos]

  node                        = each.value.address
  client_configuration        = talos_machine_secrets.this.client_configuration
  machine_configuration_input = data.talos_machine_configuration.this[each.value.role].machine_configuration

  config_patches = concat(
    [
      yamlencode({
        apiVersion = "v1alpha1"
        kind       = "UnattendedInstallConfig"
        installer = {
          image = data.talos_image_factory_urls.this.urls.installer
        }
        provisioning = {
          diskSelector = {
            match = "disk.dev_path == '/dev/sda'"
          }
        }
      }),
      yamlencode({
        apiVersion = "v1alpha1"
        kind       = "HostnameConfig"
        hostname   = each.key
        auto       = "off"
      }),
      yamlencode({
        apiVersion = "v1alpha1"
        kind       = "KubeNodeConfig"
        labels = {
          "topology.kubernetes.io/zone" = each.value.node
        }
      }),
    ],
    each.value.role == "controlplane" ? [
      yamlencode({
        apiVersion = "v1alpha1"
        kind       = "Layer2VIPConfig"
        name       = var.cluster_vip
        link       = "eth0"
      }),
    ] : [],

    each.value.role == "worker" ? [
      yamlencode({
        apiVersion = "v1alpha1"
        kind       = "UserVolumeConfig"
        name       = "longhorn"
        provisioning = {
          diskSelector = {
            match = "!system_disk && disk.size > 400u * GB"
          }
          minSize = "400GB"
          grow    = true
        }
      }),
    ] : [],
  )
}

resource "talos_machine_bootstrap" "this" {
  depends_on = [talos_machine_configuration_apply.this]

  node                 = local.first_controlplane
  client_configuration = talos_machine_secrets.this.client_configuration
}

resource "talos_cluster_kubeconfig" "this" {
  depends_on = [talos_machine_bootstrap.this]

  node                 = local.first_controlplane
  client_configuration = talos_machine_secrets.this.client_configuration
}

data "talos_client_configuration" "this" {
  cluster_name         = local.cluster_name
  client_configuration = talos_machine_secrets.this.client_configuration
  endpoints            = [for vm in local.controlplanes : vm.address]
  nodes                = [local.first_controlplane]
}

output "kubeconfig" {
  value     = talos_cluster_kubeconfig.this.kubeconfig_raw
  sensitive = true
}

output "talosconfig" {
  value     = data.talos_client_configuration.this.talos_config
  sensitive = true
}