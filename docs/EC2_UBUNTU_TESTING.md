# AWS EC2 Ubuntu testing guide

This guide runs K8sFixAgent and a **disposable kind Kubernetes cluster** on one Ubuntu EC2 instance for learning. Access the app through an SSH tunnel. This is not a production deployment: the application has no login, tenant isolation or production audit, and the kind kubeconfig generated below has administrator access to the test cluster.

Do not use this test instance, its kubeconfig, or test workloads with a production cluster.

## 1. Create a test instance

In the AWS console:

1. Launch an **Ubuntu Server 24.04 LTS** EC2 instance, 64-bit x86_64.
2. Select a key pair you can use for SSH. A starting point is 2 vCPUs, 8 GiB RAM and 30 GiB of storage (for example, `t3.large` where available). Your region, disk usage and model choice affect sizing and cost.
3. Configure the security group to allow **SSH TCP 22 only from your own public IP**. Do not open application port 8000, local tunnel port 18000, or Kubernetes API ports to the internet.
4. Ensure the instance can reach package repositories and image registries outbound. Cloud LLM providers need outbound access if enabled.

EC2, storage, network traffic and model usage can incur charges. This guide assumes a fresh instance; review changes before applying them to an existing server.

## 2. Connect and install prerequisites

SSH into your EC2 instance:

```bash
ssh -i /path/to/your-key.pem ubuntu@<EC2_PUBLIC_IP>
```

Verify the SSH host key through a trusted channel when connecting for the first time.

Run the following commands:

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip curl ca-certificates docker.io
sudo systemctl enable --now docker
sudo usermod -aG docker "$USER"
```

This uses Ubuntu's `docker.io` package on a fresh instance. On a host with an existing Docker installation, follow the [Docker installation documentation](https://docs.docker.com/engine/install/ubuntu/) instead of mixing packages.

**Security:** membership in the Docker group grants root-equivalent access to the host. Use a dedicated test instance and trusted account. Log out and reconnect so the group change takes effect:

```bash
exit
```

After reconnecting, verify:

```bash
python3 --version
docker version
```

If `docker version` reports a permissions error, check `groups` and reconnect after group membership is applied. Do not run the application as root.

## 3. Install kind and kubectl

The versions below are a matched example: kind v0.33.0 defaults to Kubernetes v1.37.0. kubectl must remain within one minor version of the control plane. These commands are for **x86_64**; consult the upstream links below for other architectures.

```bash
curl -fL -o kind-linux-amd64 https://github.com/kubernetes-sigs/kind/releases/download/v0.33.0/kind-linux-amd64
curl -fL -o kind-linux-amd64.sha256sum https://github.com/kubernetes-sigs/kind/releases/download/v0.33.0/kind-linux-amd64.sha256sum
sha256sum --check kind-linux-amd64.sha256sum
```

Continue only if the checksum reports `OK`:

```bash
sudo install -m 0755 kind-linux-amd64 /usr/local/bin/kind

