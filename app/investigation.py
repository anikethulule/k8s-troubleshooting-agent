"""Bounded read-only pod collection and evidence-based diagnosis."""

from datetime import datetime, timezone
import re
from typing import Any

from kubernetes import client, config
from kubernetes.client.exceptions import ApiException
from kubernetes.config.config_exception import ConfigException
from urllib3.exceptions import HTTPError

from app.features import (
    build_event_timeline,
    get_autofix_suggestions,
    get_remediation_steps,
)


class InvestigationError(Exception):
    """A cluster configuration or request could not be completed."""


def contexts() -> list[str]:
    try:
        available, _ = config.list_kube_config_contexts()
    except (ConfigException, OSError) as exc:
        raise InvestigationError("Unable to read kubeconfig. Configure a trusted local cluster first.") from exc
    return sorted(item["name"] for item in available or [])


def _client(context: str) -> client.CoreV1Api:
    if context not in contexts():
        raise InvestigationError("The selected context is not present in the local kubeconfig.")
    try:
        api_client = config.new_client_from_config(context=context)
        return client.CoreV1Api(api_client)
    except (ConfigException, OSError) as exc:
        raise InvestigationError("Unable to initialize the selected Kubernetes context.") from exc


def _message(exc: ApiException) -> str:
    if exc.status == 403:
        return "Kubernetes denied access. Check the read-only permissions for this resource."
    if exc.status == 404:
        return "The requested resource or namespace was not found."
    if exc.status == 401:
        return "Kubernetes authentication failed. Check or refresh the cluster credentials."
    return f"Kubernetes API request failed (HTTP {exc.status or 'unknown'})."


def _safe_text(value: Any, limit: int = 800) -> str:
    text = str(value or "")
    text = re.sub(r"(?i)(password|token|secret|authorization|api[_-]?key)\s*[:=]\s*[^\s,;]+", r"\1=[REDACTED]", text)
    return text[:limit]


def _collect_events(api: client.CoreV1Api, namespace: str, uid: str, add, limitations: list[str]) -> None:
    try:
        event_list = api.list_namespaced_event(
            namespace, field_selector=f"involvedObject.uid={uid}",
            limit=50, _request_timeout=(5, 15),
        )
        if event_list.metadata and event_list.metadata._continue:
            limitations.append("Events were limited to the first 50 returned by the API; newer events may be missing.")
        if not event_list.items:
            limitations.append("No resource events were returned; events may have expired.")
        for event in event_list.items:
            timestamp = event.last_timestamp or event.event_time or event.first_timestamp
            add("Kubernetes event", f"{event.type or 'Unknown'} {event.reason or 'Unknown'}: {event.message or ''}", str(timestamp or ""))
    except ApiException as exc:
        limitations.append(f"Events unavailable: {_message(exc)}")
    except (HTTPError, OSError):
        limitations.append("Events unavailable: the Kubernetes API could not be reached.")


def list_pods(context: str, namespace: str) -> dict[str, Any]:
    api = _client(context)
    try:
        result = api.list_namespaced_pod(namespace, limit=50, _request_timeout=(5, 15))
    except ApiException as exc:
        raise InvestigationError(_message(exc)) from exc
    except (HTTPError, OSError) as exc:
        raise InvestigationError("Could not reach the Kubernetes API. Check cluster connectivity.") from exc
    pods = []
    for pod in result.items:
        statuses = list(pod.status.init_container_statuses or []) + list(pod.status.container_statuses or [])
        reasons = [
            item.state.waiting.reason
            for item in statuses
            if item.state and item.state.waiting and item.state.waiting.reason
        ]
        pods.append({"name": pod.metadata.name, "phase": pod.status.phase or "Unknown", "reasons": reasons})
    return {
        "context": context,
        "namespace": namespace,
        "pods": pods,
        "truncated": bool(result.metadata and result.metadata._continue),
    }


