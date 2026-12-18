# QuakeWatch

QuakeWatch is a Flask web dashboard that shows earthquake activity using live data from the [USGS Earthquake API](https://earthquake.usgs.gov/fdsnws/event/1/). It was originally run with Docker Compose and has been migrated to **Kubernetes**, packaged and deployed with **Helm** on **Docker Desktop**.
![CI](https://github.com/Shmuel-Shlomo/quakewatch-phase-3/actions/workflows/ci.yml/badge.svg)

## Table of Contents

1. [Features](#features)
2. [Architecture](#architecture)
3. [Project Structure](#project-structure)
4. [Prerequisites](#prerequisites)
5. [Build the Docker Image](#build-the-docker-image)
6. [CI/CD with GitHub Actions](#cicd-with-github-actions)
7. [Deploy with Helm](#deploy-with-helm)
8. [Accessing the Application](#accessing-the-application)
9. [Kubernetes Resources](#kubernetes-resources)
10. [Advanced Concepts: CronJob and Probes](#advanced-concepts-cronjob-and-probes)
11. [Helm Packaging](#helm-packaging)
12. [Configuration Reference](#configuration-reference)
13. [Useful Commands](#useful-commands)
14. [Troubleshooting](#troubleshooting)
15. [Cleanup](#cleanup)
16. [Migration Notes](#migration-notes)

---

## Features

- Earthquake count graphs (30 days and 5 years) for several regions: Tel Aviv, California, Japan, Indonesia, Chile
- Top earthquakes and the latest earthquake in the last 30 days
- JSON endpoint with raw Tel Aviv earthquake data
- Health endpoints used by Kubernetes probes and the CronJob

### Endpoints

| Path | Description |
|---|---|
| `/` | Main page |
| `/graph-earthquakes` | Graph dashboard (`?days=30&location=...`) |
| `/graph-earthquakes.png` | Graph image |
| `/graph-earthquakes-5years.png` | 5-year graph image |
| `/telaviv-earthquakes` | Raw Tel Aviv data (JSON) |
| `/health` | Health check (JSON), used by probes and the CronJob |
| `/ping` | Returns `pong` |
| `/status`, `/info` | Static information (JSON) |

---

## Architecture

```
Browser
   |  http://localhost:5000
   v
Service (LoadBalancer, port 5000)
   |
   v
Deployment --> ReplicaSet --> Pod(s): Flask app (port 5000) --> USGS API

CronJob (every minute) --> curl http://quakewatch:5000/health  (from inside the cluster)
```

---

## Project Structure

```
.
├── Dockerfile
├── .dockerignore
├── .gitignore
├── .github/
│   └── workflows/
│       ├── ci.yml           # pylint + Docker build (non-main branches)
│       └── cd.yml           # build and push image (merged PRs to main)
├── README.md
├── app.py                   # Flask application factory
├── dashboard.py             # Routes (blueprint)
├── utils.py                 # USGS data fetching and graph generation
├── requirements.txt
├── static/                  # Static files (logo)
├── templates/               # Flask (Jinja) HTML templates
├── quakewatch/              # Helm chart
│   ├── Chart.yaml
│   ├── values.yaml
│   ├── charts/
│   └── templates/           # Helm (Go) templates
│       ├── _helpers.tpl
│       ├── deployment.yaml
│       ├── service.yaml
│       ├── cronjob.yaml
│       └── ...
└── dist/                    # Packaged charts (*.tgz, not committed)
```

> The Flask `templates/` folder (Jinja) and the Helm `quakewatch/templates/` folder (Go templates) are different things. Keep them separate, and always run Helm with the chart path (`./quakewatch`), never `helm lint .` from the project root.

---

## Prerequisites

- Windows with WSL2 (Ubuntu)
- Docker Desktop with **Kubernetes enabled** (Settings, Kubernetes, Enable Kubernetes)
- `kubectl`
- Helm 3

Verify:

```bash
docker version
kubectl config use-context docker-desktop
kubectl get nodes
helm version
```

---

## Build the Docker Image

```bash
docker build -t shlshm75/quakewatch:1.2 .
docker images | grep quakewatch
```

Docker Desktop's Kubernetes can use locally built images, so a push is not needed for local use. Optionally push to Docker Hub:

```bash
docker push shlshm75/quakewatch:1.2
```
> The CD workflow pushes `latest` and a commit-SHA tag. Version tags such as `1.2` are pushed manually.

---

## CI/CD with GitHub Actions

| Workflow | File | Runs on | What it does |
|---|---|---|---|
| CI | `.github/workflows/ci.yml` | Every push to non-main branches | Runs pylint (errors and warnings) and builds the Docker image |
| CD | `.github/workflows/cd.yml` | Every merged pull request to `main` | Builds the image and pushes it to Docker Hub |

Required repository secrets: `DOCKERHUB_USERNAME`, `DOCKERHUB_TOKEN`.

Images are tagged `latest` and with the merge commit SHA.

### Workflow for a change

1. Create a branch: `git switch -c feature/my-change`
2. Commit and push, which runs CI
3. Open a pull request to `main`
4. Merge it after CI passes, which runs CD

---

## Deploy with Helm

```bash
helm lint ./quakewatch
helm template quakewatch ./quakewatch      # inspect the rendered YAML
helm install quakewatch ./quakewatch
kubectl get deployment,rs,pods,svc,cronjob
```

Upgrade, roll back and uninstall:

```bash
helm upgrade quakewatch ./quakewatch --reset-values
helm history quakewatch
helm rollback quakewatch 1
helm uninstall quakewatch
```

---

## Accessing the Application

The Service is of type `LoadBalancer` on port 5000. Docker Desktop exposes it on your machine:

**http://localhost:5000**

Quick check from the terminal:

```bash
curl -i http://localhost:5000/health
```

Alternatives if the LoadBalancer is not reachable:

```bash
# NodePort
helm upgrade quakewatch ./quakewatch --set service.type=NodePort
# then browse to the NodePort shown by: kubectl get svc quakewatch

# or port-forward (keep the terminal open)
kubectl port-forward svc/quakewatch 5000:5000
```

---

## Kubernetes Resources

| Resource | Purpose |
|---|---|
| **Deployment** | Declares the desired state: image, replicas, probes, resources |
| **ReplicaSet** | Created and managed by the Deployment; keeps the desired number of pods running |
| **Pod** | Runs the Flask container on port 5000 |
| **Service** | Gives the pods a stable address and exposes the app externally |
| **CronJob** | Runs a periodic health check from inside the cluster |

A Deployment creates a ReplicaSet automatically. You can see it with:

```bash
kubectl get rs
kubectl describe deployment quakewatch
```

Self-healing and scaling:

```bash
kubectl delete pod <pod-name>              # the ReplicaSet recreates it
kubectl scale deployment quakewatch --replicas=3
kubectl get pods -w
```

Rolling update:

```bash
helm upgrade quakewatch ./quakewatch --set image.tag=1.3
kubectl rollout status deployment/quakewatch
```

---

## Advanced Concepts: CronJob and Probes

### CronJob: periodic service check

The CronJob runs a small `curl` container every minute. It calls the Service by its in-cluster DNS name, so it tests the application from inside the cluster:

```
http://quakewatch:5000/health
```

- `curl -f` makes the job fail on HTTP errors, not only on refused connections
- `backoffLimit: 0`: a failure is visible right away
- `concurrencyPolicy: Forbid`: runs never overlap
- The last 3 successful and failed jobs are kept

Check it:

```bash
kubectl get cronjob
kubectl get jobs
kubectl create job --from=cronjob/quakewatch-healthcheck manual-check
kubectl logs job/manual-check              # OK: service is up
```

Failure demo:

```bash
kubectl scale deployment quakewatch --replicas=0
kubectl create job --from=cronjob/quakewatch-healthcheck failing-check
kubectl logs job/failing-check             # FAIL: service is down
kubectl scale deployment quakewatch --replicas=2
```

### Liveness and Readiness Probes

Both probes call `GET /health` on port 5000.

| Probe | Question it answers | If it fails |
|---|---|---|
| **Readiness** | Is the pod ready to receive traffic? | The pod is removed from the Service endpoints (no restart) |
| **Liveness** | Is the container still working? | Kubernetes restarts the container |

Settings (see `values.yaml`): readiness checks every 5 s after 5 s, liveness every 10 s after 10 s, with a 2 s timeout and 3 failures allowed.

Failure demos:

```bash
# Readiness: pod becomes 0/1 and the endpoints list is empty
helm upgrade quakewatch ./quakewatch --set readinessProbe.httpGet.path=/doesnotexist
kubectl get pods
kubectl get endpoints quakewatch

# Liveness: the RESTARTS counter increases
helm upgrade quakewatch ./quakewatch --set livenessProbe.httpGet.path=/doesnotexist
kubectl get pods -w
kubectl describe pod -l app.kubernetes.io/name=quakewatch

# Restore normal settings
helm upgrade quakewatch ./quakewatch --reset-values
```

---

## Helm Packaging

```bash
helm lint ./quakewatch
mkdir -p dist
helm package ./quakewatch -d dist
```

This creates `dist/quakewatch-chart-<version>.tgz`, where the version comes from `Chart.yaml`. Bump `version` in `Chart.yaml` for every packaged change.

Install from the package:

```bash
helm install quakewatch ./dist/quakewatch-chart-0.2.0.tgz
```

Inspect a package without installing it:

```bash
helm show chart ./dist/quakewatch-chart-0.2.0.tgz
helm show values ./dist/quakewatch-chart-0.2.0.tgz
```

---

### Publish the chart to Docker Hub

The chart is stored as an OCI artifact in Docker Hub. It is named `quakewatch-chart` so it does not collide with the `quakewatch` image.

```bash
helm registry login registry-1.docker.io -u shlshm75
helm push dist/quakewatch-chart-0.2.0.tgz oci://registry-1.docker.io/shlshm75
```

Install directly from Docker Hub:

```bash
helm upgrade --install quakewatch oci://registry-1.docker.io/shlshm75/quakewatch-chart --version 0.2.0
```

---

## Configuration Reference

Main parameters in `quakewatch/values.yaml`:

| Parameter | Description | Default |
|---|---|---|
| `replicaCount` | Number of pods | `2` |
| `image.repository` | Image name | `shlshm75/quakewatch` |
| `image.tag` | Image tag | `1.2` |
| `image.pullPolicy` | Pull policy | `IfNotPresent` |
| `service.type` | Service type | `LoadBalancer` |
| `service.port` | Service and container port | `5000` |
| `livenessProbe` | Liveness probe settings | `/health`, every 10 s |
| `readinessProbe` | Readiness probe settings | `/health`, every 5 s |
| `healthcheck.enabled` | Create the CronJob | `true` |
| `healthcheck.schedule` | CronJob schedule | `*/1 * * * *` |
| `healthcheck.image` | CronJob image | `curlimages/curl:8.10.1` |
| `resources` | CPU and memory requests/limits | `{}` (not set) |

Override at install time:

```bash
helm install quakewatch ./quakewatch --set replicaCount=3 --set healthcheck.schedule="*/5 * * * *"
```

---

## Useful Commands

```bash
kubectl get all
kubectl get pods -o wide
kubectl logs deployment/quakewatch
kubectl logs -f <pod-name>
kubectl describe pod <pod-name>
kubectl get events --sort-by=.metadata.creationTimestamp
helm list
helm get values quakewatch --all
helm get manifest quakewatch
```

---

## Troubleshooting

| Problem | Check |
|---|---|
| `helm lint` fails with `function "url_for" not defined` | Helm is parsing the Flask `templates/` folder. Run `helm lint ./quakewatch` from the project root and keep the chart separate from the app folders. |
| Pod shows `ImagePullBackOff` | The image tag in `values.yaml` does not match a built image. Check `docker images`. |
| Pod shows `CrashLoopBackOff` | Read `kubectl logs <pod> --previous`. |
| Pod is `Running` but `0/1` ready | Readiness probe is failing. Check the path (`/health`) and port (5000). |
| `localhost:5000` does not load | Check `kubectl get svc quakewatch` and `kubectl get endpoints quakewatch`. Try `curl http://127.0.0.1:5000/health`. Make sure no old Docker Compose container uses port 5000 (`docker ps`). |
| `port-forward` says address already in use | The LoadBalancer already uses port 5000, so port-forward is not needed. |
| `helm lint` says `values.yaml` is missing | Restore it with `helm show values ./dist/<package>.tgz > quakewatch/values.yaml`. |
| CronJob pods show `Error` | The service is down or unhealthy. Read `kubectl logs job/<job-name>`. |
| CI fails on the pylint step | Run `pylint --disable=C,R $(git ls-files '*.py')` locally (inside the virtual environment) and fix the reported lines. |

---

## Cleanup

```bash
helm uninstall quakewatch
kubectl delete job manual-check failing-check 2>/dev/null
kubectl get all
```

---

## Migration Notes

- **Before:** the app ran with Docker Compose (`docker-compose.yml`, image `shlshm75/quakewatch:1.0`, port 5000).
- **Now:** the app runs on Kubernetes, packaged as a Helm chart (`quakewatch/`), image `shlshm75/quakewatch:1.2`.
- Changes made for Kubernetes: `/health`-based probes, an in-cluster CronJob health check, and a Service exposing port 5000.

### Possible improvements

- Run Flask with `gunicorn` instead of the built-in server, and turn off `debug=True`
- Send logs to stdout/stderr instead of files in `logs/`
- Run the container as a non-root user
- Add `timeout` to the `requests.get` calls to the USGS API
- Move settings (API URL, default location) into a ConfigMap
- Add an Ingress for host-based routing
