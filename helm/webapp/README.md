# b31xrshw Helm Chart

Helm chart for the two-tier cloud-native web application (`nginx-frontend`, `python-backend`, `python-hpa`, and `python-load-generator`).

## Configurable Values (`values.yaml`)

| Parameter | Description | Default |
| --- | --- | --- |
| `python.image.repository` | Python image repository | `gdani0/python-homework` |
| `python.image.tag` | Python image tag | `"1.0"` |
| `python.replicas` | Initial Python backend replicas | `2` |
| `python.service.port` | ClusterIP Service port | `5050` |
| `python.resources.*` | Backend CPU/Memory requests and limits | `100m`/`128Mi`, `500m`/`256Mi` |
| `hpa.minReplicas` | HPA minimum replicas | `2` |
| `hpa.maxReplicas` | HPA maximum replicas | `5` |
| `hpa.targetCPUUtilizationPercentage` | HPA target CPU utilization (%) | `50` |
| `nginx.replicas` | Nginx frontend replicas | `1` |
| `nginx.service.nodePort` | External NodePort | `31415` |
| `nginx.resources.*` | Nginx CPU/Memory requests and limits | `50m`/`64Mi`, `250m`/`128Mi` |
| `loadGenerator.replicas` | Load-generator replicas | `1` |
| `loadGenerator.resources.*` | Load-generator CPU/Memory requests and limits | `50m`/`64Mi`, `200m`/`128Mi` |
| `loadGenerator.config.requestInterval` | Delay between request batches (s) | `1` |
| `loadGenerator.config.computeDuration` | Compute request duration (s) | `5` |
| `loadGenerator.config.concurrentRequests` | Simultaneous requests per batch | `3` |

## Usage

```bash
helm lint ./helm/webapp
helm template webapp ./helm/webapp --namespace b31xrs
helm upgrade --install webapp ./helm/webapp --namespace b31xrs --create-namespace
```
