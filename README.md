# Többkomponensű felhőnatív alkalmazás

Kétszintű webalkalmazás Nginx, Python (Flask), Kubernetes HPA és Helm segítségével, a `b31xrs` névtérben telepítve.

## 1. Alkalmazás áttekintése

- **Nginx Frontend (`nginx-frontend`)**: Kiszolgálja az `index.html` oldalt a `/` útvonalon, és reverse proxyként továbbítja az `/api/*` és `/health` kéréseket a `http://python-backend:5050` címre Kubernetes Service DNS-en keresztül. Külső elérése a `31415`-ös NodePorton történik.
- **Python Backend (`python-backend`)**: Flask alkalmazás (`gdani0/python-homework`), `APP_MODE=server` módban fut az `5000`-es porton (ClusterIP `5050`), és biztosítja az `/api/message`, `/api/info`, `/api/compute` és `/health` végpontokat.
- **Terhelésgenerátor (`python-load-generator`)**: **Ugyanazt a Docker image-et** használja `APP_MODE=load-generator` módban; paramétereit a `load-generator-config` ConfigMapből kapja, és párhuzamos HTTP kérésekkel terheli az `/api/compute` végpontot.

## 2. Architektúra

```text
Böngésző / Kliens --(:31415 NodePort)--> nginx-frontend --(ClusterIP :5050)--> python-backend (2..5 Pod) <-- HPA (50% CPU)
                                                                                       ^
python-load-generator (ConfigMap) -----------------------------------------------------+
```

## 3. Docker image készítése

```bash
docker build -t gdani0/python-homework:1.0 ./python-app
docker push gdani0/python-homework:1.0

# Frissített image a rolling update teszthez (8.2)
docker build -t gdani0/python-homework:2.0 ./python-app
docker push gdani0/python-homework:2.0
```

## 4. Kubernetes telepítés

```bash
kubectl config set-context --current --namespace=b31xrs
kubectl apply -f k8s/
kubectl get pods,svc,hpa -n b31xrs -o wide
```

## 5. Terhelésgenerálás

A terhelés a `load-generator-config` ConfigMapből (`BACKEND_URL`, `REQUEST_INTERVAL`, `COMPUTE_DURATION`, `CONCURRENT_REQUESTS`) vezérelhető, amely `envFrom`-on keresztül kerül be a konténerbe. A ConfigMap módosítása után újra kell indítani a Deploymentet:

```bash
kubectl rollout restart deployment/python-load-generator -n b31xrs
```

## 6. Erőforrás-kezelés

| Komponens | CPU Request / Limit | Memória Request / Limit |
| --- | --- | --- |
| `python-backend` | `100m` / `500m` | `128Mi` / `256Mi` |
| `nginx-frontend` | `50m` / `250m` | `64Mi` / `128Mi` |
| `python-load-generator` | `50m` / `200m` | `64Mi` / `128Mi` |

- **Request vs. limit**: A request az ütemezéshez garantált minimum erőforrás, a limit a felső korlát.
- **CPU limit túllépése**: A CPU tömöríthető erőforrás, ezért a kernel lefojtja (throttling) a konténert, nem állítja le.
- **Memória limit túllépése**: A kernel `OOMKilled` (exit code `137`) hibával leállítja a folyamatot, és a Kubernetes újraindítja a konténert.
- **Miért fontos a CPU request a HPA-hoz**: A HPA a kihasználtságot a `(jelenlegi használat / request) * 100%` képlettel számolja; request nélkül nem tud skálázni.
- **Legnagyobb CPU-fogyasztó**: A `python-backend`, mivel az végzi a prímszám-számítást.

## 7. HPA

A `python-hpa` (`autoscaling/v2`) a `Deployment/python-backend` replikaszámát `2` és `5` között szabályozza `50%`-os átlagos CPU-kihasználtsági céllal (`50m` a `100m`-es requesthez képest). Nagy terhelésnél felskáláz 5 replikára, csökkenő terhelésnél pedig a stabilizációs ablak lejárta után visszaskáláz 2-re.

## 8. Hibatűrés

- **Deployment**: Deklaratív módon kezeli az alkalmazás állapotát, a rolling update-eket, a rollbackeket és a ReplicaSeteket.
- **ReplicaSet**: Fenntartja az elvárt Pod-számot, és törlés esetén azonnal új Podot indít.
- **Service**: Állandó virtuális IP-t, DNS-nevet és terheléselosztást biztosít a Ready Podok között.
- **Miért nem törik el az alkalmazás Pod törlésekor**: A ReplicaSet pótolja a kieső Podot, miközben a Service a forgalmat a működő Podokra irányítja.
- **Hatás a HPA-ra**: A kívánt replikaszám változatlan marad, a ReplicaSet létrehozza a csere-Podot, az indulásig pedig a többi Podra átmenetileg nagyobb terhelés jut.