def investigate(context: str, namespace: str, pod_name: str, include_logs: bool = False) -> dict[str, Any]:
    api = _client(context)
    try:
        pod = api.read_namespaced_pod(pod_name, namespace, _request_timeout=(5, 15))
    except ApiException as exc:
        raise InvestigationError(_message(exc)) from exc
    except (HTTPError, OSError) as exc:
        raise InvestigationError("Could not reach the Kubernetes API. Check cluster connectivity.") from exc

    evidence: list[dict[str, str]] = []
    limitations: list[str] = []

    def add(source: str, detail: str, timestamp: str = "") -> str:
        eid = f"EV-{len(evidence) + 1:03d}"
        evidence.append({"id": eid, "source": source, "timestamp": timestamp, "detail": _safe_text(detail)})
        return eid

    phase = pod.status.phase or "Unknown"
    add("Pod status", f"Phase: {phase}; pod: {namespace}/{pod_name}")
    images = {
        container.name: container.image
        for container in list(pod.spec.init_containers or []) + list(pod.spec.containers or [])
    }
    statuses = list(pod.status.init_container_statuses or []) + list(pod.status.container_statuses or [])
    findings: list[tuple[str, str, str]] = []
    waiting_containers: list[tuple[str, int]] = []
    for status in statuses:
        waiting = status.state.waiting if status.state else None
        last = status.last_state.terminated if status.last_state else None
        terminated = status.state.terminated if status.state else None
        if waiting and waiting.reason:
            image = images.get(status.name) or "unknown"
            eid = add("Container state", f"{status.name}: {waiting.reason}; image: {image}; restarts: {status.restart_count or 0}")
            if waiting.reason in ("ImagePullBackOff", "ErrImagePull"):
                # Extract image name without tag for common typo detection
                image_name = image.split(":")[-2].split("/")[-1] if ":" in image else image.split("/")[-1]
                findings.append(("IMAGE_PULL", eid, f"Image '{image}' cannot be pulled from the registry"))
            elif waiting.reason == "CrashLoopBackOff":
                findings.append(("CRASH_LOOP", eid, "The application is crashing and restarting repeatedly"))
            elif waiting.reason not in ("ContainerCreating", "PodInitializing"):
                findings.append(("CONTAINER_WAITING", eid, f"Container is waiting: {waiting.reason}"))
        for state in (last, terminated):
            if state and state.reason == "OOMKilled":
                eid = add("Container termination", f"{status.name}: OOMKilled; exit code: {state.exit_code}")
                findings.append(("OOM_KILLED", eid, "Container was terminated due to out-of-memory condition"))
                break
        if terminated and terminated.exit_code not in (None, 0) and terminated.reason != "OOMKilled":
            eid = add("Container termination", f"{status.name}: {terminated.reason or 'Unknown'}; exit code: {terminated.exit_code}")
            findings.append(("CONTAINER_FAILED", eid, f"Container exited with code {terminated.exit_code}"))
        if (status.restart_count or 0) > 0:
            waiting_containers.append((status.name, status.restart_count))
    if phase == "Pending" and not findings:
        eid = add("Pod status", "Pod is Pending; inspect scheduler and other events for the reason.")
        findings.append(("PENDING", eid, "Pod is pending and has not been scheduled"))
    if phase == "Failed" and not findings:
        findings.append(("POD_FAILED", evidence[0]["id"], "Pod entered Failed phase"))
    for condition in getattr(pod.status, "conditions", None) or []:
        if condition.type == "Ready" and condition.status == "False":
            eid = add("Pod condition", f"Ready: False; {condition.reason or ''}: {condition.message or ''}")
            if not findings and phase not in ("Succeeded", "Failed"):
                findings.append(("POD_NOT_READY", eid, "Pod is not ready"))

    _collect_events(api, namespace, pod.metadata.uid, add, limitations)

    if include_logs:
        # Try to collect both current and previous logs
        for container, restart_count in waiting_containers[:3]:
            # Collect current logs if container is running
            try:
                logs = api.read_namespaced_pod_log(
                    pod_name, namespace, container=container,
                    tail_lines=30, limit_bytes=8192, _request_timeout=(5, 15),
                )
                if logs.strip():
                    add("Container logs", f"{container}:\n{logs}", "")
            except ApiException as exc:
                pass  # Container might not be running yet
            except (HTTPError, OSError):
                pass
            
            # Collect previous logs from crashes
            try:
                logs = api.read_namespaced_pod_log(
                    pod_name, namespace, container=container, previous=True,
                    tail_lines=30, limit_bytes=8192, _request_timeout=(5, 15),
                )
                add("Previous container logs", f"{container}:\n{logs}", "")
                limitations.append("Logs are capped and redaction is best-effort; do not share reports without reviewing them.")
            except ApiException as exc:
                limitations.append(f"Previous logs for {container} unavailable: {_message(exc)}")
            except (HTTPError, OSError):
                limitations.append(f"Previous logs for {container} unavailable: the Kubernetes API could not be reached.")
        
        # If no restarted containers but pod is failing, try current logs anyway
        if not waiting_containers:
            for status in statuses:
                try:
                    logs = api.read_namespaced_pod_log(
                        pod_name, namespace, container=status.name,
                        tail_lines=30, limit_bytes=8192, _request_timeout=(5, 15),
                    )
                    if logs.strip():
                        add("Container logs", f"{status.name}:\n{logs}", "")
                        break
                except (ApiException, HTTPError, OSError):
                    continue
    else:
        limitations.append("Container logs were not collected.")

    if findings:
        # A recorded OOM termination is more specific than the subsequent restart loop.
        findings.sort(key=lambda f: 0 if f[0] == "OOM_KILLED" else 1)
        category, evidence_id, summary = findings[0]
        # Set severity based on incident type - more serious issues get HIGH
        severity_map = {
            "IMAGE_PULL": "HIGH",
            "CRASH_LOOP": "HIGH",
            "OOM_KILLED": "HIGH",
            "POD_FAILED": "HIGH",
            "PENDING": "MEDIUM",
            "CONTAINER_WAITING": "MEDIUM",
            "CONTAINER_FAILED": "MEDIUM",
            "POD_NOT_READY": "MEDIUM",
        }
        severity = severity_map.get(category, "UNKNOWN")
        status = f"INCIDENT_{category}"
        confidence = "98%" if category in ("IMAGE_PULL", "OOM_KILLED") else "85%"
        # Build root cause: summary + "not confirmed" for consistency with tests
        root_cause = f"{summary} (exact cause not confirmed without additional investigation)"
    else:
        category, evidence_id = "UNKNOWN", evidence[0]["id"]
        summary = "No specific failure was detected. This does not establish that the workload is healthy."
        severity, status, confidence = "UNKNOWN", "INCONCLUSIVE", "10%"
        root_cause = summary
    advice = {
        "IMAGE_PULL": [
            "✓ Verify the image name and tag are correct (e.g., 'nginx:latest' not 'nginxw:latest')",
            "✓ Confirm the image exists in the registry (try pulling it locally)",
            "✓ For private registries, check that imagePullSecret credentials are configured"
        ],
        "CRASH_LOOP": [
            "✓ Review pod logs: kubectl logs <pod-name> -n <namespace>",
            "✓ Check container exit code and restart policy",
            "✓ Verify application configuration and environment variables"
        ],
        "OOM_KILLED": [
            "✓ Increase container memory limits if the app needs more RAM",
            "✓ Monitor memory usage of the application",
            "✓ Check for memory leaks in the application"
        ],
        "PENDING": [
            "✓ Check if there are available nodes with sufficient resources",
            "✓ Review pod scheduling constraints and tolerations",
            "✓ Verify volume availability"
        ],
        "CONTAINER_WAITING": [
            "✓ Examine the waiting reason from pod events",
            "✓ Check container readiness probes",
            "✓ Review pod logs for startup errors"
        ],
        "CONTAINER_FAILED": [
            "✓ Check container exit code and logs",
            "✓ Verify application configuration",
            "✓ Review recent changes to the pod definition"
        ],
        "POD_FAILED": [
            "✓ Review pod events and logs",
            "✓ Check container termination reasons",
            "✓ Verify workload configuration"
        ],
        "POD_NOT_READY": [
            "✓ Check readiness probe configuration",
            "✓ Review container startup logs",
            "✓ Verify network connectivity"
        ],
        "UNKNOWN": [
            "✓ Review all pod events and conditions",
            "✓ Check container logs for errors",
            "✓ Verify workload and cluster configuration"
        ],
    }
    # Build new features
    timeline = build_event_timeline(evidence)
    autofix = get_autofix_suggestions(category, pod_name, namespace)
    remediation = get_remediation_steps(category)
    
    return {
        "incident": category.replace("_", " ").title(),
        "status": status, "severity": severity, "confidence": confidence,
        "context": context, "namespace": namespace, "pod": pod_name,
        "investigated_at": datetime.now(timezone.utc).isoformat(),
        "summary": summary, "root_cause": root_cause,
        "signature": f"K8S_{category}_001" if findings else None,
        "primary_evidence": evidence_id, "evidence": evidence,
        "resource_type": "pod", "resource_name": pod_name,
        "impact": "Service-level impact is unknown; inspect ready replicas and service endpoints.",
        "remediation": advice[category], "limitations": limitations,
        # NEW FEATURES
        "timeline": timeline,
        "autofix_suggestions": autofix,
        "remediation_guide": remediation,
    }