curl -fL -o kubectl https://dl.k8s.io/release/v1.37.0/bin/linux/amd64/kubectl
curl -fL -o kubectl.sha256 https://dl.k8s.io/release/v1.37.0/bin/linux/amd64/kubectl.sha256
echo "$(cat kubectl.sha256)  kubectl" | sha256sum --check
```

Continue only if the kubectl checksum reports `OK`:

```bash
sudo install -m 0755 kubectl /usr/local/bin/kubectl
kind version
kubectl version --client
```

## 4. Create and verify a local test cluster

Run as the same Ubuntu user that will run K8sFixAgent:

```bash
kind create cluster --name k8sfix-test --wait 5m
kubectl config get-contexts
kubectl --context kind-k8sfix-test get nodes
```

Wait until the node is `Ready`. kind creates a kubeconfig for the local user, normally at `~/.kube/config`. It may update the current context; the examples below explicitly specify `kind-k8sfix-test` to avoid targeting another cluster.

**Important:** this generated kind kubeconfig is administrative and is acceptable only for this isolated disposable test cluster. Do not use cluster-admin credentials for a production deployment. Docker's group privileges and kind's test credentials are not production security boundaries.

## 5. Copy the application to EC2

If the project is already in a Git repository, clone it on the EC2 instance:

```bash
cd ~
git clone https://github.com/anikethulule/k8s-troubleshooting-agent.git k8sfixagent
cd k8sfixagent
```

If the project is not in Git, transfer the source files from your local machine using `scp` or another secure method. Ensure you have `app`, `frontend`, `docs`, `tests`, `requirements.txt`, `.env.example` and `README.md`.

Then set up the Python environment:

```bash
cd ~/k8sfixagent
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp .env.example .env
chmod 600 .env
```

By default, `LLM_PROVIDER=none` disables LLM features. If you need Gemini or another LLM, see [the Gemini guide](UBUNTU_GEMINI_GUIDE.md#4-configure-gemini) for `.env` configuration. An LLM is not required for the pod test below.

## 6. Start the app and open an SSH tunnel

On **Ubuntu EC2**, in the project directory:

```bash
.venv/bin/python -m uvicorn app.server:app --host 127.0.0.1 --port 8000
```

Leave this terminal running. The app must remain bound to loopback; **do not use `0.0.0.0` or access it through a public IP**.

From your **local computer**, establish an SSH tunnel in a new terminal:

```bash
ssh -i /path/to/your-key.pem -o ExitOnForwardFailure=yes -L 127.0.0.1:18000:127.0.0.1:8000 ubuntu@<EC2_PUBLIC_IP>
```

Replace the key path and EC2 public IP. Keep this connection open and browse to `http://127.0.0.1:18000` on your local computer. If local port 18000 is occupied, choose another local port in both the tunnel command and browser URL. The tunnel secures transport but does not add application authentication.

Select **kind-k8sfix-test** in the UI and refresh if it is missing.

## 7. Test a real image-pull failure

On Ubuntu, create a named test pod in the disposable cluster:

```bash
kubectl --context kind-k8sfix-test -n default run k8sfix-image-test --image=example.invalid/k8sfix-does-not-exist:v1 --restart=Never
kubectl --context kind-k8sfix-test -n default get pod k8sfix-image-test -w
```

After the status changes to `ErrImagePull` or `ImagePullBackOff`, press **Ctrl+C** to stop watching. Image pull can take time and requires registry/network access.

In the app, select `kind-k8sfix-test` and ask:

```text
Investigate pod k8sfix-image-test in namespace default
```

Compare its evidence with:

```bash
kubectl --context kind-k8sfix-test -n default describe pod k8sfix-image-test
```

The report should show the image-pull condition and related evidence. It must not claim whether a missing image, authorization or network problem is the confirmed underlying cause without evidence.

## 8. Troubleshooting and cleanup

- **No context:** run `kubectl config get-contexts` as the app user, confirm `kind-k8sfix-test` exists, then use the UI refresh button.
- **Python setup fails:** Python 3.11 is the minimum, not a required executable name. If `python3.11` is missing, check `python3 --version` is 3.11+ and use `python3 -m venv .venv`. If it reports missing `ensurepip`, install `python3-venv` and rerun virtual environment creation. Run `.venv/bin/python -m pip install -r requirements.txt` only after creation succeeds.
- **Cannot reach cluster:** check `docker ps`, `kind get clusters`, and `kubectl --context kind-k8sfix-test get nodes`. The kind API address is local to the EC2 host; the browser talks to the app through SSH, not directly to Kubernetes.
- **Browser cannot connect:** confirm Uvicorn is running, the SSH tunnel remains open, and your browser uses `http://127.0.0.1:18000`.
- **Model unavailable:** verify `.env`, provider credentials and data-sharing setting, then restart Uvicorn. Rules-only pod reports work with `LLM_PROVIDER=none`.

When finished, stop Uvicorn with **Ctrl+C** and close the tunnel. To remove **only this test pod and cluster**, after confirming their names:

```bash
kubectl --context kind-k8sfix-test -n default delete pod k8sfix-image-test
kind delete cluster --name k8sfix-test
```

Stop or terminate the EC2 instance when no longer needed, according to your organization's policies. Termination can delete data and is irreversible; check storage and backups first.

## References

- [kind quick start](https://kind.sigs.k8s.io/docs/user/quick-start/)
- [kubectl installation and version compatibility](https://kubernetes.io/docs/tasks/tools/install-kubectl-linux/)
- [Docker group security](https://docs.docker.com/engine/install/linux-postinstall/)
