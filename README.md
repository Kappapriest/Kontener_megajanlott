# Multi-Component Cloud Native Application (B31XRS)

Two-tier cloud-native web application built with Nginx, Python (Flask), Kubernetes Horizontal Pod Autoscaler (HPA), and Helm, deployed into namespace `b31xrs`.

## 1. Application overview

The system consists of three Kubernetes workloads using two container images:

1. **Nginx Frontend (`nginx-frontend`)**: Serves an interactive HTML page on `/` and acts as a reverse proxy forwarding `/api/*` and `/health` requests to the Python backend via Kubernetes Service DNS. Exposed externally through a `NodePort` Service on port `31415`.
2. **Python Backend (`python-backend`)**: Flask application running in `APP_MODE=server` on port `5000` (exposed internally via a `ClusterIP` Service on port `5050`). Provides `/api/message`, `/api/info`, `/api/compute`, and `/health` endpoints.
3. **Python Load Generator (`python-load-generator`)**: Uses the **same Docker image** as the backend (`gdani0/python-homework:1.0`) with `APP_MODE=load-generator`. Reads its workload parameters from a `ConfigMap` and sends concurrent HTTP requests directly to `http://python-backend:5050/api/compute` to generate CPU load.

## 2. Architecture

```text
Browser / HTTP Client
        |
        | HTTP (NodePort :31415)
        v
+-------------------------------+
|  Service: nginx-frontend      |  (NodePort 80 -> 31415)
+-------------------------------+
        |
        v
+-------------------------------+       ConfigMap: nginx-config
|  Deployment: nginx-frontend   | <---- (nginx.conf, index.html)
|  1 replica                    |
+-------------------------------+
        |
        | Internal DNS: http://python-backend:5050
        v
+-------------------------------+
|  Service: python-backend      |  (ClusterIP 5050 -> 5000)
+-------------------------------+
        ^                       |
        |                       v
        |               +-------------------------------+
        |               |  Deployment: python-backend   | <--- HPA (python-hpa: 2..5 replicas, 50% CPU)
        |               |  2..5 replicas                |
        |               +-------------------------------+
        |
+-------------------------------+       ConfigMap: load-generator-config
|  Deployment:                  | <---- (BACKEND_URL, REQUEST_INTERVAL,
|  python-load-generator        |        COMPUTE_DURATION, CONCURRENT_REQUESTS)
|  1 replica                    |
+-------------------------------+
```

## 3. Docker image creation

Build and push version `1.0` (and later `2.0` for rolling update testing) from `python-app/`:

```bash
cd python-app
docker build -t gdani0/python-homework:1.0 .
docker push gdani0/python-homework:1.0
```

For the rolling update experiment (Section 8.2):

```bash
docker build -t gdani0/python-homework:2.0 .
docker push gdani0/python-homework:2.0
```

## 4. Kubernetes deployment

Create the namespace (if not already present) and apply all manifests in `k8s/`:

```bash
kubectl create namespace b31xrs --dry-run=client -o yaml | kubectl apply -f -
kubectl apply -f k8s/ -n b31xrs
kubectl get all -n b31xrs
```

## 5. Load generation

The load generator is configured through the `load-generator-config` ConfigMap and injected as environment variables via `envFrom`:

- `BACKEND_URL`: Target ClusterIP Service URL (`http://python-backend:5050`)
- `REQUEST_INTERVAL`: Pause between request batches in seconds (default `"1"`)
- `COMPUTE_DURATION`: `seconds` parameter sent to `/api/compute` (default `"5"`)
- `CONCURRENT_REQUESTS`: Number of concurrent requests per batch using `ThreadPoolExecutor` (default `"3"`)

After updating the ConfigMap, restart the deployment so the container picks up the new environment variables:

```bash
kubectl rollout restart deployment/python-load-generator -n b31xrs
```

## 6. Resource management

| Component | CPU Request | CPU Limit | Memory Request | Memory Limit |
| --- | --- | --- | --- | --- |
| `python-backend` | `100m` | `500m` | `128Mi` | `256Mi` |
| `nginx-frontend` | `50m` | `250m` | `64Mi` | `128Mi` |
| `python-load-generator` | `50m` | `200m` | `64Mi` | `128Mi` |

### Key Concepts

