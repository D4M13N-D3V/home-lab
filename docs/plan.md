# Homelab plan

> **Status:** design only, written 30 December 2026. Nothing described here is
> built yet.

Items marked **(proposed)** are suggestions that have not been agreed. The rest
is decided, apart from the [open questions](#open-questions).

This repository is public, so the nodes are called node 1, node 2 and node 3,
and no real addresses appear here. Node 1 is the one that runs the firewall.

## Decisions

| Area | Choice |
| --- | --- |
| Hypervisor | The existing three-node Proxmox cluster |
| Kubernetes | Talos Linux VMs on all three nodes |
| VM layout | One control plane VM and one worker VM per node **(proposed)** |
| Storage | Longhorn on the nodes' own disks, with no separate storage server |
| Firewall | A VM on node 1, in front of the Google Fiber router, running OPNsense |
| DNS | Two Pi-holes outside Kubernetes, behind the firewall, on nodes 2 and 3 |
| Load balancer | One fixed address for the cluster, using MetalLB **(proposed)** |
| Reverse proxy | Traefik, inside the cluster only |
| Certificates and DNS records | cert-manager and ExternalDNS |
| Remote access | Tailscale |
| Monitoring | Prometheus and Grafana |
| Secrets | A secrets manager: Infisical with External Secrets **(proposed)** |
| Backups | None for now. See [Backups](#backups) |
| Power | A UPS is being acquired |

## Network

This is the wiring once the firewall is running:

```mermaid
flowchart TD
    fiber["Fiber handoff"]

    subgraph node1["Node 1 (Proxmox)"]
        p2["Port 2"]
        fw["Firewall VM"]
        p3["Port 3"]
        p1["Port 1"]
        vms1["Proxmox host and lab VMs"]
        p2 --- fw
        fw --- p3
        p1 --- vms1
    end

    router["Google Fiber router"]
    switch["Basic switch, no VLANs"]
    node2["Node 2 (Proxmox)"]
    node3["Node 3 (Proxmox)"]

    fiber --> p2
    p3 -->|"router WAN port"| router
    router -->|"router LAN port"| switch
    switch --- p1
    switch --- node2
    switch --- node3
    wifi["Wi-Fi and home devices"] --- router
```

1. Fiber handoff to node 1, port 2.
2. Node 1, port 3 to the Google router's WAN port.
3. Google router LAN port to the switch.
4. Switch to node 1, port 1, and to nodes 2 and 3.

Everything in the house, Wi-Fi included, reaches the internet through the
firewall.

**Until the firewall works, the handoff stays in the Google router** and
steps 1 and 2 are not wired.

### Bridges on node 1

| Port | Bridge used by | Address on the Proxmox host |
| --- | --- | --- |
| Port 1 | Proxmox host and lab VMs | Yes, the normal management address |
| Port 2 (internet) | Firewall VM only | None, IPv4 or IPv6 |
| Port 3 (to the router) | Firewall VM only | None, IPv4 or IPv6 |

An address on the port 2 bridge would put Proxmox itself on the internet, in
front of the firewall. Setting the bridge to `inet manual` only covers IPv4.
Linux can still give the bridge an IPv6 address by itself, so IPv6 also has to
be disabled on the host for ports 2 and 3 and their bridges. Check with
`ip address` before connecting the handoff.

### What this layout means

- **Node 1 is a single point of failure for the internet.** If node 1 or the
  firewall VM is down, including for updates, the whole house is offline.
  The fallback is to move the handoff cable back to the Google router's WAN
  port. The home network keeps working locally, so Proxmox stays reachable
  to fix the problem.
- **There is double NAT.** The Google router stays the home gateway, behind
  the firewall. Any port forward has to be set up on both.
- **The firewall sees one device.** All traffic appears to come from the
  Google router, so there can be no per-device firewall rules. The Pi-holes can
  still tell devices apart if the router's DHCP hands out their addresses
  directly.
- **The lab is not separated from the home.** Both share one network behind the
  Google router, so the firewall does not filter traffic between them.
- **The two routed networks need different address ranges:** one between the
  firewall and the Google router, and one behind the Google router.
- **Speed tops out at about 1 Gbit/s,** because the nodes' ports are gigabit. A
  faster internet plan would be limited by the firewall.

GFiber [supports connecting your own router](https://gfiber.com/support/en/answer/1816/)
straight to the Ethernet port on a Fiber Jack, but does not help configure it.

## Kubernetes

```mermaid
flowchart LR
    client["Home or Tailscale device"]

    subgraph dns["Outside Kubernetes"]
        pihole["Two Pi-holes"]
    end

    subgraph cluster["Talos cluster across nodes 1 to 3"]
        lb["MetalLB address (proposed)"]
        traefik["Traefik"]
        apps["Apps, Grafana, Infisical"]
        longhorn["Longhorn volumes"]
        extdns["ExternalDNS"]
        lb --> traefik --> apps --> longhorn
    end

    client -->|"1. look up name"| pihole
    client -->|"2. open app"| lb
    extdns -->|"writes records"| pihole
```

### Talos VMs

Three control plane VMs on separate nodes keep the cluster running if one node
fails. Two failures stop it.

- Starting sizes **(proposed)**: at least 2 cores and 4 GB for control planes,
  and 4 cores and 8 GB for workers, as in the
  [Talos guide for Proxmox](https://docs.siderolabs.com/talos/v1.13/platform-specific-installations/virtualized-platforms/proxmox).
- Set the VM's CPU type to `host` and turn memory ballooning off. Talos
  [needs an x86-64-v2 CPU](https://docs.siderolabs.com/talos/v1.13/getting-started/system-requirements)
  and stops at boot without one. All three nodes meet that level, but not v3,
  so software built for newer CPUs will not run.

### Longhorn on Talos

Longhorn needs more than a default Talos install
([Longhorn's guide](https://longhorn.io/docs/latest/advanced-resources/os-distro-specific/talos-linux-support/),
[Talos's guide](https://docs.siderolabs.com/kubernetes-guides/csi/longhorn)):

- **System extensions:** `siderolabs/iscsi-tools` and
  `siderolabs/util-linux-tools`. Talos has no package manager, so they go into
  the Talos image, and every later upgrade image must include them too.
- **A data volume:** give each worker VM a second virtual disk and mount it with
  a Talos `UserVolumeConfig` named `longhorn`, which appears at
  `/var/mnt/longhorn`. The guides' examples select an NVMe disk, so the selector
  must be changed to match the virtual disk.
- **A kubelet mount:** Longhorn's guide adds `/var/mnt/longhorn` under
  `machine.kubelet.extraMounts` with `bind`, `rshared` and `rw`.
- **The data path:** set Longhorn's `defaultDataPath` to `/var/mnt/longhorn`.
  Its default is `/var/lib/longhorn`.
- **Permissions:** label the `longhorn-system` namespace to allow privileged
  pods, which Talos blocks by default.

Use the V1 data engine **(proposed)**. V2 also needs huge pages and extra kernel
modules.

With one worker per node, Longhorn can keep each copy of a volume on a
different physical machine. Three copies use three times the space. Every write
crosses the gigabit network, so expect modest write speeds.

### Traffic into the cluster

No second reverse proxy is needed outside Kubernetes. MetalLB gives Traefik one
fixed address. In [layer 2 mode](https://metallb.io/concepts/layer2/) one node
answers for that address, and another takes over if it fails. The address must
sit outside the Google router's DHCP range.

Traefik can also forward to things outside the cluster, such as the Pi-hole
admin pages.

### DNS and certificates

- Run one Pi-hole on node 2 and one on node 3, so that DNS does not depend on
  the firewall's node. The Google router's DHCP hands out both addresses.
- Leave OPNsense's own DNS blocklists off. It sees every lookup as coming from
  the Google router, so it could not tell devices apart.
- ExternalDNS writes app names into Pi-hole and
  [needs Pi-hole 6 or newer](https://github.com/kubernetes-sigs/external-dns/blob/master/docs/tutorials/pihole.md).
  Its Pi-hole settings take a single server, so run one ExternalDNS per Pi-hole
  **(proposed)**. Use the `upsert-only` policy so that it does not delete
  records added by hand.
- cert-manager can prove ownership of a domain through DNS records, which
  avoids opening any port to the internet. That needs a domain at a DNS provider
  cert-manager supports.

### Secrets

Infisical would hold the secrets, and External Secrets would copy them to the
apps that need them. Infisical's own startup secrets and the login External
Secrets uses cannot come from Infisical. Keep them in a password manager or
encrypt them with SOPS, never in plain text here.

## Who does what

Talos has no SSH, shell or package manager, and is configured only through its
API. Ansible therefore has nothing to do on those VMs.

| Tool | Responsible for |
| --- | --- |
| Terraform | Creating the VMs, then configuring and bootstrapping Talos with the [Talos provider](https://registry.terraform.io/providers/siderolabs/talos/latest/docs) **(proposed)** |
| Ansible | The Proxmox hosts, including node 1's bridges, and the Pi-holes |
| Argo CD | Everything that runs inside Kubernetes |

If Terraform bootstraps Talos, its state will contain the cluster's private
keys. The state must stay out of this repository and be stored somewhere
protected.

## Backups

There are none for now, which is fine while everything here can be rebuilt.
Longhorn's copies protect against a failed node, not against deleted or
corrupted data.

Before anything important is stored here, set up small encrypted backups to
Google Drive **(proposed)**. Include the Terraform state and the startup
secrets.

## Build order

This order is **proposed**. The firewall comes last because it is the only step
that can take the house offline.

1. Reboot each Proxmox node and confirm its VM storage comes back by itself.
2. Set up the two Pi-holes, then have the Google router hand out their
   addresses.
3. Create the Talos VMs and bootstrap the cluster.
4. Install Argo CD, then MetalLB, Longhorn and Traefik.
5. Add the secrets manager, cert-manager and ExternalDNS.
6. Add Prometheus, Grafana and Tailscale.
7. Test the loss of one node.
8. Build the firewall VM and its bridges, and check that the host has no
   address on ports 2 and 3.
9. Move the handoff to node 1, then practise the fallback once.

Set up backups before storing important data. Connect the UPS when it arrives.

## Open questions

- [ ] **Is the fiber handoff an Ethernet cable from a Fiber Jack?** The firewall
      layout depends on it. If a thin fiber line goes straight into the
      Google router, this layout will not work.
- [ ] Are the **(proposed)** items accepted?
- [ ] Which domain and DNS provider will certificates use?
- [ ] Where will the Terraform state be stored?
- [ ] Where will Tailscale run? Running it outside Kubernetes would keep remote
      access working when the cluster is down.
