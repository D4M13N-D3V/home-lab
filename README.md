# home-lab

My entire homelab as infrastructure as code: Ansible to build the clusters and
other resources, and Argo CD manifests for what runs on them.

> **Status:** starting layout only. There are no working playbooks or manifests yet.

## Layout

| Path | Purpose |
| --- | --- |
| `ansible/inventory/` | Which hosts Ansible manages. The real inventory is kept out of git. |
| `ansible/playbooks/` | Playbooks that create the clusters and other resources. |
| `ansible/roles/` | Reusable roles used by the playbooks. |
| `argocd/bootstrap/` | Manifests that install Argo CD and point it at this repository. |
| `argocd/apps/` | One folder per application that Argo CD deploys. |

## How it fits together

1. Ansible configures the three-node Proxmox cluster and creates the Kubernetes
   cluster and other resources on it.
2. The bootstrap manifests install Argo CD.
3. Argo CD keeps the applications in `argocd/apps/` in sync with `main`.

## Getting started

Create your local inventory from the example, then fill in the real addresses:

```bash
cp ansible/inventory/hosts.example.yml ansible/inventory/hosts.yml
```

Run Ansible from the `ansible/` folder so that it picks up `ansible.cfg`.

## Secrets

This repository is public. Never commit passwords, tokens, private keys,
kubeconfigs or Terraform state. `.gitignore` covers the common file names, but
it cannot catch a secret pasted into an ordinary YAML file, so check
`git diff --staged` before each commit.
