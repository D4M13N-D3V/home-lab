# Architecture

How my homelab is put together, and why. To build or operate it, see the
[runbook](runbook.md).

The servers are called node 1, node 2 and node 3 here, and I've left their real
names and addresses out of these pages.

- [Design choices](#design-choices)
- [Servers and virtual machines](#servers-and-virtual-machines)
- [Who manages what](#who-manages-what)
- [Kubernetes](#kubernetes)
- [Storage](#storage)
- [Web traffic and certificates](#web-traffic-and-certificates)
- [DNS](#dns)
- [Secrets](#secrets)
- [Remote access](#remote-access)
- [Backups](#backups)
- [Known gaps](#known-gaps)
- [The firewall](#the-firewall)

## Design choices

| Area | Choice | Why |
| --- | --- | --- |
| Hypervisor | Three Proxmox servers in one cluster | One server can fail without taking everything with it |
| Kubernetes | Talos Linux | I've run k3s before. Talos is managed entirely through an API, so the whole cluster fits in Terraform |
| Storage | Longhorn on the servers' own disks | It copies data between servers and needs no separate storage box |
| DNS | Three Pi-holes outside Kubernetes | The house keeps its DNS when the cluster is down |
| Reverse proxy | Traefik, inside the cluster | MetalLB gives it one fixed address, so no second proxy is needed in front |
| Certificates | One Let's Encrypt wildcard, proven through DNS | New apps get trusted HTTPS with no port open to the internet |
| Secrets | Infisical outside Kubernetes, read by External Secrets | The cluster can be rebuilt without needing a secret that was stored inside it |
| Remote access | Tailscale | No open ports, and it doesn't depend on the cluster |
| Deployment | Argo CD watching this repository | What is on `main` is what runs |

## Servers and virtual machines

```mermaid
flowchart TB
    subgraph n1["Node 1"]
        a1["Control plane 1"]
        a2["Workers 1, 2, 3"]
        a3["pihole3"]
    end
    subgraph n2["Node 2"]
        b1["Control plane 2"]
        b2["Workers 4, 5, 6"]
        b3["pihole1 (main)"]
    end
    subgraph n3["Node 3"]
        c1["Control plane 3"]
        c2["Workers 7, 8, 9"]
        c3["pihole2"]
        c4["Infisical"]
        c5["Firewall"]
    end
```

| Machine | Count | Cores | Memory | Disk |
| --- | --- | --- | --- | --- |
| Talos control plane | 3 | 2 | 4 GB | 40 GB |
| Talos worker | 9 | 8 | 32 GB | 40 GB, plus 500 GB for Longhorn |
| Pi-hole | 3 | 1 | 1 GB | 10 GB |
| Infisical (unprivileged container) | 1 | 2 | 4 GB | 20 GB |
| OPNsense firewall | 1 | 4 | 4 GB | 20 GB |

These are upper limits. Node 1 has less memory than its VMs are allowed in total,
so they can't all use their full share at once.

## Who manages what

| Tool | Responsible for |
| --- | --- |
| Ansible | Everything with SSH: the Proxmox servers, the Pi-holes, Infisical and Tailscale |
| Terraform | The VMs and the container, the Talos configuration, and installing Argo CD |
| Argo CD | Everything that runs inside Kubernetes |

Talos has no SSH, shell or package manager. It is configured only through its
API, so Ansible never touches those VMs.

Terraform also gives Argo CD a single `root` application. That one picks up every
`argocd/apps/*/application.yaml`, so adding an app means adding a folder.

## Kubernetes

The cluster has a control plane on each server, so it survives losing any one of
them. Losing two stops it. The three share one address for the Kubernetes API,
which moves to another control plane if its current one goes down.

Each worker carries a `topology.kubernetes.io/zone` label with the name of the
server it runs on. With three workers to a server, that label is how Longhorn and
Traefik know which workers share the same hardware.

## Storage

Longhorn keeps two copies of each volume and only places them in different zones,
which means on different physical servers. A few details make it work on Talos:

- The Talos image is built with the `iscsi-tools` and `util-linux-tools`
  extensions. Every upgrade image needs them too.
- Each worker has a second 500 GB disk, mounted at `/var/mnt/longhorn`.
- The `longhorn-system` namespace allows privileged pods, which Talos blocks by
  default.
- Only one copy is rebuilt at a time on each worker. The data disks and the
  cluster's database share the same physical disks, and heavy writes to one slow
  down the other.

## Web traffic and certificates

```mermaid
flowchart LR
    device["Browser"] -->|HTTPS| lb["Fixed address from MetalLB"]
    lb --> traefik["Traefik"]
    traefik --> argocd["Argo CD"]
    traefik --> other["Apps in the cluster"]
    traefik -->|"outside the cluster"| infisical["Infisical"]
    traefik -->|"outside the cluster"| pihole["pihole1's web page"]
```

MetalLB answers for Traefik's address from one machine in the cluster, and
another takes over if that one fails. Traefik sends plain HTTP to HTTPS and passes each name
to the right place.

cert-manager holds one certificate for `*.home.d4m13n.dev`. It proves that I own
the domain by adding a temporary DNS record at Cloudflare, so Let's Encrypt never
has to reach my network. Traefik uses that certificate by default, which gives
every new app HTTPS with no extra setup.

Infisical and pihole1 run outside the cluster, but their web pages go through
Traefik as well, so they get the same certificate. Infisical's own certificate is
checked on the way. The Pi-hole's is not.

## DNS

```mermaid
flowchart LR
    ingress["An app's Ingress"] --> extdns["ExternalDNS"]
    extdns -->|writes the record| p1["pihole1"]
    p1 -->|nebula-sync| p2["pihole2"]
    p1 -->|nebula-sync| p3["pihole3"]
    devices["Home devices"] -.->|look up names| p1
    devices -.-> p2
    devices -.-> p3
```

pihole1 is the only one that gets changed, by me or by ExternalDNS.
nebula-sync copies it to the other two:

- **Every minute,** it checks whether pihole1's settings changed, and syncs only
  if they did. Each sync restarts DNS on the other two, so syncing every minute
  regardless would keep interrupting them.
- **Every hour,** it runs a full sync, which also covers the blocklists.

ExternalDNS owns every name under `home.d4m13n.dev`. It adds a record when an app
appears and deletes any record there that no app uses, including ones added by
hand.

## Secrets

```mermaid
flowchart LR
    infisical["Infisical"] -->|"only the secrets asked for"| eso["External Secrets"]
    eso -->|creates| secret["Kubernetes Secret"]
    secret --> app["App"]
    eso -.->|"proves which app it is"| infisical
```

Apps name the secret they need in an `ExternalSecret`, and External Secrets
fetches it from Infisical and refreshes it every hour. No password is stored for
this: External Secrets signs in with the short-lived token Kubernetes gives it,
and Infisical asks the cluster whether that token is genuine. That login can only
read.

A few secrets have to exist before Infisical does, such as Terraform's Proxmox
token and Infisical's own encryption key. Those are in my Mac's Keychain, and the
playbooks and scripts read them from there.

## Remote access

Tailscale runs on the three Proxmox servers and the three Pi-holes, outside
Kubernetes, so I can still get in when the cluster is down. Nodes 2 and 3 also
offer the rest of the home network to my other devices, and one takes over if the
other fails.

The advertised route is slightly wider than the home network on purpose. Devices
prefer the more exact route, so at home they connect directly.

## Backups

| What | Backup |
| --- | --- |
| Infisical's database | Every night, to nodes 1 and 2, kept for two weeks |
| The cluster's database (etcd) | By hand |
| Terraform state | None |
| Data in Longhorn | None. Two live copies protect against a failed server, not against deleting something |

Nothing irreplaceable lives on the cluster yet. Automatic, encrypted, off-site
backups come before anything that is.

## Known gaps

- **Backups are incomplete,** as above, and restoring Infisical hasn't been
  tested.
- **There is no monitoring yet,** so I find out about problems by noticing them.
- **Power is a shared weak point.** All three servers once ran from one power
  strip whose breaker tripped under load, which damaged the cluster's database.
  They now use separate outlets, and a UPS is planned.
- **Some devices can bypass the Pi-holes.** The router advertises its own DNS
  servers over IPv6, and its settings only cover IPv4. I plan to turn IPv6 off
  at the firewall.
- **The lab and the home share one network,** so nothing filters traffic between
  them.

## The firewall

An OPNsense VM on node 3, made to sit between the fiber connection and the Google
Fiber router. It is built and tested, but **the cables haven't been moved yet**, so
the connection still goes straight to the router.

It's on node 3 because that server has four network ports and enough memory for all
its VMs at once. Node 1 has the ports but not the memory.

```mermaid
flowchart TD
    fiber["Fiber handoff"]

    subgraph node3["Node 3"]
        p2["Port 2"]
        fw["OPNsense VM"]
        p3["Port 3"]
        p1["Port 1"]
        vms1["Proxmox and the other VMs"]
        p2 --- fw
        fw --- p3
        p1 --- vms1
    end

    router["Google Fiber router"]
    switch["Switch"]
    node1["Node 1"]
    node2["Node 2"]

    fiber --> p2
    p3 -->|"router WAN port"| router
    router -->|"router LAN port"| switch
    switch --- p1
    switch --- node1
    switch --- node2
    wifi["Wi-Fi and home devices"] --- router
```

**Ports 2 and 3 belong to the firewall alone.** Proxmox itself must never have an
address on them, IPv6 included, because that would put the host on the internet
in front of its own firewall. Linux can give a bridge an IPv6 address by itself,
so IPv6 is turned off on those ports and their bridges.

The VM has a third connection, to the home network. It is only for managing the
firewall: its web page, SSH with a key, and ping. Nothing is routed through it, and
the firewall doesn't hand out addresses there.

OPNsense gives the router an address on a small network of its own, and it blocks
everything that comes in from the internet unasked. IPv6 is off. UDP traffic keeps
the port number the router chose, because Tailscale, games and calls often can't
connect directly through two layers of NAT otherwise.

What this layout costs:

- **Node 3 becomes a single point of failure for the internet.** The way back is
  to move the fiber cable to the Google router again. The home network keeps
  working in the meantime.
- **There are two layers of NAT,** so a port forward would have to be set up on
  both the firewall and the router.
- **The firewall sees the whole house as one device,** the router, so it can't
  have rules for individual devices. Using the router only for Wi-Fi would solve
  that.
- **Speed tops out at about 1 Gbit/s,** the limit of the servers' network ports.

The fiber handoff is an Ethernet connection. What isn't known yet is whether the line
needs VLAN 2, as Google Fiber's used to. `firewall-vlan` on node 3 switches that on
or off without internet.
