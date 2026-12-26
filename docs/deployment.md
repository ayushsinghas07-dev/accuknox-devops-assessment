# Deployment Guide

## 1. Local Docker Build and Run

```powershell
# Build from the project root
docker build -t wisecow:local .\wisecow

# Run the container (non-root UID 10001, port 4499)
docker run -d --name wisecow -p 4499:4499 wisecow:local

# Verify output and logs
curl.exe -i http://127.0.0.1:4499/
docker logs wisecow

# Stop and remove
docker rm -f wisecow
```

Notes on the Dockerfile (`wisecow/Dockerfile`):

- Base image: `debian:bookworm-slim` (provides `fortune-mod`, `fortunes-min`, `cowsay`, and `netcat-openbsd`).
- `fortunes-min` is explicitly installed because `--no-install-recommends` otherwise omits fortune data files, causing `fortune` to output nothing and `cowsay` to block on stdin.
- `netcat-openbsd` is required because `wisecow.sh` invokes `nc -lN`, which is unsupported by BusyBox `nc` and `netcat-traditional`.
- `PATH` includes `/usr/games` where Debian installs `fortune` and `cowsay`.
- Runs as non-root user `wisecow` (`10001:10001`) with `/app` owned by that user so `mkfifo response` succeeds.
- Normalizes CRLF line endings during build in case the repository is checked out on Windows.

## 2. Kubernetes Deployment (Local `kind` Cluster)

Prerequisites:

- Running Kubernetes cluster (`kind`, `minikube`, or Docker Desktop Kubernetes).
- `ingress-nginx` controller installed (`IngressClass` named `nginx`).
- `openssl` (on Windows, Git for Windows includes `C:\Program Files\Git\usr\bin\openssl.exe`).

```powershell
# 1. Load local image into kind (skip if pulling from Docker Hub)
kind load docker-image wisecow:local --name kind-platform

# 2. Create namespace
kubectl apply -f wisecow\k8s\namespace.yaml

# 3. Generate a local self-signed SAN certificate outside the repository
$tlsDir = Join-Path $env:TEMP "wisecow-tls"
New-Item -ItemType Directory -Force -Path $tlsDir | Out-Null
& "C:\Program Files\Git\usr\bin\openssl.exe" req -x509 -nodes -days 365 -newkey rsa:2048 `
  -keyout "$tlsDir\tls.key" `
  -out "$tlsDir\tls.crt" `
  -subj "/CN=wisecow.local/O=Wisecow Local Dev" `
  -addext "subjectAltName=DNS:wisecow.local"

# 4. Create the TLS secret in Kubernetes
kubectl create secret tls wisecow-tls -n wisecow `
  --key="$tlsDir\tls.key" `
  --cert="$tlsDir\tls.crt" `
  --dry-run=client -o yaml | kubectl apply -f -

# 5. Apply Service, Ingress, and Deployment
kubectl apply -f wisecow\k8s\service.yaml
kubectl apply -f wisecow\k8s\ingress.yaml
kubectl apply -f wisecow\k8s\deployment.yaml

# 6. Point the deployment at the locally loaded image (for local testing only)
kubectl set image deployment/wisecow wisecow=wisecow:local -n wisecow
kubectl rollout status deployment/wisecow -n wisecow --timeout=120s
```

### Verify Access

```powershell
# Check resources
kubectl get pods,svc,ingress,secret -n wisecow

# Direct Service test
kubectl port-forward -n wisecow svc/wisecow 18080:80
# In another shell:
curl.exe -i http://127.0.0.1:18080/

# Ingress HTTPS test with strict certificate verification
kubectl port-forward -n ingress-nginx svc/ingress-nginx-controller 18443:443
# In another shell:
curl.exe -i --cacert "$tlsDir\tls.crt" --resolve "wisecow.local:18443:127.0.0.1" https://wisecow.local:18443/

# Ingress HTTP -> HTTPS redirect test
kubectl port-forward -n ingress-nginx svc/ingress-nginx-controller 18081:80
# In another shell:
curl.exe -i --resolve "wisecow.local:18081:127.0.0.1" http://wisecow.local:18081/
```

Remove local certificate files after creating the secret if they are no longer needed:

```powershell
Remove-Item -Recurse -Force $tlsDir
```

## 3. TLS Configuration on Public Clusters (`cert-manager`)

For clusters with a public DNS record pointing to the ingress load balancer:

1. Install `cert-manager` in the cluster.
2. Create a Let's Encrypt `ClusterIssuer` (for example, `letsencrypt-prod`).
3. Update `wisecow/k8s/ingress.yaml`:
   - Replace `wisecow.local` with your real domain in both `spec.tls[0].hosts` and `spec.rules[0].host`.
   - Uncomment `cert-manager.io/cluster-issuer: letsencrypt-prod`.
4. `cert-manager` will automatically provision and renew the `wisecow-tls` secret.

Private keys and certificates are excluded from Git via `.gitignore`.

## 4. GitHub Actions CI/CD Configuration

Workflow file: `.github/workflows/ci-cd.yaml` (placed at the repository root so GitHub Actions detects and executes it).

Pipeline stages:

1. `validate`: runs `py_compile`, `pytest -v`, YAML parsing for manifests and workflow, and `bash -n wisecow/wisecow.sh`.
2. `build-and-push` (`needs: validate`): builds `wisecow/Dockerfile` with Buildx. On non-PR events, logs in to Docker Hub and pushes `testdocker0334/wisecow:<github.sha>` and `testdocker0334/wisecow:latest`.
3. `deploy` (`needs: build-and-push`, `push` / `workflow_dispatch` on `main` only): decodes `KUBECONFIG`, applies manifests, sets the deployment image to the immutable commit SHA tag, waits for rollout completion, and removes the temporary kubeconfig file with `if: always()`.

### Required Repository Secrets

Configure under **Settings -> Secrets and variables -> Actions**:

| Secret Name | Value |
| --- | --- |
| `DOCKERHUB_USERNAME` | `testdocker0334` |
| `DOCKERHUB_TOKEN` | Docker Hub personal access token (read/write scope) |
| `KUBECONFIG` | Base64-encoded kubeconfig for a reachable cluster (`base64 -w 0 ~/.kube/config` on Linux/macOS, or `[Convert]::ToBase64String([IO.File]::ReadAllBytes("$HOME\.kube\config"))` in PowerShell) |

**Important:** The Docker Hub repository `testdocker0334/wisecow` must exist and be public for Kubernetes clusters to pull the image without additional registry credentials.

The local `kind` cluster is not directly reachable by GitHub-hosted runners. For automated remote deployment, configure a reachable Kubernetes cluster and its kubeconfig as the `KUBECONFIG` repository secret.

## 5. Registry-Based Deployment (Non-Local)

The Kubernetes deployment manifest is configured to use:

```yaml
image: docker.io/testdocker0334/wisecow:latest
```

Before deploying manually to a remote cluster:

1. Build the image using the Dockerfile.
2. Tag the image for Docker Hub.
3. Push the image to the public Docker Hub repository.
4. Apply the Kubernetes manifests.

Example:

```powershell
# Build
docker build -t wisecow:local .\wisecow

# Tag
docker tag wisecow:local docker.io/testdocker0334/wisecow:latest

# Log in to Docker Hub
docker login

# Push
docker push docker.io/testdocker0334/wisecow:latest

# Apply Kubernetes manifests
kubectl apply -f wisecow\k8s\
```

For automated CI/CD deployments, the GitHub Actions workflow uses the commit-specific image tag to deploy the exact image built by that workflow run.

## 6. Cleanup

```powershell
kubectl delete namespace wisecow
```
