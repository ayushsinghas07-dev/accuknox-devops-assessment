# Testing and Validation Report

Date: 2026-12-26  
Host OS: Windows (PowerShell 5.1) with Docker Desktop (`29.6.2`, Linux x86_64), `kind` (`v1.35.0`), `kubectl` (`v1.36.1`), Python (`3.13.2`).

## Summary Matrix

| Area | Item | Status | Notes |
| --- | --- | --- | --- |
| Wisecow Source | Cloned and inspected `nyrahul/wisecow` | Successfully tested | `wisecow.sh`, `README.md`, `LICENSE` retained unmodified; nested `.git` removed |
| Wisecow Source | `bash -n wisecow/wisecow.sh` | Successfully tested | Syntax valid (checked in `.github/workflows/ci-cd.yaml` too) |
| Docker | Build `wisecow:local` | Successfully tested | Image size `182MB` (`304a90fb55db`) |
| Docker | Non-root runtime check | Successfully tested | `uid=10001(wisecow) gid=10001(wisecow)` |
| Docker | HTTP response via `curl` | Successfully tested | Two consecutive requests returned `HTTP/1.1 200` with cowsay fortune |
| Kubernetes | Server-side manifest dry-run | Successfully tested | `kubectl apply --dry-run=server -f wisecow/k8s` succeeded for all 4 manifests |
| Kubernetes | Live deployment in `kind-platform` | Successfully tested | 2/2 replicas `Running`, `Ready: True`, `0` restarts |
| Kubernetes | Service (`ClusterIP`) connectivity | Successfully tested | `port-forward svc/wisecow 18080:80` returned `HTTP/1.1 200` + cowsay output |
| Kubernetes / TLS | HTTP to HTTPS redirect | Successfully tested | `ingress-nginx` returned `308 Permanent Redirect` to `https://wisecow.local` |
| Kubernetes / TLS | HTTPS TLS termination & cert check | Successfully tested | SAN cert for `DNS:wisecow.local` validated via `--cacert`; returned `HTTP/1.1 200` + `Strict-Transport-Security` |
| CI/CD | YAML validation of `.github/workflows/ci-cd.yaml` | Successfully tested | Parsed cleanly with PyYAML |
| CI/CD | GitHub Actions execution & Docker Hub push | Not tested (credentials/repo required) | Requires pushing to GitHub and configuring `DOCKERHUB_USERNAME`, `DOCKERHUB_TOKEN` |
| CI/CD | Remote Kubernetes CD job in GitHub Actions | Not tested (credentials/cluster required) | Requires `KUBECONFIG` secret pointing to a cluster reachable from GitHub-hosted runners (local `kind` on `127.0.0.1:58292` is not reachable from GitHub) |
| Python | `py_compile` syntax check | Successfully tested | Both scripts passed |
| Python | Unit tests (`pytest -v`) | Successfully tested | `18 passed` |
| Python | Live `system_health_monitor.py` run | Successfully tested | Collected real CPU, memory, disk, top process CPU/mem, UTC timestamp, and triggered threshold alerts |
| Python | Live `application_health_checker.py` run | Successfully tested | `https://example.com` -> `UP` (200), `https://httpbin.org/status/503` -> `DOWN` (503), K8s service -> `UP` (200) |
| Linux Runtime | `system_health_monitor.py` on a native Linux host | Not tested on native Linux | Tested on Windows 11 with Python 3.13 / `psutil`; uses portable `os.sep` default (`/` on Linux) |

## Issues Found and Fixed During Testing

1. **Missing fortune cookie data (`fortunes-min`)**  
   Initial build used `apt-get install --no-install-recommends fortune-mod cowsay netcat-openbsd`. `fortunes-min` is only a *Recommended* package of `fortune-mod`, so `fortune` printed `No fortunes found` and returned empty output, causing `cowsay` to block on stdin and `curl` to time out after 5s.  
   **Fix:** Added `fortunes-min` explicitly to `wisecow/Dockerfile`. Rebuilt and confirmed `HTTP/1.1 200` cowsay responses.

2. **Windows CRLF line endings in `wisecow.sh`**  
   Cloning on Windows checked out `wisecow.sh` with CRLF endings, which breaks `#!/usr/bin/env bash` on Linux.  
   **Fix:** Added `sed -i 's/\r$//' /app/wisecow.sh` in `wisecow/Dockerfile` and added `.gitattributes` enforcing LF endings for shell scripts, Python, YAML, and Dockerfiles.

3. **UTC timestamp mismatch and unprimed per-process CPU readings**  
   In the first live run of `scripts/system_health_monitor.py`, `logging.Formatter` emitted local time with a hardcoded `Z` suffix, and `psutil.process_iter` reported `cpu=0.0%` on a single unprimed snapshot.  
   **Fix:** Set `formatter.converter = time.gmtime` in both scripts and primed `proc.cpu_percent(interval=None)` before the CPU sampling sleep in `system_health_monitor.py`.

## Known Behavioral Notes

- **Rapid consecutive requests to a single `wisecow.sh` container:** During direct container testing, the second `application_health_checker.py` request (1s after the first) hit `RemoteDisconnected`. `wisecow.sh` is single-threaded and uses `cat $RSPFILE | nc -lN 4499 | handleRequest` in a loop without `Content-Length` or `Connection: close` headers, so occasional connection races can happen under back-to-back calls to a single instance. Behind `ingress-nginx` and Kubernetes (`2` replicas), nginx framed the response with `Transfer-Encoding: chunked` and both consecutive HTTPS requests succeeded cleanly.
- **No modifications made to original `wisecow.sh`:** Behavior notes above are documented rather than rewriting upstream source code.
- **Test evidence captured from real commands:**
  - `pytest -v`: `18 passed in 4.60s`
  - `system_health_monitor.py --count 1 --top-n 3`:
    `2026-12-26T06:51:26Z [INFO] Metrics | CPU: 96.8% | Memory: 91.0% (5.41/5.95 GiB) | Disk(C:\): 93.0% (214.76/230.82 GiB) | Processes: 266` (exit code `1` due to threshold alerts)
  - `application_health_checker.py https://example.com --timeout 5 --count 1`: `STATUS=UP | HTTP=200 | LATENCY=1094.54ms` (exit code `0`)
  - `application_health_checker.py https://httpbin.org/status/503 --timeout 5 --count 1`: `STATUS=DOWN | HTTP=503 | LATENCY=1357.27ms` (exit code `1`)
  - `application_health_checker.py http://127.0.0.1:18080/ --timeout 5 --count 1` (K8s Service): `STATUS=UP | HTTP=200 | LATENCY=1170.34ms` (exit code `0`)
  - `curl.exe -sS -i --resolve "wisecow.local:18081:127.0.0.1" http://wisecow.local:18081/`: `HTTP/1.1 308 Permanent Redirect`, `Location: https://wisecow.local`
  - `curl.exe -sS -v --cacert tls.crt --resolve "wisecow.local:18443:127.0.0.1" https://wisecow.local:18443/`: hostname validated, `HTTP/1.1 200`, `Strict-Transport-Security: max-age=31536000; includeSubDomains`, full `<pre>` cowsay fortune body.
