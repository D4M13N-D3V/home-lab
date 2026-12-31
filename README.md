# home-lab

My entire homelab as infrastructure as code: Terraform to create the virtual
machines and the Talos Kubernetes cluster, Ansible to configure the machines
around it, and Argo CD manifests for what runs on it.

> **Status:** starting layout only. There is no working Terraform, playbook
> or manifest yet.

**[Read the plan](docs/plan.md)** for the design, network diagram and open
questions.

## Layout

| Path | Purpose |
| --- | --- |
| `docs/` | The [homelab plan](docs/plan.md). |
| `terraform/` | Virtual machines on Proxmox, and the Talos cluster on them. |
| `ansible/inventory/` | Which hosts Ansible manages. The real inventory is kept out of git. |
| `ansible/playbooks/` | Playbooks that configure the Proxmox hosts and the Pi-holes. |
| `ansible/roles/` | Reusable roles used by the playbooks. |
| `argocd/bootstrap/` | Manifests that install Argo CD and point it at this repository. |
| `argocd/apps/` | One folder per application that Argo CD deploys. |

## How it fits together

1. Ansible configures the three Proxmox hosts.
2. Terraform creates the virtual machines on Proxmox and bootstraps the Talos
   Kubernetes cluster. Talos has no SSH, so Ansible does not manage it.
3. Ansible sets up the two Pi-holes, which run outside Kubernetes.
4. The bootstrap manifests install Argo CD.
5. Argo CD keeps the applications in `argocd/apps/` in sync with `main`.

## Getting started

Create your local inventory from the example, then fill in the real addresses:

```bash
cp ansible/inventory/hosts.example.yml ansible/inventory/hosts.yml
```

Run Ansible from the `ansible/` folder so that it picks up `ansible.cfg`.

## Secrets

This repository is public. Never commit passwords, tokens, private keys,
kubeconfigs, Terraform state or real `.tfvars` files. Terraform state can hold
secrets in plain text, even for values marked sensitive. Do commit
`.terraform.lock.hcl`, which pins provider versions. `.gitignore` covers the common file names, but
it cannot catch a secret pasted into an ordinary YAML file, so check
`git diff --staged` before each commit.
