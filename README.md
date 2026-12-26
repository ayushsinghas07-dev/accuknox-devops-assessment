# AccuKnox DevOps Trainee Assessment

This repository contains my solutions for both problem statements in the AccuKnox DevOps Trainee Practical Assessment.

## Problem Statement 1 – Wisecow Application

The original [Wisecow application](https://github.com/nyrahul/wisecow) is containerized using Docker and deployed on Kubernetes.

### What I implemented

- Created a Dockerfile to build the Wisecow image.
- Configured the container to run as a non-root user.
- Created Kubernetes Deployment and Service manifests.
- Configured Ingress using NGINX.
- Added TLS termination using a Kubernetes TLS secret.
- Created a GitHub Actions workflow for validation, Docker image building and deployment.

### Project files

```text
wisecow/
├── Dockerfile
├── .dockerignore
├── wisecow.sh
├── LICENSE
├── README.md
└── k8s/
    ├── namespace.yaml
    ├── deployment.yaml
    ├── service.yaml
    └── ingress.yaml
```

### Local deployment and testing

The Docker image was built locally as `wisecow:local`.

The application was deployed to a local Kubernetes cluster using kind, with two running replicas.

I also tested the Ingress configuration and HTTPS access using a locally generated TLS certificate. The application returned HTTP 200 and served the expected Wisecow response.

For the complete setup instructions, see [Deployment Guide](docs/deployment.md).

### GitHub Actions

The workflow is located at:

`.github/workflows/ci-cd.yaml`

It contains three jobs:

1. **Validate:** Checks Python syntax, runs unit tests, validates Kubernetes YAML files and checks the Wisecow shell script.
2. **Build and Push:** Builds the Docker image and pushes commit-specific tags to Docker Hub. The `latest` tag is reserved for the main branch.
3. **Deploy:** Applies the Kubernetes manifests and checks the deployment rollout.

The Docker Hub push and remote Kubernetes deployment still require repository secrets and a reachable Kubernetes cluster. These steps have not yet been verified through a live GitHub Actions run.

## Problem Statement 2 – Python Scripts

I selected the following two tasks.

### 1. System Health Monitoring

File: `scripts/system_health_monitor.py`

The script collects and reports:

- CPU usage
- Memory usage
- Disk usage
- Running process count
- Processes consuming the most CPU and memory

It supports configurable thresholds, repeated monitoring and logging to a file.

Exit codes:

- `0` – System is healthy.
- `1` – One or more thresholds have been exceeded.
- `2` – Configuration or runtime error.

### 2. Application Health Checker

File: `scripts/application_health_checker.py`

The script checks the availability of an application through HTTP or HTTPS requests.

It identifies whether a target is UP or DOWN based on the response and handles:

- HTTP error responses
- Connection failures
- DNS errors
- Request timeouts
- TLS errors

It also supports repeated checks and log-file output.

Exit codes:

- `0` – All checks are UP.
- `1` – At least one check is DOWN.
- `2` – Invalid input or URL.

## Running the Python Scripts

### Install dependencies

```powershell
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
```

### Run System Health Monitoring

```powershell
.\.venv\Scripts\python.exe scripts\system_health_monitor.py --log-file system_health.log
```

Example with custom thresholds:

```powershell
.\.venv\Scripts\python.exe scripts\system_health_monitor.py `
  --cpu-threshold 75 `
  --memory-threshold 80 `
  --disk-threshold 85 `
  --max-processes 400 `
  --interval 30 `
  --count 0
```

### Run Application Health Checker

```powershell
.\.venv\Scripts\python.exe scripts\application_health_checker.py https://example.com --timeout 5
```

To repeat the check:

```powershell
.\.venv\Scripts\python.exe scripts\application_health_checker.py https://example.com `
  --timeout 5 --interval 15 --count 4
```

## Tests

Unit tests are available under the `tests/` directory.

```text
tests/
├── test_system_health.py
└── test_application_health.py
```

Run the tests with:

```powershell
python -m pytest -v
```

**Latest local test result: 18 passed.**

## Repository Structure

```text
accuknox-devops-assessment/
├── .github/
│   └── workflows/
│       └── ci-cd.yaml
├── wisecow/
│   ├── Dockerfile
│   └── k8s/
├── scripts/
│   ├── system_health_monitor.py
│   └── application_health_checker.py
├── tests/
├── docs/
│   ├── deployment.md
│   └── testing.md
├── .gitattributes
├── .gitignore
├── requirements.txt
└── README.md
```

## Notes

- The Wisecow application was tested locally using Docker and Kubernetes.
- The local Kubernetes deployment uses a self-signed TLS certificate.
- The Docker Hub repository must be public or configured with appropriate image-pull credentials.
- GitHub Actions requires Docker Hub credentials to publish images.
- Automated deployment requires a Kubernetes cluster accessible from GitHub-hosted runners.
- No passwords, access tokens or TLS private keys are included in the repository.