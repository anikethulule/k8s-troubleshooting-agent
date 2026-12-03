# K8sFixAgent: Kubernetes Investigation Agent

Standalone, **local development MVP** for read-only Kubernetes pod investigations. It supports Minikube or kind through a trusted kubeconfig. It is not production-ready or intended for public/network exposure.

## What works

- Select a kubeconfig context and ask in chat, for example `list pods in namespace default` or `investigate pod my-pod in namespace default`. Listing is limited to 50 pods in the named namespace; select a listed pod to prepare the next request.
- Collect pod state and up to 50 pod events. Previous container logs are optional, bounded and disabled by default.
- Recognize ImagePullBackOff/ErrImagePull, CrashLoopBackOff, OOMKilled and Pending. Unknown results are explicitly inconclusive.
- Investigate named deployments for unavailable replicas and named services for missing ready EndpointSlice endpoints. Deployment checks include conditions and up to 50 label-matching pods; service checks include up to 50 EndpointSlices. Pod checks also report failed, not-ready, and other waiting container states.
- See a structured report with evidence, limitations and suggested checks. No cluster modifications, secret reads, arbitrary commands or automatic remediation.
- Optional OpenAI, Gemini or local Ollama answers for general Kubernetes questions and explanations of pod investigations. With no provider configured, the deterministic report works without an LLM; general questions require one.

Live investigation supports **named pods, deployments and services**, and listing pods in a named namespace. Include the resource kind and name, namespace and selected context, for example `why is service api not reachable in namespace staging?` or `investigate deployment web in namespace default`. Local rules recognize common phrases; an enabled LLM can interpret additional phrasing but may fail, and its suggested kind and name must occur in the question. It does not investigate nodes or cluster-wide issues, test networking or DNS, or diagnose every Kubernetes issue. An inconclusive result does not mean the workload is healthy. General AI answers are guidance, not live cluster investigation. It does not assess service-level impact, remember previous questions, maintain conversation history, or support multi-user authentication.

## Local setup: Windows PowerShell

Prerequisites: Python 3.11+, a running Minikube or kind cluster, `kubectl`, and a trusted kubeconfig. Run these commands in this project folder:

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python -m uvicorn app.server:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000`, refresh and select a context, then ask `list pods in namespace default` or `investigate pod <name> in namespace <namespace>`. General questions do not require a cluster, but do require an enabled LLM. Verify cluster connectivity independently using `kubectl get pods -n default` before investigating.

The backend runs as your local OS user and uses your kubeconfig's credentials and exec plugins. Only use kubeconfigs and contexts you trust. For least privilege, configure the selected identity with namespace-scoped read-only `get/list` on pods, `get` on deployments and services, and `list` on events and EndpointSlices (`discovery.k8s.io`). Add `get` on `pods/log` only if logs are needed. If a supplementary read is denied, the report shows a limitation. Do not use a cluster-admin identity for production investigations.

## Ubuntu and AWS EC2

For step-by-step Ubuntu setup, Gemini configuration, and a disposable kind test cluster, see the [Ubuntu and Gemini guide](docs/UBUNTU_GEMINI_GUIDE.md). For EC2 instance setup and source transfer, see the [EC2 Ubuntu testing guide](docs/EC2_UBUNTU_TESTING.md).

## Optional LLM explanations

Default `LLM_PROVIDER=none` sends no data to an LLM. To enable one, edit `.env` and restart the server:

```dotenv
LLM_PROVIDER=ollama
ALLOW_LLM_DATA_SHARING=true
LLM_MODEL=llama3.2
```

Ollama must be running locally at `127.0.0.1:11434` with the model available. For OpenAI use `LLM_PROVIDER=openai` and `OPENAI_API_KEY`; for Gemini use `LLM_PROVIDER=gemini` and `GEMINI_API_KEY`. Optionally set a compatible `LLM_MODEL`. Model availability and billing depend on the provider. Keep `.env` private.

When enabled, the chosen provider receives the **question** for optional target interpretation, and for an investigation also the **incident category and short deterministic finding**. It does not receive raw events or logs. Questions may contain sensitive information; cloud providers process them according to their own policies. AI output is unverified and is never allowed to call tools; suggested targets are checked against the question and limited to the supported namespaced resource types. If explanation fails, the evidence-based report remains available with a visible limitation. If interpretation fails, retry with an explicit target. General answers clearly state that no cluster data was inspected.

## Verify

```powershell
.\.venv\Scripts\python -m pytest -q
```

For a real-cluster smoke test, create a disposable pod with an invalid image in a test namespace, then investigate that pod in the UI. Confirm the pod state and events against `kubectl describe pod`. Never run test workloads in a production cluster.

## Safety and limitations

Bind only to `127.0.0.1`; there is no login, tenant isolation, rate limiting, history or production audit. Local origin checks are not a substitute for authentication. Kubernetes events and logs can contain credentials or personal data: redaction is best-effort, and the report must be reviewed before sharing. Only enable log collection when authorized. Never expose this MVP to an untrusted network. Confidence is uncalibrated; severity and service impact remain unknown without additional context.
