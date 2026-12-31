# home-lab

My entire homelab as infrastructure as code: Terraform to create the virtual
machines and other resources, Ansible to turn them into clusters, and Argo CD
manifests for what runs on them.

> **Status:** starting layout only. There is no working Terraform, playbook
> or manifest yet.

## Layout

| Path | Purpose |
| --- | --- |
| `terraform/` | Virtual machines, networks and storage on Proxmox. |
| `ansible/inventory/` | Which hosts Ansible manages. The real inventory is kept out of git. |
| `ansible/playbooks/` | Playbooks that configure the machines and create the clusters. |
| `ansible/roles/` | Reusable roles used by the playbooks. |
| `argocd/bootstrap/` | Manifests that install Argo CD and point it at this repository. |
| `argocd/apps/` | One folder per application that Argo CD deploys. |

## How it fits together

1. Terraform creates the virtual machines and other resources on the three-node
   Proxmox cluster.
2. Ansible configures the machines and creates the Kubernetes cluster on them.
3. The bootstrap manifests install Argo CD.
4. Argo CD keeps the applications in `argocd/apps/` in sync with `main`.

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
