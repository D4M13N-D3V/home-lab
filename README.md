# home-lab

My homelab, kept as code. Three Proxmox servers at home run a Kubernetes cluster
and the network services around it, and nearly everything about them is defined
in this repository: Terraform creates the machines, Ansible configures them, and
Argo CD deploys what runs on the cluster.

**Documentation**

- **[Architecture](docs/architecture.md):** how it is laid out and why, with
  diagrams of the network, the cluster, DNS and secrets.
- **[Runbook](docs/runbook.md):** how I build it from empty servers, run it day
  to day, and recover it when something breaks.

## Overview

```mermaid
flowchart LR
    device["Device at home or on Tailscale"]

    subgraph proxmox["Three-server Proxmox cluster"]
        pihole["3 Pi-holes"]
        infisical["Infisical"]

        subgraph k8s["Talos Kubernetes: 3 control planes, 9 workers"]
            traefik["Traefik"]
            apps["Apps"]
            longhorn["Longhorn storage"]
            argocd["Argo CD"]
        end
    end

    github["This repository"]

    device -->|"1. looks up a name"| pihole
    device -->|"2. opens it over HTTPS"| traefik
    traefik --> apps --> longhorn
    github -->|"watched by"| argocd -->|deploys| apps
    infisical -->|secrets| apps
```

## What runs here

| Area | Software | Where |
| --- | --- | --- |
| Virtualisation | [Proxmox VE](https://www.proxmox.com/en/products/proxmox-virtual-environment/overview) 9 | Three servers in one cluster |
| Kubernetes | [Talos Linux](https://www.talos.dev/) | 12 VMs, four on each server |
| Deployment | [Argo CD](https://argo-cd.readthedocs.io/) | Kubernetes |
| Storage | [Longhorn](https://longhorn.io/), two copies on different servers | Kubernetes |
| Load balancing | [MetalLB](https://metallb.io/) | Kubernetes |
| Reverse proxy | [Traefik](https://traefik.io/traefik) | Kubernetes |
| Certificates | [cert-manager](https://cert-manager.io/) with a Let's Encrypt wildcard | Kubernetes |
| DNS and ad blocking | [Pi-hole](https://pi-hole.net/), kept in step by [nebula-sync](https://github.com/lovelaze/nebula-sync) | Three VMs, one on each server |
| DNS records | [ExternalDNS](https://kubernetes-sigs.github.io/external-dns/) | Kubernetes |
| Secrets | [Infisical](https://infisical.com/), delivered by [External Secrets](https://external-secrets.io/) | A container, and Kubernetes |
| Media | [Jellyfin](https://jellyfin.org/) and the apps around it, in [`argocd/apps/media`](argocd/apps/media) | Kubernetes, with the files on a file server |
| Chat | [The Lounge](https://thelounge.chat/), an IRC client that stays connected | Kubernetes |
| AI chat | [openset-llm](https://github.com/opensetlabs/openset-llm), a small model running on the processors | Kubernetes |
| Public access | [Cloudflare Tunnel](https://developers.cloudflare.com/tunnel/) | Kubernetes |
| Remote access | [Tailscale](https://tailscale.com/) | Every machine except the Talos VMs |

No ports are open to the internet. Jellyfin, Seerr, Wizarr, ntfy, The Lounge and Lidify are
public through the tunnel, each with its own login. Everything else lives under
`home.d4m13n.dev`, and those names only resolve on my own network.

## How it is built

1. **Ansible** prepares the three Proxmox servers.
2. **Terraform** creates the virtual machines, turns the Talos ones into a
   Kubernetes cluster and installs Argo CD.
3. **Ansible** configures what runs outside Kubernetes: the Pi-holes, Infisical
   and Tailscale.
4. **Argo CD** deploys everything in `argocd/apps/` and keeps it matching `main`.

After that, changing an app means pushing a commit.

## Repository layout

| Path | Contents |
| --- | --- |
| [`docs/`](docs) | The architecture and the runbook |
| [`terraform/`](terraform) | Virtual machines, the Talos cluster and the Argo CD install |
| [`ansible/`](ansible) | Playbooks and roles for the servers, Pi-holes, Infisical and Tailscale |
| [`argocd/apps/`](argocd/apps) | One folder for each application on the cluster |
| [`scripts/`](scripts) | `setup-mac.sh` checks a Mac for the tools and secrets this needs. `env.sh` loads the environment variables |

## What's next

1. Monitoring and alerts with ntfy, Beszel and Uptime Kuma
2. A SeaweedFS storage server
3. An OPNsense firewall in front of the home network
4. Apps: a blog, a portfolio, Gitea with its own runners, and demos of my projects
5. Prometheus and Grafana

Automatic backups of the cluster are also still missing. The
[architecture page](docs/architecture.md#known-gaps) lists the other gaps.

## Using it yourself

This is built around my own hardware and network, so treat it as a reference
rather than something to run unchanged. The
[runbook](docs/runbook.md#settings-in-the-code) lists what would need changing.
On a Mac, this shows what is missing without changing anything:

```bash
scripts/setup-mac.sh --check
```

## Secrets

No passwords, tokens or private keys belong in this repository. They live in
Infisical, or in my Mac's Keychain for the few that are needed before Infisical
exists. Terraform state holds the cluster's keys, so it stays out of Git too.
