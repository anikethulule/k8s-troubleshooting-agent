# Run K8sFixAgent on Ubuntu with Gemini

This guide walks through installing the app on Ubuntu, configuring a Gemini API key, creating a disposable Kubernetes test cluster, and testing both general AI answers and live pod investigations.

**Important:** K8sFixAgent is a local testing MVP, not a production service. It has no login or multi-user isolation. Keep it bound to `127.0.0.1`; do not expose port 8000 publicly. Use only a trusted kubeconfig and a disposable test cluster.

## What you need

- Ubuntu 24.04 LTS, x86_64, with Python 3.11 or newer, internet access and `sudo` access.
- The K8sFixAgent project files. This is a separate project from VoiceOps.
- A Gemini API key for the Gemini API, available from [Google AI Studio](https://aistudio.google.com/apikey). Review Google's [API key instructions](https://ai.google.dev/gemini-api/docs/api-key), model availability, quotas and billing for your account.
- For live Kubernetes testing: a trusted, running cluster and `kubectl`. The optional steps below create a disposable kind cluster using Docker.
- On a remote Ubuntu machine: SSH access from your own computer. For an EC2 instance, allow SSH only from your IP; do not open port 8000 in the security group.

The commands below run in an **Ubuntu terminal** unless marked otherwise. Replace examples such as `<EC2_PUBLIC_IP>` with your own values; do not type the angle brackets.

## 1. Put the project on Ubuntu

Copy the **K8sFixAgent project directory** to Ubuntu using your organization's approved transfer method, or clone it if you have published it to a Git repository. The directory must contain `app`, `frontend`, `requirements.txt` and `.env.example`.

If your files are on Windows and Ubuntu is on EC2, the [EC2 guide, section 5](EC2_UBUNTU_TESTING.md#5-copy-the-application-to-ec2) shows how to transfer a source-only archive without copying `.env` or your Windows virtual environment. Its commands assume this project is at the Windows path shown in that guide; adjust it if necessary.

For the rest of this guide, assume the project is in `~/k8sfixagent`. Change the path below if you copied it somewhere else:

```bash
cd ~/k8sfixagent
ls
```

Confirm that the listed files include `requirements.txt` and `.env.example`. Stay in this project directory for the commands in sections 2, 4 and 5.

## 2. Install Python dependencies

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip
python3 --version
```

The version must be 3.11 or newer. Use `python3`, not `python3.11`: 3.11 is the minimum version, not a required executable name. Ubuntu may provide a newer default Python. Create an isolated virtual environment and install the app's dependencies:

```bash
cd ~/k8sfixagent
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

The commands use `.venv/bin/python` directly, so you do not need to activate the virtual environment. Run the app as your regular user, not with `sudo`.

## 3. Prepare Kubernetes for live tests

**Already have a trusted test cluster?** Run `kubectl config get-contexts` and `kubectl --context <your-context> get nodes` as the same Ubuntu user who will run the app. If both succeed, skip to section 4. General Gemini questions work without a cluster.

Otherwise, the following creates a **disposable kind cluster** on this Ubuntu machine. It uses Docker and downloads container images, so allow enough disk space and outbound network access. On EC2, see the [EC2 guide](EC2_UBUNTU_TESTING.md#1-create-a-test-instance) for example sizing and firewall setup.

### 3.1 Install Docker

For a fresh Ubuntu installation:

```bash
sudo apt update
sudo apt install -y curl ca-certificates docker.io
sudo systemctl enable --now docker
sudo usermod -aG docker "$USER"
```

Docker group membership grants **root-equivalent access** to the host. Use a dedicated test machine and a trusted account. If Docker is already installed, follow the [official Docker instructions](https://docs.docker.com/engine/install/ubuntu/) rather than mixing installations.

Log out and reconnect or sign back in to apply the group change. Then check:

```bash
groups
docker version
```

If `docker version` shows a permissions error, make sure `docker` appears in `groups` and reconnect. Do not solve this by running the app as root.

### 3.2 Install kind and kubectl

These commands are for **x86_64**. They install kind v0.33.0 and kubectl v1.37.0. For other CPU architectures, use the [kind](https://kind.sigs.k8s.io/docs/user/quick-start/) and [kubectl](https://kubernetes.io/docs/tasks/tools/install-kubectl-linux/) instructions instead.

```bash
cd ~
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

Continue only if the checksum reports `OK`:

```bash
sudo install -m 0755 kubectl /usr/local/bin/kubectl
kind version
kubectl version --client
```

### 3.3 Create the test cluster

```bash
kind create cluster --name k8sfix-test --wait 5m
kubectl config get-contexts
kubectl --context kind-k8sfix-test get nodes
```

The node should show `Ready`. The kind context normally uses `~/.kube/config` and has **administrator access** to this disposable cluster. Creating the cluster may change your current context; the examples explicitly select `kind-k8sfix-test` to avoid targeting another cluster. Do not use this kubeconfig for production.

For an existing cluster, use a trusted context and namespace-scoped permissions: `get` and `list` on pods and events, plus `get` on `pods/log` only if previous logs are needed. EKS also requires working AWS credentials, networking and appropriate cluster authorization; those are outside this local test setup.

### 3.4 Minikube alternative

Use Minikube **instead of kind**, not alongside it on a small VM. Complete the Docker setup in section 3.1, then install Minikube using the [official installation instructions](https://minikube.sigs.k8s.io/docs/start/) and kubectl using the [official instructions](https://kubernetes.io/docs/tasks/tools/install-kubectl-linux/). Verify downloaded binary checksums before installation. Keep kubectl within one minor version of the cluster.

The following example uses Minikube v1.39.0 and Kubernetes v1.37.3 with 2 CPUs and 2 GiB of cluster memory on a VM with about 4 GiB total RAM. Leave memory available for Ubuntu and the app; a local LLM or larger workloads may require a larger VM.

```bash
minikube start --profile minikube --driver=docker --cpus=2 --memory=2048 --kubernetes-version=v1.37.3 --listen-address=127.0.0.1
minikube status --profile minikube
kubectl --context minikube wait --for=condition=Ready node/minikube --timeout=120s
kubectl --context minikube get pods -A
```

Run these as your regular user after reconnecting to apply Docker group membership. Minikube creates an administrative test kubeconfig for that user and changes the current context. Keep it confined to this disposable cluster; do not expose Kubernetes API ports or application port 8000 publicly.

Select **minikube** in the app. In sections 7 and 8, replace `--context kind-k8sfix-test` with `--context minikube`. Use `minikube stop --profile minikube` to stop the cluster without deleting it; run the start command again to resume. To permanently remove only this test cluster, use `minikube delete --profile minikube` instead of the kind delete command.

## 4. Configure Gemini

The application already supports Gemini; **no Python code change is needed**. By default, `.env.example` disables LLMs and data sharing.

1. In [Google AI Studio](https://aistudio.google.com/apikey), create or select a Gemini API key following the on-screen steps.
2. Keep the key private. Do not paste it in chat, screenshots, tickets, shell commands or Git. If it is exposed, revoke or rotate it through Google.
3. On Ubuntu, go back to the project folder. Create `.env` from the example **only if it does not already exist**:

   ```bash
   cd ~/k8sfixagent
   cp -n .env.example .env
   chmod 600 .env
   nano .env
   ```

4. Edit the file so it contains the following settings. Replace the placeholder with your actual key **inside the editor**:

   ```dotenv
   LLM_PROVIDER=gemini
   ALLOW_LLM_DATA_SHARING=true
   LLM_MODEL=gemini-2.5-flash
   GEMINI_API_KEY=PASTE_YOUR_GEMINI_API_KEY_HERE
   ```

   Keep only one active entry for each setting. In nano, press **Ctrl+O**, **Enter**, then **Ctrl+X** to save and exit. The `LLM_MODEL` line is optional; the application defaults to `gemini-2.5-flash` when it is omitted. Do not leave it empty. If your account cannot use that model, choose another Gemini model available to your account and supported by the Gemini API.

5. Restart the application after every `.env` change. Environment variables already set in the shell take precedence over `.env`; if settings do not appear to change, check for conflicting exported variables without printing their secret values.

**Data sharing:** `ALLOW_LLM_DATA_SHARING=true` explicitly enables sending the question to Google. For a live pod report, the incident category and a short deterministic finding are also sent; raw events and logs are not sent by the app. Questions themselves can contain sensitive information. Review your organization's policies and Google's data handling terms before enabling this, and use only non-sensitive test questions.

To disable the model later, set `LLM_PROVIDER=none` and `ALLOW_LLM_DATA_SHARING=false` in `.env`, then restart. Pod reports still work; general AI answers do not.

## 5. Start and open the application

On Ubuntu:

```bash
cd ~/k8sfixagent
.venv/bin/python -m uvicorn app.server:app --host 127.0.0.1 --port 8000
```

Leave this terminal open. Uvicorn should show that it is listening on `http://127.0.0.1:8000`.

- **Ubuntu with a local desktop:** open `http://127.0.0.1:8000` in its browser.
- **Remote Ubuntu or EC2:** leave the app running and open a **second terminal on your own computer**. For Windows PowerShell, for example:

  ```powershell
  ssh -i "C:\path\to\your-key.pem" -o ExitOnForwardFailure=yes -L 127.0.0.1:18000:127.0.0.1:8000 "ubuntu@<EC2_PUBLIC_IP>"
  ```

  Replace the key path, username and host as appropriate. Verify the SSH host key through a trusted channel. Keep the SSH connection open and browse to `http://127.0.0.1:18000` on your own computer. If local port 18000 is occupied, choose a different local port in both places. The tunnel secures transport but does not add authentication; people with access to your local port can use the app.

In the UI, the model status should show `gemini · configured, not verified`. This only means the settings are present; it does **not** prove the key or model works. The next step checks that.

## 6. Verify Gemini answers

In the chat, ask:

```text
What causes ImagePullBackOff?
```

You do not need to select a Kubernetes context for this question. A successful response is labelled **GENERAL GUIDANCE · AI GENERATED** and says that no cluster data was inspected. This checks an actual request to Gemini, unlike the model status label. Answers may be incorrect; review them before acting.

If you see a provider error, follow section 9. Provider availability, model access, quotas and charges depend on your Google account.

## 7. Test a live pod investigation

Use only the disposable kind cluster from section 3. In a separate Ubuntu terminal:

```bash
kubectl --context kind-k8sfix-test -n default run k8sfix-image-test --image=example.invalid/k8sfix-does-not-exist:v1 --restart=Never
kubectl --context kind-k8sfix-test -n default get pod k8sfix-image-test -w
```

Wait until the pod shows `ErrImagePull` or `ImagePullBackOff`, then press **Ctrl+C** to stop watching. Image-pull retries can take time.

In the app:

1. Under **Workspace settings**, refresh and select `kind-k8sfix-test`.
2. Ask `List pods in namespace default`. Select the test pod if it appears.
3. Send `Investigate pod k8sfix-image-test in namespace default`.
4. Review the report's summary, evidence, limitations and suggested checks. If Gemini succeeds, an **AI EXPLANATION · UNVERIFIED** section also appears. If it fails, the pod report remains available with a limitation.

Compare the evidence with Kubernetes directly:

```bash
kubectl --context kind-k8sfix-test -n default describe pod k8sfix-image-test
```

The report should identify an image-pull condition, but must not claim an exact cause without evidence. Previous container logs are optional, disabled by default, and can contain sensitive data. Redaction is best-effort; review reports before sharing.

## 8. Stop and clean up

Stop Uvicorn with **Ctrl+C** in its Ubuntu terminal and close the SSH tunnel if used. To remove the specific test pod and disposable cluster created above:

```bash
kubectl --context kind-k8sfix-test -n default delete pod k8sfix-image-test
kind delete cluster --name k8sfix-test
```

These commands delete the named resources. Do not run them against a cluster you need to keep. If using EC2, stop or terminate the instance according to your organization's policy; termination can permanently delete data.

## 9. Troubleshooting

| Problem | What to check |
| --- | --- |
| `python3.11: command not found`, then `.venv/bin/python: No such file or directory` | Use `python3 --version` to confirm Python is 3.11+, then run `python3 -m venv .venv`. Run the pip command only after virtual environment creation succeeds. |
| `python3 -m venv` fails | Install `python3-venv`, confirm Python is 3.11+, then rerun the command from the project directory. |
| Browser cannot connect | Check that Uvicorn is still running. On remote Ubuntu, check that the SSH tunnel is open and use `http://127.0.0.1:18000`, not the EC2 public IP. |
| `No context available` or unable to read kubeconfig | Run `kubectl config get-contexts` as the app user. Start the test cluster if needed, verify the kubeconfig is trusted and readable, and refresh the UI. General Gemini questions can still work without a cluster. |
| Cluster request fails | Check `docker ps`, `kind get clusters`, and `kubectl --context kind-k8sfix-test get nodes`. For other clusters, check connectivity, credentials and namespace permissions. |
| Model says `data sharing disabled` | Set `ALLOW_LLM_DATA_SHARING=true` only after reviewing the data-sharing note above, then restart Uvicorn. |
| `gemini explanation unavailable` or general question fails | Check the key, model name, account access, API quota/billing and outbound access to Google's Gemini API. Verify `.env` was saved and restart Uvicorn. The UI's configured status does not validate the provider. The app intentionally shows a generic provider error, so it may not identify the exact upstream failure. Never share the key while seeking help. |
| Pod not found or access denied | Verify the selected context, pod and namespace with `kubectl`, and check the identity's permissions. |
| Port already in use | Stop only your own previous app process or choose another port for Uvicorn and update the browser URL and SSH tunnel's remote port accordingly. |

## Current scope

Live operations currently support **listing pods in a named namespace** and **investigating named pods, deployments, and services**. The app recognizes specific prompt forms, not every possible question. It does not yet investigate nodes or an entire cluster.

**Supported investigations:**
- ✅ Pods: status, events, logs, restart patterns
- ✅ Deployments: replica status, pod matching
- ✅ Services: endpoints, connectivity checks
- ✅ Problem detection: ImagePull, CrashLoop, OOM, Pending, Not Ready, etc.

**Not supported:**
- ❌ Node investigations
- ❌ Cluster-wide diagnostics
- ❌ Networking and DNS testing
- ❌ Every Kubernetes issue (some require domain expertise)

General Gemini answers do not inspect your cluster. Findings and confidence are not guaranteed; verify evidence and recommendations before making changes.
