# K8sFixAgent: Kubernetes Investigation Agent

Standalone, **local development MVP** for read-only Kubernetes pod investigations. It supports Minikube or kind through a trusted kubeconfig. It is not production-ready or intended for public/network exposure.

---

## 🎯 All Features

### **Core Investigation Features**

#### 1. **Pod Investigation** 🔍
Investigate failing or unhealthy pods with detailed analysis
- Detects pod status and phase
- Collects pod events (up to 50)
- Analyzes container state
- Checks pod readiness
- Collects container logs (optional)

**Sample Prompts**:
- `investigate pod nginx-test in namespace default`
- `what is wrong with pod my-app in namespace staging`
- `why is pod crash-loop-pod failing in namespace default`

---

#### 2. **Deployment Investigation** 📦
Check deployment status and replica readiness
- Verifies desired vs ready replicas
- Matches pods by deployment labels
- Checks deployment conditions
- Identifies unavailable replicas

**Sample Prompts**:
- `investigate deployment web in namespace default`
- `why is deployment api-server not healthy in namespace production`
- `check deployment status in namespace staging`

---

#### 3. **Service Investigation** 🌐
Analyze service endpoints and connectivity
- Checks service type (ClusterIP, NodePort, LoadBalancer, ExternalName)
- Validates endpoint readiness
- Checks EndpointSlice status
- Identifies missing ready endpoints

**Sample Prompts**:
- `investigate service api in namespace default`
- `why is service not reachable in namespace staging`
- `check service endpoints in namespace production`

---

#### 4. **Pod Listing** 📋
List all pods in a namespace
- Shows pod names and phases
- Displays pod status reasons
- Limits to 50 pods per namespace

**Sample Prompts**:
- `list pods in namespace default`
- `show me pods in namespace staging`
- `what pods are running in namespace kube-system`

---

### **Problem Detection Features**

#### 5. **ImagePull Error Detection** 🖼️
Identifies image pull failures
- Detects `ImagePullBackOff` status
- Detects `ErrImagePull` status
- Extracts image name and registry
- Suggests common causes

**Sample Prompts**:
- `why can't pod download image in namespace default`
- `investigate pod with image error in namespace staging`
- `pod stuck at ImagePullBackOff in namespace default`

---

#### 6. **Crash Loop Detection** 💥
Identifies containers crashing repeatedly
- Detects `CrashLoopBackOff` status
- Tracks restart counts
- Analyzes crash patterns
- Suggests troubleshooting steps

**Sample Prompts**:
- `why is pod restarting in namespace default`
- `investigate pod in CrashLoopBackOff in namespace staging`
- `pod keeps crashing what's wrong in namespace default`

---

#### 7. **Out-of-Memory Detection** 💾
Identifies memory exhaustion issues
- Detects `OOMKilled` status
- Shows previous logs
- Tracks memory-related failures
- Suggests memory limit increases

**Sample Prompts**:
- `pod OOMKilled what should I do in namespace default`
- `why is pod running out of memory in namespace staging`
- `investigate memory issues in pod in namespace default`

---

#### 8. **Pending Pod Detection** ⏳
Identifies pods stuck in Pending state
- Detects scheduling issues
- Checks node resources
- Analyzes pod constraints
- Suggests resource or node fixes

**Sample Prompts**:
- `why is pod pending in namespace default`
- `pod stuck in pending state namespace staging`
- `investigate pending pod in namespace default`

---

#### 9. **Pod Not Ready Detection** 🔴
Identifies unhealthy pods with failed readiness
- Checks Ready condition status
- Analyzes readiness probe failures
- Tracks container readiness
- Suggests probe configuration fixes

**Sample Prompts**:
- `pod not ready why in namespace default`
- `why is pod failing readiness check in namespace staging`
- `investigate not ready pod in namespace default`

---

#### 10. **Container Failed Detection** ❌
Identifies failed containers
- Detects non-zero exit codes
- Shows exit code and reason
- Analyzes termination status
- Suggests debugging steps

**Sample Prompts**:
- `container exited with error in namespace default`
- `why did container fail in pod in namespace staging`
- `investigate failed container in namespace default`

---

### **Event & Logging Features**

#### 11. **Kubernetes Event Collection** 📅
Gathers pod lifecycle events
- Collects up to 50 recent events
- Shows event type and reason
- Displays timestamps
- Identifies permission limitations

**Sample Prompts**:
- `show me events for pod in namespace default`
- `what events happened to pod in namespace staging`

---

#### 12. **Container Log Collection** 📝
Retrieves container logs for debugging
- Current logs from running containers
- Previous logs from crashed containers
- Bounded output (8KB max)
- Tail last 30 lines
- Automatic redaction of sensitive data

**Sample Prompts**:
- `show logs for pod in namespace default`
- `get pod logs with errors in namespace staging`
- `what are the previous logs in namespace default`

---

### **Analysis Features**

#### 13. **Event Timeline** 📊
Chronological view of pod events
- Sorted events by timestamp
- Timeline summary statistics
- Restart pattern analysis
- Uptime calculations

**Sample Prompts**:
- `show event timeline for pod in namespace default`
- `what's the restart history of pod in namespace staging`

---

#### 14. **Auto-Fix Suggestions** 🔧
kubectl commands to fix detected issues
- 26 total suggestions across 7 incident types
- Safety classification (SAFE/CAUTION/DANGEROUS)
- Ready-to-copy commands
- Clear descriptions

**Incident Types Covered**:
- IMAGE_PULL (3 fixes)
- CRASH_LOOP (4 fixes)
- OOM_KILLED (4 fixes)
- PENDING (4 fixes)
- POD_NOT_READY (4 fixes)
- CONTAINER_FAILED (4 fixes)
- CONTAINER_WAITING (3 fixes)