1. **Difference between CPU requests and CPU limits**: A *request* is the guaranteed minimum CPU reserved for scheduling a Pod on a node. A *limit* is the hard upper cap on how much CPU the container is allowed to consume.
2. **Exceeding CPU limit**: CPU is a compressible resource. When a container tries to use more CPU than its limit, the Linux kernel (CFS quota) **throttles** it rather than killing it.
3. **Exceeding memory limit**: Memory is non-compressible. When a container exceeds its memory limit, the kernel terminates the process with an **OOMKilled** (`Out Of Memory`, exit code `137`) error and Kubernetes restarts the container according to its restart policy.
4. **Why CPU requests are important for HPA**: HPA calculates `averageUtilization` as `(current CPU usage / CPU request) * 100%`. Without a CPU request defined on the target Pods, HPA cannot compute percentage utilization and will fail to scale.
5. **Highest CPU consumer under high load**: `python-backend` consumes the most CPU, because it executes the prime-number computation loop on `/api/compute`.

## 7. HPA

The `python-hpa` resource (`autoscaling/v2`) targets `Deployment/python-backend`, maintains between `2` and `5` replicas, and scales based on an average CPU utilization target of `50%` (i.e. `50m` per Pod against the `100m` CPU request).

- When load increases and average CPU usage across backend Pods exceeds `50m`, HPA calculates the desired replica count (`ceil[currentReplicas * (currentMetricValue / desiredMetricValue)]`) and scales up to at most `5` Pods.
- When load decreases, HPA waits for the stabilization window (default 5 minutes for scale-down) and scales the Deployment back down to `2` replicas.

## 8. Fault tolerance

- **Role of a Deployment**: Manages declarative updates, rolling upgrades, rollbacks, and owns ReplicaSets to maintain the desired application state.
- **Role of a ReplicaSet**: Ensures that a specified number of identical Pod replicas are running at any given time; if a Pod fails or is deleted, the ReplicaSet immediately creates a replacement Pod.
- **Role of a Service**: Provides a stable virtual IP, DNS name, and load balancing across healthy backend Pods (via `readinessProbe`), decoupling clients from ephemeral Pod IPs.
- **Why deleting a Pod does not break the application**: The ReplicaSet detects the drop below the desired replica count and schedules a new Pod, while the Service temporarily routes traffic only to remaining healthy Pods.
- **Effect on HPA when a Python Pod is deleted**: The ReplicaSet restores the Pod count to the HPA's current desired replica target. While the replacement Pod starts up, total load is distributed across fewer Pods, which may temporarily increase per-Pod CPU utilization until the new Pod becomes Ready.

## 9. Helm

The Helm chart `b31xrshw` is located in `./helm/webapp` and deploys all 8 Kubernetes resources with parameters configurable via `values.yaml`.

- **Validate & render:**
  ```bash
  helm lint ./helm/webapp
  helm template webapp ./helm/webapp --namespace b31xrs
  ```
- **Install or upgrade (single command):**
  ```bash
  ./deploy.sh
  ```
- **Inspect release:**
  ```bash
  helm list -n b31xrs
  helm status webapp -n b31xrs
  helm get values webapp -n b31xrs
  ```
- **Uninstall:**
  ```bash
  helm uninstall webapp -n b31xrs
  ```
  Uninstalling removes all Kubernetes resources managed by the `webapp` Helm release (Deployments, Services, ConfigMaps, HPA). The `b31xrs` namespace itself is **not** deleted by `helm uninstall` (because it was created via `--create-namespace` rather than as a chart-managed resource), allowing clean re-deployment with `./deploy.sh`.

## 10. Test results

> **Note:** Terminal outputs and screenshots from the live cluster experiments will be added below during verification.

- [ ] Working Nginx frontend (`http://<NODE-IP>:31415`)
- [ ] Successful `/api/message` and `/api/compute` responses
- [ ] Multiple distinct backend hostnames from `/api/info`
- [ ] `kubectl top pods -n b31xrs` under low / medium / high load
- [ ] HPA scale-up (2 -> up to 5 replicas) and scale-down (back to 2 replicas)
- [ ] Pod deletion & automatic recovery (backend and frontend)
- [ ] ConfigMap update & rolling update (`1.0` -> `2.0`)
- [ ] Helm install, upgrade, and uninstall
