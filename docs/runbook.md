# Runbook

How I build this homelab from empty Proxmox servers, run it day to day, and
recover it when something breaks. The [architecture page](architecture.md)
explains what the pieces are and why they are there.

> Every step here has been run, but one at a time while the homelab grew. I
> haven't yet rebuilt the whole thing from this page in one go. The Terraform
> resource counts come from a plan against an empty state.

- [Reference](#reference)
- [Requirements](#requirements)
- Building it: [1. Mac](#1-set-up-the-mac),
  [2. Proxmox](#2-prepare-the-proxmox-servers),
  [3. Pi-hole VMs](#3-create-the-pi-hole-vms),
  [4. Pi-hole](#4-install-pi-hole),
  [5. Kubernetes](#5-create-the-kubernetes-cluster),
  [6. Argo CD](#6-install-argo-cd),
  [7. Infisical](#7-set-up-infisical),
  [8. Secrets, certificates and DNS](#8-connect-secrets-certificates-and-dns),
  [9. Tailscale](#9-connect-tailscale),
  [10. Firewall](#10-set-up-the-firewall)
- [Everyday jobs](#everyday-jobs)
- [Backups](#backups)
- [After a power cut](#after-a-power-cut)
- [Troubleshooting](#troubleshooting)

## Reference

### Names and addresses

Addresses starting with `192.0.2.` are placeholders, the same ones as in the
example settings files. Replace them before running a command.

| Machine | Runs on | Placeholder |
| --- | --- | --- |
| Router | | `192.0.2.1` |
| node1, node2, node3 (Proxmox) | | `192.0.2.11` to `.13` |
| pihole1, the main one | node 2 | `192.0.2.21` |
| pihole2 | node 3 | `192.0.2.22` |
| pihole3 | node 1 | `192.0.2.23` |
| infisical1 | node 3 | `192.0.2.31` |
| Shared address of the Kubernetes API | the control planes | `192.0.2.40` |
| talos-cp1, cp2, cp3 | nodes 1, 2, 3 | `192.0.2.41` to `.43` |
| talos-worker1 to 3 | node 1 | `192.0.2.51` to `.53` |
| talos-worker4 to 6 | node 2 | `192.0.2.54` to `.56` |
| talos-worker7 to 9 | node 3 | `192.0.2.57` to `.59` |

### Settings in the code

Most settings are in two private files, `ansible/inventory/hosts.yml` and
`terraform/terraform.tfvars`. These are in the code itself, and need changing for
a different network, domain or set of servers:

| File | Setting |
| --- | --- |
| `argocd/apps/metallb/config/pool.yaml` | Addresses MetalLB may hand out |
| `argocd/apps/traefik/application.yaml` | Traefik's address, which must be in that pool |
| `argocd/apps/cert-manager/config/certificate.yaml` | The domain the certificate covers |
| `argocd/apps/external-dns/application.yaml` | The domain it manages, and pihole1's address |
| `argocd/apps/external-secrets/config/store.yaml` | Infisical's address and certificate, the project and the identity |
| `argocd/apps/infisical/config/proxy.yaml` | Infisical's address, certificate and web name |
| `argocd/apps/pihole/config/proxy.yaml` | pihole1's address and web name |
| `ansible/roles/infisical/defaults/main.yml` | Infisical's web name |
| `ansible/roles/tailscale/defaults/main.yml` | The home network offered over Tailscale |
| `ansible/playbooks/infisical.yml` | Node 3's Proxmox name, and the container's number |
| `terraform/pihole.tf` | The username on the Pi-hole VMs |
| `terraform/argocd.tf` | The GitHub repository Argo CD watches, and its web name |

The repository's address also appears in every `application.yaml` that has a
`config` folder.

## Requirements

- **Three Proxmox VE 9 servers in one cluster**, each with the default `local`
  and `local-lvm` storage and a `vmbr0` bridge.
- **Power from different breakers.** All three servers under load were too much
  for one power strip, and each trip damaged the cluster's database. Steps 5 and
  6 are the heaviest.
- **A Mac on the same network.** The scripts and playbooks read secrets from its
  Keychain.
- **An SSH key** at `~/.ssh/homelab_proxmox` that signs in as `root` on all three
  servers:

  ```bash
  ssh-keygen -t ed25519 -f ~/.ssh/homelab_proxmox
  ```

  ```bash
  ssh-copy-id -i ~/.ssh/homelab_proxmox.pub root@192.0.2.11
  ```

- **A DHCP range that leaves out every fixed address above** and the MetalLB
  pool.
- **A domain on Cloudflare**, for the certificates.

**Replacing only the Mac?** Copy over the SSH key, the Keychain entries,
`terraform/terraform.tfvars` and `terraform/terraform.tfstate`. Terraform knows
what it has built only from the state file, and without it would try to build
everything again. Then do step 1, run `terraform init`, make the cluster logins
again as in [step 5](#5-create-the-kubernetes-cluster), and skip to
[Everyday jobs](#everyday-jobs).

## 1. Set up the Mac

From the top of the repository:

```bash
scripts/setup-mac.sh
```

It checks for Terraform, Ansible, `kubectl`, `talosctl`, the SSH key, the private
settings files and the Keychain entries, and asks before changing anything.
`--check` only looks. On a first build some entries stay missing until the step
that creates them.

The script creates the two private files from their examples:

| File | Contents |
| --- | --- |
| `ansible/inventory/hosts.yml` | The machines Ansible manages and how to sign in to them |
| `terraform/terraform.tfvars` | Which VM goes on which server, and every address |

A machine needs the same address in both. Ansible calls the servers `node1` to
`node3`, while `terraform.tfvars` uses the names Proxmox shows.

Every new terminal needs the environment variables. The script can add a
`homelab` command for that, which does the same as:

```bash
source scripts/env.sh
```

| Variable | Source |
| --- | --- |
| `PROXMOX_VE_ENDPOINT` | node1's address in the inventory |
| `PROXMOX_VE_API_TOKEN` | The Keychain, after step 2 |
| `KUBECONFIG` | `~/.kube/homelab`, made in step 5 |
| `TALOSCONFIG` | `~/.talos/config`, made in step 5 |

## 2. Prepare the Proxmox servers

Ansible runs from the `ansible/` folder, where `ansible.cfg` is. It refuses to
connect to a machine the Mac hasn't trusted, so sign in once to each server and
accept its key:

```bash
ssh -i ~/.ssh/homelab_proxmox root@192.0.2.11
```

Then check that all three answer:

```bash
ansible proxmox -m ping
```

Turn off the paid update source, which fails without a subscription, and let the
`local` storage hold VM images:

```bash
ansible-playbook playbooks/proxmox_node_setup.yml
```

Create the `terraform@pve` user, with only the permissions that building VMs
needs:

```bash
ansible-playbook playbooks/proxmox_teraform_login.yml
```

Create its API token. Proxmox shows the value once:

```bash
ssh -i ~/.ssh/homelab_proxmox root@192.0.2.11 pveum user token add terraform@pve terraform --privsep 0
```

Save the `value` in the Keychain. The command asks for it without showing it:

```bash
security add-generic-password -U -s homelab-proxmox-token -a terraform -w
```

Load the variables again with `homelab`.

## 3. Create the Pi-hole VMs

The Pi-holes come before Kubernetes because the Talos VMs use them for DNS. From
the `terraform/` folder:

```bash
terraform init
```

```bash
terraform apply -target=proxmox_virtual_environment_vm.pihole
```

On empty servers the plan is `6 to add, 0 to change, 0 to destroy`: three disk
images and three VMs. Terraform warns about `-target`, which is expected here.

## 4. Install Pi-hole

Sign in once to each Pi-hole to accept its key:

```bash
ssh -i ~/.ssh/homelab_proxmox your_user@192.0.2.21
```

Save a web password for each one in the Keychain, under `pihole1`, `pihole2` and
`pihole3`. The setup script offers this too. They can't contain commas, because
nebula-sync separates its list with them:

```bash
security add-generic-password -U -s homelab-pihole -a pihole1 -w
```

From the `ansible/` folder:

```bash
ansible-playbook playbooks/pihole.yml
```

"Install Pi-hole" can run for several minutes without output. On a first build
the sync at the end may fail, because the Pi-holes don't have their passwords
yet.

Set those passwords on all three straight away. Until then, anyone on the network
can open the web pages:

```bash
ssh -t -i ~/.ssh/homelab_proxmox your_user@192.0.2.21 sudo pihole setpassword
```

Run the playbook again. It should finish with `failed=0`. Then check that each
one blocks adverts, which shows as `0.0.0.0`:

```bash
dig +short @192.0.2.21 ad.doubleclick.net
```

Finally, set all three as the DNS servers in the router. A public server such as
`8.8.8.8` can't be there as a backup, because devices may use any server on the
list.

**Settings are only ever changed on pihole1.** nebula-sync overwrites the other
two.

## 5. Create the Kubernetes cluster

From the `terraform/` folder:

```bash
terraform apply -target=talos_cluster_kubeconfig.this
```

On empty servers the plan is `31 to add`. It downloads a Talos image with the
tools Longhorn needs, creates the 12 VMs, configures each one, and starts the
cluster on the first control plane. The others then join.

Save the two logins, readable only by you:

```bash
mkdir -p ~/.kube ~/.talos
```

```bash
(umask 077; terraform output -raw kubeconfig > ~/.kube/homelab)
```

```bash
(umask 077; terraform output -raw talosconfig > ~/.talos/config)
```

`kubectl` manages what runs on the cluster, and `talosctl` manages the machines
underneath it.

All 12 nodes should become `Ready` within a few minutes, with the server each one
runs on in the last column:

```bash
kubectl get nodes -L topology.kubernetes.io/zone
```

All nine Longhorn disks should be `ready`:

```bash
talosctl get volumestatus u-longhorn -n 192.0.2.51,192.0.2.52,192.0.2.53,192.0.2.54,192.0.2.55,192.0.2.56,192.0.2.57,192.0.2.58,192.0.2.59
```

> `terraform.tfstate` now holds the keys to the cluster. Git ignores it, and it
> has no other copy unless you make one.

## 6. Install Argo CD

The rest of Terraform needs no `-target`:

```bash
terraform apply
```

After steps 3 and 5 that leaves five things: a check that the cluster is awake,
Argo CD, its `root` application, and the Infisical container with its template.

Argo CD then installs everything in `argocd/apps/`:

```bash
kubectl -n argocd get applications -w
```

**On a first build, not everything turns healthy yet.** Longhorn, MetalLB and
Traefik should. External Secrets, cert-manager and ExternalDNS wait for secrets
from Infisical, which steps 7 and 8 set up.

Longhorn should list nine workers:

```bash
kubectl -n longhorn-system get nodes.longhorn.io
```

Until step 8 is done there is no certificate or DNS name for Argo CD, so reach it
through the cluster, at `http://localhost:8080`:

```bash
kubectl -n argocd port-forward svc/argocd-server 8080:80
```

The user is `admin`. This copies the starting password:

```bash
kubectl -n argocd get secret argocd-initial-admin-secret -o jsonpath='{.data.password}' | base64 -d | pbcopy
```

Change it under **User Info**, check that the new one works, then delete the
original:

```bash
kubectl -n argocd delete secret argocd-initial-admin-secret
```

## 7. Set up Infisical

Infisical needs three startup secrets in the Keychain. `scripts/setup-mac.sh`
generates them when you answer `new`.

> **Only generate them for a brand new Infisical.** The encryption key unlocks
> everything in its database. With a different key, the old secrets can't be
> read, even from a backup.

Keep a copy of the encryption key in a password manager as well:

```bash
security find-generic-password -s homelab-infisical -a encryption-key -w | pbcopy
```

Terraform created the container in step 6. Sign in once to accept its key:

```bash
ssh -i ~/.ssh/homelab_proxmox root@192.0.2.31
```

From the `ansible/` folder:

```bash
ansible-playbook playbooks/infisical.yml
```

This installs Infisical, its database and Caddy for HTTPS, then sets up the
nightly backup to nodes 1 and 2 and makes the first one.

**Create the admin account immediately** at `https://192.0.2.31`. The first person
to open the page becomes the admin. Infisical signs its own certificate at this
address, so the browser shows a warning. Then turn off sign-ups in the **Server
Admin Console**.

## 8. Connect secrets, certificates and DNS

### Add the secrets

In Infisical, create a **Secrets Management** project called `homelab` and add
these to its **Production** environment:

| Name | Value |
| --- | --- |
| `CLOUDFLARE_API_TOKEN` | A [Cloudflare token](https://dash.cloudflare.com/profile/api-tokens) for the domain, with **Zone, DNS, Edit** and **Zone, Zone, Read** |
| `PIHOLE_PASSWORD` | pihole1's web password |
| `CLOUDFLARE_TUNNEL_TOKEN` | The token of a [Cloudflare Tunnel](https://dash.cloudflare.com/?to=/:account/tunnels). Its addresses are listed in [`cloudflared.yaml`](../argocd/apps/cloudflared/config/cloudflared.yaml). |

### Let the cluster sign in

1. In the project, under **Access Control**, then **Machine Identities**, create
   an identity called `kubernetes` with the **Viewer** role.
2. Remove **Universal Auth** from it and add **Kubernetes Auth**:

   | Field | Value |
   | --- | --- |
   | Kubernetes Host | `https://192.0.2.40:6443` |
   | Token Reviewer JWT | Empty |
   | Allowed Service Account Names | `external-secrets` |
   | Allowed Namespaces | `external-secrets` |
   | CA Certificate | The cluster's certificate, copied with the command below |

   ```bash
   kubectl config view --raw -o jsonpath='{.clusters[0].cluster.certificate-authority-data}' | base64 -d | pbcopy
   ```

3. Put these in `argocd/apps/external-secrets/config/store.yaml`:

   | Setting | Value |
   | --- | --- |
   | `identityId` in the Secret | The ID on the identity's page |
   | `projectSlug` | From the project's **Settings**, **General** |
   | `caBundle` | Infisical's own certificate, copied with the command below |

   ```bash
   ssh -i ~/.ssh/homelab_proxmox root@192.0.2.31 cat /var/lib/caddy/.local/share/caddy/pki/authorities/local/root.crt | base64 | pbcopy
   ```

4. Put the same certificate, without the `base64` step, under `ca.crt` in
   `argocd/apps/infisical/config/proxy.yaml`. Traefik uses it to check Infisical.
5. Commit and push.

None of these values is secret. The identity's ID is useless without a token from
the cluster itself. A new Infisical container always has a new certificate, so
steps 3 and 4 apply after every rebuild of it.

### Check it

The store should be `Valid`:

```bash
kubectl get clustersecretstore
```

Both secrets should say `SecretSynced`:

```bash
kubectl get externalsecret -A
```

The certificate should be `True`, usually within a few minutes:

```bash
kubectl -n traefik get certificate
```

External Secrets waits longer after each failure, so it can show an old error
after a fix. This makes it try again:

```bash
kubectl annotate clustersecretstore infisical retry="$(date +%s)" --overwrite
```

ExternalDNS then adds the names to pihole1, and the other two follow within about
a minute:

| Page | Address |
| --- | --- |
| Argo CD | `https://argocd.home.d4m13n.dev` |
| Infisical | `https://infisical.home.d4m13n.dev` |
| pihole1 | `https://pihole.home.d4m13n.dev/admin` |

All the applications should now be `Synced` and `Healthy`. If one gave up while it
was waiting for its secret, press **Sync** on it in Argo CD.

## 9. Connect Tailscale

In Tailscale's [access controls](https://login.tailscale.com/admin/acls/file),
add this inside the outer `{ }`, with the route from
`ansible/roles/tailscale/defaults/main.yml`:

```json
"tagOwners": {
  "tag:homelab": ["autogroup:admin"],
},
"autoApprovers": {
  "routes": {
    "YOUR_ROUTE": ["tag:homelab"],
  },
},
```

Under [Keys](https://login.tailscale.com/admin/settings/keys), generate an auth
key that is **reusable**, expires in one day and has the tag `tag:homelab`. Save
it:

```bash
security add-generic-password -U -s homelab-tailscale -a authkey -w
```

From the `ansible/` folder:

```bash
ansible-playbook playbooks/tailscale.yml
```

To test it, turn off Wi-Fi on a phone, turn on Tailscale and open a Proxmox page
such as `https://192.0.2.11:8006`.

The key is only used when a machine joins, so adding one later needs a new key.

## 10. Set up the firewall

It uses ports 2 and 3 on node 3, which must be free. That server needs about 4 GB of memory to spare. Set `firewall` in
`terraform.tfvars`, and `firewall_id` and `firewall_address` under `node3` in the
inventory.

Make a password for its web page:

```bash
security add-generic-password -s homelab-firewall -a root -w "$(openssl rand -hex 16)"
```

From `ansible/`, prepare the ports and download OPNsense:

```bash
ansible-playbook playbooks/firewall.yml --tags host
```

Create the VM, from `terraform/`:

```bash
terraform apply
```

Then start it for the first time, from `ansible/`. This fills in the settings from
`roles/firewall/templates/config.xml.j2`, and does so only once. Later changes are
made on the firewall's own web page.

```bash
ansible-playbook playbooks/firewall.yml
```

Its web page is at its address on the home network, with the user `root`. Nothing
goes through the firewall until the cables are moved:

1. Turn off the fiber box.
2. Move its cable from the router's WAN port to port 2 on node 3.
3. Connect port 3 on node 3 to the router's WAN port.
4. Turn the fiber box on, wait 2 minutes, then restart the router.

Don't swap ports 2 and 3. If the internet side shows an address from the home network,
they are the wrong way round.

**To undo it,** move the fiber box's cable back to the router's WAN port and restart
both. No settings need changing.

If the firewall's **Internet** interface gets no address, the line may need VLAN 2.
On node 3, run `firewall-vlan internet on`. If that interface is fine but the router
isn't, try `firewall-vlan router on`.

## Everyday jobs

### Change something

| To change | Edit | Then |
| --- | --- | --- |
| A VM, the cluster or Argo CD itself | `terraform/` | `terraform plan`, then `terraform apply` |
| A Proxmox server, Pi-hole or Infisical install | `ansible/` | Run its playbook |
| An app in Kubernetes | `argocd/apps/` | Push to `main` |
| A secret an app uses | Infisical | Nothing. The cluster picks it up within an hour |
| Pi-hole settings | pihole1's web page | Nothing. They sync within about a minute, and blocklists within an hour |

Playbooks are safe to run again, because they only change what doesn't match.

Read every Terraform plan before accepting it. `-/+` means **destroy and
rebuild**, which loses that machine's data. One harmless exception: the Debian
image may be replaced, because its link always points to the latest one. The
Pi-holes no longer use it once they exist.

### Add an app

1. Create `argocd/apps/NAME/application.yaml`. For a Helm chart, Traefik's is a
   good pattern. For plain manifests, use Infisical's, with the manifests in a
   `config` folder.
2. To give it a web page, add an Ingress with the `traefik` class, a name under
   `home.d4m13n.dev` and the annotation
   `traefik.ingress.kubernetes.io/router.entrypoints: websecure`. The DNS record
   and the certificate take care of themselves.
3. If it needs a secret, add it to Infisical and create an `ExternalSecret` like
   `argocd/apps/cert-manager/config/cloudflare-token.yaml`.
4. Push to `main`.

Argo CD checks every few minutes. To make it look now:

```bash
kubectl -n argocd annotate application root argocd.argoproj.io/refresh=normal --overwrite
```

Deleting an app's `application.yaml` stops Argo CD managing it but leaves it
running.

### Add a DNS name by hand

Add it on pihole1, under a name such as `printer.home.arpa`. Don't use these two
endings:

- **`home.d4m13n.dev`:** ExternalDNS deletes any record there that no app uses.
- **`.local`:** Macs look those names up a different way and never ask the
  Pi-hole.

### Turn a server off

Use **Shutdown** in Proxmox, one server at a time. The cluster survives losing one
control plane, but not two.

## Backups

| What | Backed up? | Where |
| --- | --- | --- |
| Infisical's database | Every night around 3:30, kept for two weeks | `/var/backups/infisical` on nodes 1 and 2 |
| Infisical's encryption key | By hand | The Keychain and a password manager |
| `terraform.tfstate` and `terraform.tfvars` | **No** | Only on the Mac |
| The cluster's database (etcd) | **Only with the command below** | The Mac |
| Pi-hole settings made on the web page | No, but all three hold a copy | The Pi-holes |
| Data that apps keep in Longhorn | **No** | Two live copies, which don't help if something is deleted |

Restoring Infisical hasn't been tested. It needs a backup file **and** the
encryption key.

Back up the cluster's database before risky changes. The file contains secrets,
and running this again replaces it:

```bash
(umask 077; talosctl -n 192.0.2.41 etcd snapshot ~/homelab-etcd.snapshot)
```

## After a power cut

A sudden stop can damage the cluster's database (etcd) and the programs the
workers have downloaded. Work in this order, and fix the power first.

**Every `reset` below must include `--system-labels-to-wipe EPHEMERAL`.** That
wipes only a machine's working data. Without it, `reset` erases the whole
machine.

**1. See what's broken:**

```bash
kubectl get nodes
```

```bash
talosctl -n 192.0.2.41,192.0.2.42,192.0.2.43 service etcd
```

If everything is healthy, check `kubectl -n argocd get applications` and stop
here.

### One control plane is damaged

The other two still hold good copies. This example repairs talos-cp1.

Take a backup from a healthy one:

```bash
(umask 077; talosctl -n 192.0.2.42 etcd snapshot ~/homelab-etcd.snapshot)
```

Find the damaged machine's ID, then remove it from the group:

```bash
talosctl -n 192.0.2.42 etcd members
```

```bash
talosctl -n 192.0.2.42 etcd remove-member MEMBER_ID
```

Wipe its working data. It restarts and copies the database from the others:

```bash
talosctl -n 192.0.2.41 reset --system-labels-to-wipe EPHEMERAL --graceful=false --reboot
```

Wait for three members and `HEALTH OK` before touching anything else.

### Two or more are damaged

The cluster is down and needs a backup. `-e` talks straight to one machine,
because the others may not answer.

1. **Turn the workers off**, so they don't all start downloading at once. Use a
   control plane that answers:

   ```bash
   talosctl -e 192.0.2.43 -n 192.0.2.51,192.0.2.52,192.0.2.53,192.0.2.54,192.0.2.55,192.0.2.56,192.0.2.57,192.0.2.58,192.0.2.59 shutdown --force --wait=false
   ```

2. **Save any copy that still looks good**, as an extra:

   ```bash
   mkdir -p ~/homelab-cp3-etcd && chmod 700 ~/homelab-cp3-etcd
   ```

   ```bash
   talosctl -e 192.0.2.43 -n 192.0.2.43 cp /var/lib/etcd/member/snap/db ~/homelab-cp3-etcd
   ```

3. **Check that `~/homelab-etcd.snapshot` exists and isn't empty.** The next step
   erases the copies on the machines:

   ```bash
   ls -lh ~/homelab-etcd.snapshot ~/homelab-cp3-etcd
   ```

4. **Clear all three control planes.** Run this once for each, changing both
   addresses:

   ```bash
   talosctl -e 192.0.2.41 -n 192.0.2.41 reset --system-labels-to-wipe EPHEMERAL --graceful=false --reboot --wait=false
   ```

5. **Wait about 3 minutes**, until the first one says `Preparing`:

   ```bash
   talosctl -e 192.0.2.41 -n 192.0.2.41 service etcd
   ```

6. **Load the backup, on one machine only.** The other two copy it:

   ```bash
   talosctl -e 192.0.2.41 -n 192.0.2.41 bootstrap --recover-from ~/homelab-etcd.snapshot
   ```

   If your only copy is the `db` file from step 2, use that file instead and add
   `--recover-skip-hash-check`. That route hasn't been tried here.

7. When the control planes are `Ready`, start the workers in Proxmox **one server
   at a time** and clean them as below.

### Workers have damaged downloads

The sign is apps that keep crashing after a power cut, even though every node is
`Ready`. Clean one server's workers at a time:

```bash
talosctl -n 192.0.2.51,192.0.2.52,192.0.2.53 reset --system-labels-to-wipe EPHEMERAL --reboot
```

If a worker is `NotReady`, add `--graceful=false` for that one. Wait until all are
`Ready` and the power has held before doing the next server. The 500 GB data disks
aren't touched.

Finish by checking Longhorn and Argo CD, as in
[step 6](#6-install-argo-cd).

## Troubleshooting

| Symptom | Cause | Fix |
| --- | --- | --- |
| `Missing Proxmox VE API Endpoint` | The variables aren't set in this terminal | `homelab` |
| `kubectl` tries `localhost:8080` | Same | `homelab` |
| `Host key verification failed` from Ansible | The Mac hasn't trusted that machine | SSH to it once and accept the key |
| Only one VM appears out of several | They share a name in `terraform.tfvars` | Give each a different name |
| `403 Permission check failed` from Proxmox | Terraform's role lacks that permission | Add it to `tf_privs` in `proxmox_teraform_login.yml` and run that playbook |
| A Pi-hole answers but doesn't block | The first install stopped before the list downloaded | `ansible pihole1 --become -a "pihole -g"` |
| Adverts still appear on one device | The router also hands out its own DNS over IPv6, which skips the Pi-holes | On a Mac: `sudo networksetup -setv6off Wi-Fi`. Undo it with `-setv6automatic` |
| A new name doesn't open straight away | The device remembers that it didn't exist | Wait a few minutes |
| A DNS record added by hand disappears | It is under `home.d4m13n.dev`, which ExternalDNS owns | Use a `home.arpa` name |
| Traefik answers 404 | No app has claimed that name | `kubectl get ingress -A` shows the names it knows |
| A browser refuses a page and offers no way past the warning | `.dev` names only open with a trusted certificate | Check `kubectl -n traefik get certificate` |
| `InvalidProviderConfig` on the secret store | The identity lacks the **Viewer** role, or `token-review.yaml` isn't applied | Fix it, then retry as in [step 8](#check-it) |
| Argo CD's web page is down | Traefik, DNS or the certificate | `kubectl -n argocd port-forward svc/argocd-server 8080:80`, then open `http://localhost:8080` |
| Infisical's or pihole1's web name is down | They go through the cluster | Open them by address: `https://192.0.2.31` or `http://192.0.2.21/admin` |