**Sample Prompts**:
- `how do I fix this pod error in namespace default`
- `give me kubectl commands to fix pod in namespace staging`
- `what can I do to resolve pod issue in namespace default`

---

#### 15. **Remediation Library** 📚
Complete troubleshooting guides
- Common causes for each incident
- Step-by-step troubleshooting procedures
- Best practices
- Official Kubernetes documentation links

**Sample Prompts**:
- `how do I troubleshoot pod in namespace default`
- `what are best practices for pod debugging in namespace staging`
- `explain why pod is failing in namespace default`

---

### **AI-Powered Features** (Optional)

#### 16. **LLM-Based Explanations** 🤖
AI explanations for Kubernetes issues
- Works with OpenAI, Gemini, or Ollama
- Explains investigation results
- Answers general Kubernetes questions
- Interprets complex questions

**Sample Prompts**:
- `what does CrashLoopBackOff mean`
- `explain pod readiness probes`
- `how do I debug Kubernetes pod issues`
- `what are best practices for pod resources`

---

## Usage Examples

### Quick Start
1. Select Kubernetes context from dropdown
2. Ask a question or type a command
3. See structured investigation report

### Example 1: Failing Pod
```
User: "investigate pod nginx-test in namespace default"
Bot Response:
- Pod Status: Pending
- Root Cause: Image 'nginxw:latest' not found
- Severity: HIGH
- Evidence: 5 events collected
- Auto-Fixes: 3 options (fix typo, create secret, verify image)
- Best Practices: Use specific image tags
```

### Example 2: Multiple Pods
```
User: "list pods in namespace default"
Bot Response:
- Shows 50 pods with their status
- Highlights failing pods
- Ready for follow-up investigation
```

### Example 3: Deployment Check
```
User: "investigate deployment api in namespace staging"
Bot Response:
- Deployment Status
- Replica Count (desired vs ready)
- Associated Pods
- Any failures detected
- Suggested fixes
```

### Example 4: General Question
```
User: "what is ImagePullBackOff"
Bot Response (if LLM enabled):
- Clear explanation
- Common causes
- How to fix it
- Best practices
```

---

## What Works

- Select a kubeconfig context and ask in chat
- Collect pod state and up to 50 pod events
- Recognize ImagePullBackOff/ErrImagePull, CrashLoopBackOff, OOMKilled, Pending, and other failures
- Investigate named deployments and services
- Get event timelines, auto-fix suggestions, and remediation guides
- See structured reports with evidence, limitations and suggested checks
- Optional OpenAI, Gemini or local Ollama AI explanations

Live investigation supports **named pods, deployments and services**, and listing pods in a named namespace. Include the resource kind and name, namespace and selected context. It does not investigate nodes or cluster-wide issues, test networking or DNS, or diagnose every Kubernetes issue. An inconclusive result does not mean the workload is healthy.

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

### Quick Test Scenarios

For a real-cluster smoke test, test various failure modes. Here are ready-to-use test pods:

#### Test 1: ImagePullBackOff (Image Not Found)
```bash
kubectl run image-pull-test --image=invalid-image:nonexistent -n default
sleep 10
# Then investigate: "investigate pod image-pull-test in namespace default"
```

#### Test 2: CrashLoopBackOff (Crashing Container)
```bash
kubectl apply -f - <<'EOF'
apiVersion: v1
kind: Pod
metadata:
  name: crash-test
  namespace: default
spec:
  containers:
  - name: app
    image: alpine:latest
    command: ["/bin/sh", "-c"]
    args: ["echo 'Crashing'; exit 1"]
  restartPolicy: Always
EOF
sleep 5
# Then investigate: "why is pod crash-test failing in namespace default"
```

#### Test 3: OOMKilled (Memory Exhaustion) ⭐
```bash
kubectl apply -f - <<'EOF'
apiVersion: v1
kind: Pod
metadata:
  name: oomkilled-test
  namespace: default
spec:
  containers:
  - name: memory-hog
    image: polinux/stress
    args: ["stress", "--vm", "1", "--vm-bytes", "256M", "--vm-hang", "30"]
    resources:
      limits:
        memory: "128Mi"
      requests:
        memory: "64Mi"
  restartPolicy: OnFailure
EOF
sleep 20  # Wait for OOMKilled to trigger
# Then investigate: "investigate pod oomkilled-test in namespace default"
# Expected bot response:
#   - Status: INCIDENT_OOM_KILLED
#   - Severity: HIGH
#   - Confidence: 98%
#   - Root Cause: Container was terminated due to out-of-memory condition
#   - Auto-fix suggestions to increase memory limits
```

#### Test 4: Pending Pod (Unscheduled)
```bash
kubectl apply -f - <<'EOF'
apiVersion: v1
kind: Pod
metadata:
  name: pending-test
  namespace: default
spec:
  containers:
  - name: app
    image: nginx:latest
  nodeSelector:
    disk: ssd  # This node doesn't exist
EOF
sleep 5
# Then investigate: "why is pod pending-test not running in namespace default"
```

Clean up test pods:
```bash
kubectl delete pod image-pull-test crash-test oomkilled-test pending-test -n default --ignore-not-found
```

Never run test workloads in a production cluster.

## Safety and limitations

Bind only to `127.0.0.1`; there is no login, tenant isolation, rate limiting, history or production audit. Local origin checks are not a substitute for authentication. Kubernetes events and logs can contain credentials or personal data: redaction is best-effort, and the report must be reviewed before sharing. Only enable log collection when authorized. Never expose this MVP to an untrusted network. Confidence is uncalibrated; severity and service impact remain unknown without additional context.
