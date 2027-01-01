provider "helm" {
  kubernetes = {
    host                   = talos_cluster_kubeconfig.this.kubernetes_client_configuration.host
    client_certificate     = base64decode(talos_cluster_kubeconfig.this.kubernetes_client_configuration.client_certificate)
    client_key             = base64decode(talos_cluster_kubeconfig.this.kubernetes_client_configuration.client_key)
    cluster_ca_certificate = base64decode(talos_cluster_kubeconfig.this.kubernetes_client_configuration.ca_certificate)
  }
}

resource "terraform_data" "cluster_ready" {
  triggers_replace = talos_machine_bootstrap.this.id

  provisioner "local-exec" {
    command = "curl -sk --fail --retry 60 --retry-delay 5 --retry-all-errors --max-time 5 https://${var.cluster_vip}:6443/readyz"
  }
}

resource "helm_release" "argocd" {
  depends_on = [terraform_data.cluster_ready]

  name             = "argocd"
  namespace        = "argocd"
  create_namespace = true
  repository       = "https://argoproj.github.io/argo-helm"
  chart            = "argo-cd"
  version          = "10.21.2"
  timeout          = 600
  values = [yamlencode({
    global = {
      domain = "argocd.home.d4m13n.dev"
    }
    configs = {
      params = {
        "server.insecure" = true
      }
    }
    server = {
      ingress = {
        enabled          = true
        ingressClassName = "traefik"
        annotations = {
          "traefik.ingress.kubernetes.io/router.entrypoints" = "websecure"
        }
      }
    }
  })]
}

resource "helm_release" "argocd_root" {
  depends_on = [helm_release.argocd]

  name       = "argocd-root"
  namespace  = "argocd"
  repository = "https://argoproj.github.io/argo-helm"
  chart      = "argocd-apps"
  version    = "2.0.10"

  values = [yamlencode({
    applications = {
      root = {
        project = "default"
        source = {
          repoURL        = "https://github.com/D4M13N-D3V/home-lab.git"
          targetRevision = "main"
          path           = "argocd/apps"
          directory = {
            recurse = true
            include = "*/application.yaml"
          }
        }
        destination = {
          server    = "https://kubernetes.default.svc"
          namespace = "argocd"
        }
        syncPolicy = {
          automated = {
            prune    = true
            selfHeal = true
          }
        }
      }
    }
  })]
}