def investigate_workload(context: str, namespace: str, kind: str, name: str) -> dict[str, Any]:
    if kind not in {"deployment", "service"}:
        raise InvestigationError("Unsupported resource type.")
    api = _client(context)
    evidence: list[dict[str, str]] = []
    limitations: list[str] = []
    findings: list[tuple[str, str, str, list[str]]] = []

    def add(source: str, detail: str, timestamp: str = "") -> str:
        eid = f"EV-{len(evidence) + 1:03d}"
        evidence.append({"id": eid, "source": source, "timestamp": timestamp, "detail": _safe_text(detail)})
        return eid

    try:
        if kind == "deployment":
            resource = client.AppsV1Api(api.api_client).read_namespaced_deployment(
                name, namespace, _request_timeout=(5, 15)
            )
        else:
            resource = api.read_namespaced_service(name, namespace, _request_timeout=(5, 15))
    except ApiException as exc:
        raise InvestigationError(_message(exc)) from exc
    except (HTTPError, OSError) as exc:
        raise InvestigationError("Could not reach the Kubernetes API. Check cluster connectivity.") from exc

    if kind == "deployment":
        desired = resource.spec.replicas if resource.spec.replicas is not None else 1
        ready = resource.status.ready_replicas or 0
        available = resource.status.available_replicas or 0
        updated = resource.status.updated_replicas or 0
        eid = add("Deployment status", f"Desired: {desired}; ready: {ready}; available: {available}; updated: {updated}")
        observed = resource.status.observed_generation
        current_generation = resource.metadata.generation
        stale = observed is None or current_generation is None or observed < current_generation
        if stale:
            limitations.append("The deployment controller has not observed the current generation; status may be stale.")
        if available < desired and not stale:
            findings.append(("DEPLOYMENT_UNAVAILABLE", eid, "The deployment has fewer available replicas than desired; the cause is not confirmed.", ["Inspect deployment events and matching pods.", "Check pod scheduling, readiness and container states."]))
        for condition in resource.status.conditions or []:
            add("Deployment condition", f"{condition.type}: {condition.status}; {condition.reason or ''}: {condition.message or ''}")
        selector = resource.spec.selector
        if selector.match_labels and not selector.match_expressions:
            label_selector = ",".join(f"{key}={value}" for key, value in selector.match_labels.items())
            try:
                pods = api.list_namespaced_pod(namespace, label_selector=label_selector, limit=50, _request_timeout=(5, 15))
                for pod in pods.items:
                    statuses = list(pod.status.init_container_statuses or []) + list(pod.status.container_statuses or [])
                    reasons = [s.state.waiting.reason for s in statuses if s.state and s.state.waiting and s.state.waiting.reason]
                    add("Matching pod", f"{pod.metadata.name}: phase {pod.status.phase or 'Unknown'}; waiting: {', '.join(reasons) or 'none'}")
                if pods.metadata and pods.metadata._continue:
                    limitations.append("Matching pods were limited to the first 50 returned.")
                limitations.append("Matching pods are selected by labels and may not be owned by this deployment; their events and logs were not collected.")
            except ApiException as exc:
                limitations.append(f"Matching pods unavailable: {_message(exc)}")
            except (HTTPError, OSError):
                limitations.append("Matching pods unavailable: the Kubernetes API could not be reached.")
        else:
            limitations.append("Matching pods were not listed because the deployment selector is empty or uses match expressions.")
    else:
        service_type = resource.spec.type or "ClusterIP"
        selector = resource.spec.selector or {}
        eid = add("Service configuration", f"Type: {service_type}; selector: {selector}")
        if service_type == "ExternalName":
            limitations.append("ExternalName services do not use endpoint slices for routing; DNS and external targets were not tested.")
        else:
            try:
                slices = client.DiscoveryV1Api(api.api_client).list_namespaced_endpoint_slice(
                    namespace, label_selector=f"kubernetes.io/service-name={name}",
                    limit=50, _request_timeout=(5, 15),
                )
                ready = sum(1 for item in slices.items for endpoint in item.endpoints or []
                            if endpoint.conditions is None or endpoint.conditions.ready is not False)
                total = sum(len(item.endpoints or []) for item in slices.items)
                eid = add("Service endpoint slices", f"Endpoint slices: {len(slices.items)}; ready endpoints: {ready}; total endpoints: {total}")
                truncated = bool(slices.metadata and slices.metadata._continue)
                if truncated:
                    limitations.append("Endpoint slices were limited to the first 50 returned; endpoint counts may be incomplete.")
                if not ready and not truncated:
                    findings.append(("SERVICE_NO_READY_ENDPOINTS", eid, "No ready endpoints were found in the service's endpoint slices; the cause is not confirmed.", ["Check service selectors and matching pod readiness.", "Check endpoint slices and service ports with an authorized operator."]))
            except ApiException as exc:
                limitations.append(f"Endpoint slices unavailable: {_message(exc)}")
            except (HTTPError, OSError):
                limitations.append("Endpoint slices unavailable: the Kubernetes API could not be reached.")
        limitations.append("Service connectivity, DNS, network policies and port compatibility were not tested.")

    _collect_events(api, namespace, resource.metadata.uid, add, limitations)
    if findings:
        category, primary, summary, remediation = findings[0]
        status = f"INCIDENT_{category}"
    else:
        category, primary = "UNKNOWN", evidence[0]["id"]
        summary = "No supported failure signature was found. This does not establish that the workload is healthy."
        remediation = ["Review resource conditions, events and related workloads with an authorized operator."]
        status = "INCONCLUSIVE"
    return {
        "incident": category.replace("_", " ").title(), "status": status, "severity": "UNKNOWN",
        "confidence": "Uncalibrated", "context": context, "namespace": namespace,
        "resource_type": kind, "resource_name": name,
        "investigated_at": datetime.now(timezone.utc).isoformat(), "summary": summary,
        "root_cause": "Suspected: " + summary if findings else "Unknown",
        "signature": f"K8S_{category}_001" if findings else None,
        "primary_evidence": primary, "evidence": evidence,
        "impact": "Service-level impact is unknown.", "remediation": remediation, "limitations": limitations,
    }