## 9. Helm

A `b31xrshw` chart a `./helm/webapp` mappában található, és mind a 8 Kubernetes erőforrást tartalmazza `values.yaml`-ból állítható paraméterekkel.

```bash
helm lint ./helm/webapp
helm template webapp ./helm/webapp --namespace b31xrs
./deploy.sh                                  # telepítés vagy frissítés a b31xrs névtérbe
helm list -n b31xrs
helm status webapp -n b31xrs
helm uninstall webapp -n b31xrs
```

A `helm uninstall` eltávolítja a release által létrehozott összes erőforrást, viszont a `b31xrs` névtér `Active` állapotban megmarad, mert a `--create-namespace` opcióval jött létre, nem chart-erőforrásként.

## 10. Teszteredmények

Jegyzőkönyvben a képeken is látszódnak a kimenetek

### Nginx frontend és Python backend (`/`, `/api/message`, `/api/info`, `/api/compute`)

```text
$ curl -s http://10.254.3.176:31415/ | head -n 5
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>Kubernetes Two-Tier Web Application - B31XRS</title>

$ curl -s http://10.254.3.176:31415/api/message
{"application":"Kubernetes homework","message":"Hello from Python!"}

$ for i in 1 2 3 4 5 6; do curl -s http://10.254.3.176:31415/api/info; echo ""; done
{"hostname":"python-backend-b885f7b88-cdpfm","version":"1.0"}
{"hostname":"python-backend-b885f7b88-htv9z","version":"1.0"}
{"hostname":"python-backend-b885f7b88-2mj99","version":"1.0"}

$ curl -s "http://10.254.3.176:31415/api/compute?seconds=3"
{"calculation":"prime numbers","execution_time":3.0,"hostname":"python-backend-b885f7b88-f4jqp","result":38095}
```

### Erőforrás-fogyasztás és HPA fel- / leskálázás

```text
$ kubectl top pods -n b31xrs
NAME                                    CPU(cores)   MEMORY(bytes)
nginx-frontend-676fb5cd4c-6sq58         0m           6Mi
python-backend-b885f7b88-2mj99          100m         27Mi
python-backend-b885f7b88-cdpfm          195m         27Mi
python-backend-b885f7b88-f4jqp          274m         27Mi
python-backend-b885f7b88-htv9z          345m         27Mi
python-backend-b885f7b88-m92b6          35m          27Mi
python-load-generator-b66bf94d4-6x9ld   2m           28Mi

# Magas terhelés (felskálázás 2 -> 5):
$ kubectl get hpa -n b31xrs
NAME         REFERENCE                   TARGETS         MINPODS   MAXPODS   REPLICAS   AGE
python-hpa   Deployment/python-backend   cpu: 189%/50%   2         5         5          34m

# Alacsony terhelés (leskálázás 5 -> 2):
$ kubectl get hpa -n b31xrs
NAME         REFERENCE                   TARGETS        MINPODS   MAXPODS   REPLICAS   AGE
python-hpa   Deployment/python-backend   cpu: 19%/50%   2         5         2          49m
```

### Hibatűrés és Rolling update (`1.0 -> 2.0`)

```text
$ kubectl delete pod python-backend-b885f7b88-296bb -n b31xrs
pod "python-backend-b885f7b88-296bb" deleted   # Automatikusan pótolta: python-backend-b885f7b88-jtlkf

$ kubectl delete pod nginx-frontend-676fb5cd4c-6sq58 -n b31xrs
pod "nginx-frontend-676fb5cd4c-6sq58" deleted  # Automatikusan pótolta: nginx-frontend-676fb5cd4c-nwfnn

$ kubectl set image deployment/python-backend python-backend=gdani0/python-homework:2.0 -n b31xrs
deployment "python-backend" successfully rolled out
$ curl -s http://10.254.3.176:31415/api/message
{"application":"Kubernetes homework","message":"Hello from Python v2.0!"}
```

### Helm ellenőrzés, telepítés, frissítés és eltávolítás

```text
$ helm lint ./helm/webapp
1 chart(s) linted, 0 chart(s) failed

$ ./deploy.sh
NAME: webapp   NAMESPACE: b31xrs   STATUS: deployed   REVISION: 1

# A values.yaml-ban a requestInterval: 1 -> 10 módosítás után:
$ ./deploy.sh
Release "webapp" has been upgraded. Happy Helming!
NAME: webapp   NAMESPACE: b31xrs   STATUS: deployed   REVISION: 2

$ helm uninstall webapp -n b31xrs
$ kubectl get ns b31xrs
NAME     STATUS   AGE
b31xrs   Active   10d
```
