"""Quick win features: Event Timeline, Auto-Fix Suggestions, Remediation Library."""

from datetime import datetime, timezone
from typing import Any


# ============================================================================
# FEATURE #1: EVENT TIMELINE / HISTORY
# ============================================================================

def build_event_timeline(evidence: list[dict[str, str]]) -> dict[str, Any]:
    """
    Build a chronological event timeline from investigation evidence.
    
    Returns a timeline with:
    - Sorted events by timestamp
    - State transitions
    - Pod uptime calculation
    - Restart frequency analysis
    """
    events_with_time = []
    
    for item in evidence:
        timestamp_str = item.get("timestamp", "")
        source = item.get("source", "")
        detail = item.get("detail", "")
        
        if timestamp_str:
            try:
                timestamp = datetime.fromisoformat(timestamp_str.replace("Z", "+00:00"))
                events_with_time.append({
                    "timestamp": timestamp,
                    "time_str": timestamp.strftime("%Y-%m-%d %H:%M:%S UTC"),
                    "source": source,
                    "detail": detail,
                    "id": item.get("id", "")
                })
            except (ValueError, AttributeError):
                events_with_time.append({
                    "timestamp": datetime.now(timezone.utc),
                    "time_str": timestamp_str or "Unknown time",
                    "source": source,
                    "detail": detail,
                    "id": item.get("id", "")
                })
    
    # Sort by timestamp
    events_with_time.sort(key=lambda x: x["timestamp"])
    
    # Analyze restart patterns
    restart_count = 0
    restart_times = []
    for event in events_with_time:
        if "restart" in event["detail"].lower():
            restart_count += 1
            restart_times.append(event["timestamp"])
    
    # Calculate uptime if we have timestamps
    uptime_info = ""
    if events_with_time:
        first_event = events_with_time[0]["timestamp"]
        last_event = events_with_time[-1]["timestamp"]
        duration = last_event - first_event
        uptime_info = f"Timeline span: {duration.total_seconds() / 3600:.1f} hours"
    
    # Build restart frequency
    restart_frequency = ""
    if len(restart_times) > 1:
        time_diffs = []
        for i in range(1, len(restart_times)):
            diff = (restart_times[i] - restart_times[i-1]).total_seconds() / 60
            time_diffs.append(diff)
        if time_diffs:
            avg_diff = sum(time_diffs) / len(time_diffs)
            restart_frequency = f"Average restart interval: {avg_diff:.1f} minutes"
    
    return {
        "timeline": [
            {
                "time": e["time_str"],
                "event": e["source"],
                "details": e["detail"][:200],
                "id": e["id"]
            }
            for e in events_with_time
        ],
        "summary": {
            "total_events": len(events_with_time),
            "restart_count": restart_count,
            "uptime": uptime_info,
            "restart_frequency": restart_frequency
        }
    }


# ============================================================================
# FEATURE #2: AUTO-FIX SUGGESTIONS
# ============================================================================

AUTOFIX_LIBRARY = {
    "IMAGE_PULL": {
        "quick_fixes": [
            {
                "title": "Fix Typo in Image Name",
                "command": "kubectl set image deployment/<deployment-name> <container>=<correct-image> -n <namespace>",
                "safety": "SAFE",
                "description": "If the image name has a typo (e.g., 'nginxw' instead of 'nginx'), correct it here."
            },
            {
                "title": "Create Image Pull Secret",
                "command": "kubectl create secret docker-registry <secret-name> --docker-server=<registry> --docker-username=<user> --docker-password=<pass> -n <namespace>",
                "safety": "CAUTION",
                "description": "For private registries, create credentials and reference in pod spec: imagePullSecrets: [{name: <secret-name>}]"
            },
            {
                "title": "Check Image Availability",
                "command": "docker pull <image-name>:<tag>",
                "safety": "SAFE",
                "description": "Verify the image exists locally first before troubleshooting the pod."
            }
        ]
    },
    "CRASH_LOOP": {
        "quick_fixes": [
            {
                "title": "Check Pod Logs",
                "command": "kubectl logs <pod-name> -n <namespace> --tail=50",
                "safety": "SAFE",
                "description": "View the most recent 50 lines of logs to see why the container is crashing."
            },
            {
                "title": "Check Previous Logs",
                "command": "kubectl logs <pod-name> -n <namespace> --previous --tail=50",
                "safety": "SAFE",
                "description": "View logs from the previous crashed container instance."
            },
            {
                "title": "Inspect Pod Events",
                "command": "kubectl describe pod <pod-name> -n <namespace>",
                "safety": "SAFE",
                "description": "Get detailed pod information and recent events that led to the crash."
            },
            {
                "title": "Increase Restart Delay",
                "command": "kubectl patch pod <pod-name> -p '{\"spec\":{\"restartPolicy\":\"Never\"}}' -n <namespace>",
                "safety": "CAUTION",
                "description": "Temporarily prevent automatic restarts to debug the issue without interference."
            }
        ]
    },
    "OOM_KILLED": {
        "quick_fixes": [
            {
                "title": "Increase Memory Limit",
                "command": "kubectl set resources deployment <deployment-name> -n <namespace> --limits=memory=2Gi",
                "safety": "SAFE",
                "description": "Increase the memory limit if the pod legitimately needs more RAM."
            },
            {
                "title": "Check Memory Usage",
                "command": "kubectl top pod <pod-name> -n <namespace>",
                "safety": "SAFE",
                "description": "View current memory usage to understand how much more you need to allocate."
            },
            {
                "title": "Check for Memory Leaks",
                "command": "kubectl logs <pod-name> -n <namespace> | grep -i 'memory\\|leak'",
                "safety": "SAFE",
                "description": "Look for memory leak warnings in the application logs."
            },
            {
                "title": "Reduce Memory Request",
                "command": "kubectl set resources deployment <deployment-name> -n <namespace> --requests=memory=512Mi",
                "safety": "CAUTION",
                "description": "Lower memory requests if limits are correct but node is overloaded."
            }
        ]
    },
    "PENDING": {
        "quick_fixes": [
            {
                "title": "Check Node Resources",
                "command": "kubectl describe nodes | grep -A 10 'Allocated resources'",
                "safety": "SAFE",
                "description": "See if any nodes have enough resources for the pod to schedule."
            },
            {
                "title": "Check Pod Events",
                "command": "kubectl describe pod <pod-name> -n <namespace>",
                "safety": "SAFE",
                "description": "Look for 'FailedScheduling' events that explain why the pod isn't being scheduled."
            },
            {
                "title": "Lower Pod Resource Requests",
                "command": "kubectl set resources pod <pod-name> -n <namespace> --requests=cpu=100m,memory=128Mi",
                "safety": "CAUTION",
                "description": "Reduce requests to make it easier to fit on available nodes."
            },
            {
                "title": "Add Node or Scale Out",
                "command": "kubectl scale nodes --replicas=3 (or add a new node)",
                "safety": "CAUTION",
                "description": "If no nodes have space, you may need to add more resources to the cluster."
            }
        ]
    },
    "POD_NOT_READY": {
        "quick_fixes": [
            {
                "title": "Check Readiness Probe",
                "command": "kubectl describe pod <pod-name> -n <namespace>",
                "safety": "SAFE",
                "description": "Review the readiness probe configuration and see failure reasons."
            },
            {
                "title": "Check Health Endpoint",
                "command": "kubectl exec <pod-name> -n <namespace> -- curl http://localhost:8080/health",
                "safety": "SAFE",
                "description": "Manually test the health/readiness endpoint from inside the pod."
            },
            {
                "title": "Increase Readiness Timeout",
                "command": "kubectl patch pod <pod-name> -p '{\"spec\":{\"containers\":[{\"name\":\"<container>\",\"readinessProbe\":{\"initialDelaySeconds\":30}}]}}' -n <namespace>",
                "safety": "SAFE",
                "description": "Give the application more time to become ready on startup."
            },
            {
                "title": "View Pod Logs",
                "command": "kubectl logs <pod-name> -n <namespace> --follow",
                "safety": "SAFE",
                "description": "Follow real-time logs to see what's preventing the pod from becoming ready."
            }
        ]
    },
    "CONTAINER_FAILED": {
        "quick_fixes": [
            {
                "title": "Get Exit Code Meaning",
                "command": "kubectl describe pod <pod-name> -n <namespace> | grep 'Exit Code'",
                "safety": "SAFE",
                "description": "Common codes: 1=general error, 127=command not found, 137=killed (OOM/CPU)"
            },
            {
                "title": "Check Previous Logs",
                "command": "kubectl logs <pod-name> -n <namespace> --previous",
                "safety": "SAFE",
                "description": "Review logs from the failed container run."
            },
            {
                "title": "Check Environment Variables",
                "command": "kubectl exec <pod-name> -n <namespace> -- env | sort",
                "safety": "SAFE",
                "description": "Verify all required environment variables are set correctly."
            },
            {
                "title": "Test Local Execution",
                "command": "docker run --rm -it <image-name> /bin/sh",
                "safety": "SAFE",
                "description": "Run the image locally to test if it starts successfully."
            }
        ]
    },
    "CONTAINER_WAITING": {
        "quick_fixes": [
            {
                "title": "Check Init Containers",
                "command": "kubectl describe pod <pod-name> -n <namespace>",
                "safety": "SAFE",
                "description": "Verify init containers are completing successfully first."
            },
            {
                "title": "Check Dependencies",
                "command": "kubectl get service -n <namespace>",
                "safety": "SAFE",
                "description": "Verify dependent services are running before the main container starts."
            },
            {
                "title": "Increase Init Container Timeout",
                "command": "kubectl patch pod <pod-name> -p '{\"spec\":{\"activeDeadlineSeconds\":300}}' -n <namespace>",
                "safety": "SAFE",
                "description": "Give init containers more time if they're doing slow operations."
            }
        ]
    }
}


def get_autofix_suggestions(category: str, pod_name: str, namespace: str, 
                           deployment_name: str = "") -> dict[str, Any]:
    """
    Get auto-fix suggestions for a specific incident category.
    
    Returns kubectl commands, safety levels, and descriptions.
    """
    if category not in AUTOFIX_LIBRARY:
        return {
            "category": category,
            "suggestions": [],
            "note": "No specific fixes available for this incident type. Review pod logs and events."
        }
    
    fixes = AUTOFIX_LIBRARY[category]["quick_fixes"]
    
    # Replace placeholders in commands
    for fix in fixes:
        cmd = fix["command"]
        cmd = cmd.replace("<pod-name>", pod_name)
        cmd = cmd.replace("<namespace>", namespace)
        if deployment_name:
            cmd = cmd.replace("<deployment-name>", deployment_name)
        fix["command"] = cmd
    
    return {
        "category": category,
        "incident_type": f"INCIDENT_{category}",
        "suggestions": fixes,
        "note": f"Found {len(fixes)} suggested fixes for {category} incidents."
    }


# ============================================================================
# FEATURE #3: REMEDIATION LIBRARY
# ============================================================================

REMEDIATION_LIBRARY = {
    "IMAGE_PULL": {
        "description": "Container image cannot be pulled from registry",
        "common_causes": [
            "Typo in image name or registry URL",
            "Image doesn't exist in the registry",
            "Private registry credentials missing",
            "Registry is unreachable or down",
            "Image pull rate limit exceeded"
        ],
        "troubleshooting_steps": [
            "1. Verify image name: kubectl get pod <name> -o yaml | grep image",
            "2. Test pull locally: docker pull <image>:<tag>",
            "3. Check registry access: kubectl logs <pod> | grep -i pull",
            "4. Verify imagePullSecrets are configured",
            "5. Check for rate limits from public registries (Docker Hub, ECR, etc.)"
        ],
        "best_practices": [
            "Always use specific image tags, never rely on 'latest'",
            "Use private registries for production workloads",
            "Implement image pull policies: 'Always' or 'IfNotPresent'",
            "Pre-pull images on nodes to reduce startup time",
            "Monitor registry availability and credentials expiration"
        ],
        "links": [
            "https://kubernetes.io/docs/concepts/containers/images/#image-pull-policy",
            "https://kubernetes.io/docs/tasks/configure-pod-container/pull-image-private-registry/"
        ]
    },
    "CRASH_LOOP": {
        "description": "Container crashes repeatedly in a loop",
        "common_causes": [
            "Application errors or exceptions",
            "Missing configuration files or environment variables",
            "Database connectivity issues",
            "Dependency services not available",
            "Port or permission conflicts"
        ],
        "troubleshooting_steps": [
            "1. View recent logs: kubectl logs <pod> --tail=100",
            "2. Check previous logs: kubectl logs <pod> --previous",
            "3. Get pod details: kubectl describe pod <pod>",
            "4. Check restart count: kubectl get pod <pod> -o wide",
            "5. Set restartPolicy to 'Never' temporarily to freeze the pod for debugging"
        ],
        "best_practices": [
            "Implement health checks (liveness & readiness probes)",
            "Use init containers for pre-checks before main app starts",
            "Implement proper error handling and graceful shutdowns",
            "Log to stdout/stderr so kubectl logs captures everything",
            "Test container startup locally before deploying"
        ],
        "links": [
            "https://kubernetes.io/docs/tasks/configure-pod-container/configure-liveness-readiness-startup-probes/",
            "https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/#restart-policy"
        ]
    },
    "OOM_KILLED": {
        "description": "Container killed due to out-of-memory condition",
        "common_causes": [
            "Memory limit too low for application needs",
            "Memory leak in application code",
            "High peak memory usage patterns",
            "Cache not being cleared properly",
            "Too many processes or threads running"
        ],
        "troubleshooting_steps": [
            "1. Check memory usage: kubectl top pod <pod>",
            "2. Review limits: kubectl get pod <pod> -o yaml | grep -i memory",
            "3. Check previous state: kubectl logs <pod> --previous | tail -50",
            "4. Monitor over time: kubectl logs <pod> | grep -i memory",
            "5. Profile application memory usage in staging environment"
        ],
        "best_practices": [
            "Set memory requests and limits appropriately",
            "Use memory profiling tools in development",
            "Monitor memory trends over time",
            "Implement cache eviction policies",
            "Consider using multiple replicas instead of large instances",
            "Use Java/Python memory debugging for applications"
        ],
        "links": [
            "https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/",
            "https://kubernetes.io/docs/tasks/debug-application-cluster/resource-metrics-pipeline/"
        ]
    },
    "PENDING": {
        "description": "Pod cannot be scheduled on any node",
        "common_causes": [
            "Insufficient CPU/memory on available nodes",
            "Nodepool has no suitable nodes",
            "Pod scheduling constraints (nodeSelector, affinity)",
            "Persistent volume not available",
            "Resource quota exceeded"
        ],
        "troubleshooting_steps": [
            "1. Check pod events: kubectl describe pod <pod>",
            "2. See node resources: kubectl describe nodes | grep -A 5 Allocatable",
            "3. Check pod requests: kubectl get pod <pod> -o yaml | grep -i requests",
            "4. List nodes: kubectl get nodes",
            "5. Check resource quotas: kubectl describe quota -n <namespace>"
        ],
        "best_practices": [
            "Set appropriate resource requests and limits",
            "Use horizontal pod autoscaling to distribute load",
            "Consider cluster autoscaling for growth",
            "Use nodeSelector or affinity rules strategically",
            "Pre-create persistent volumes before pod deployment",
            "Monitor resource usage and plan capacity"
        ],
        "links": [
            "https://kubernetes.io/docs/concepts/scheduling-eviction/assign-pod-node/",
            "https://kubernetes.io/docs/tasks/run-application/horizontal-pod-autoscale/"
        ]
    },
    "POD_NOT_READY": {
        "description": "Pod is running but not ready to serve traffic",
        "common_causes": [
            "Readiness probe failing",
            "Application startup time too long",
            "Missing dependencies (database, cache, etc.)",
            "Health check endpoint not responding",
            "Port not listening on expected address"
        ],
        "troubleshooting_steps": [
            "1. Check conditions: kubectl get pod <pod> -o wide",
            "2. Describe pod: kubectl describe pod <pod>",
            "3. Check logs: kubectl logs <pod>",
            "4. Test endpoint: kubectl exec <pod> -- curl http://localhost:PORT/health",
            "5. Check probe config: kubectl get pod <pod> -o yaml | grep -A 10 readinessProbe"
        ],
        "best_practices": [
            "Implement proper readiness probes for startup timing",
            "Use startupProbe for apps that take time to initialize",
            "Ensure health check endpoints are robust",
            "Test health checks before deployment",
            "Increase initialDelaySeconds for slow-starting apps",
            "Monitor readiness metrics in production"
        ],
        "links": [
            "https://kubernetes.io/docs/tasks/configure-pod-container/configure-liveness-readiness-startup-probes/",
            "https://kubernetes.io/docs/tasks/debug-application-cluster/debug-pod-replication-controller/"
        ]
    },
    "CONTAINER_FAILED": {
        "description": "Container exited with non-zero exit code",
        "common_causes": [
            "Application error or unhandled exception",
            "Missing required dependencies",
            "Invalid configuration or arguments",
            "Resource constraints (disk space, file handles)",
            "Signal received (SIGTERM, SIGKILL)"
        ],
        "troubleshooting_steps": [
            "1. Check exit code: kubectl get pod <pod> -o yaml | grep exitCode",
            "2. Review logs: kubectl logs <pod> --previous",
            "3. Test container locally: docker run <image> <command>",
            "4. Check resource usage: kubectl logs <pod> | grep -i 'resource\\|disk\\|memory'",
            "5. Verify entry point: docker inspect <image> | grep -i 'entrypoint\\|cmd'"
        ],
        "best_practices": [
            "Exit with code 0 for successful exits",
            "Log all errors to stdout/stderr",
            "Implement comprehensive error handling",
            "Test container entry points locally",
            "Document expected exit codes",
            "Use health checks to detect failures early"
        ],
        "links": [
            "https://kubernetes.io/docs/tasks/debug-application-cluster/determine-reason-pod-failure/",
            "https://en.wikipedia.org/wiki/Exit_status"
        ]
    },
    "CONTAINER_WAITING": {
        "description": "Container is waiting to start or stuck in waiting state",
        "common_causes": [
            "Init containers not complete",
            "Waiting for dependencies",
            "PVC not bound",
            "Resource constraints",
            "Config or secrets missing"
        ],
        "troubleshooting_steps": [
            "1. Check pod events: kubectl describe pod <pod>",
            "2. Review waiting reason: kubectl get pod <pod> -o jsonpath='{.status.containerStatuses[0].state.waiting.reason}'",
            "3. Check init containers: kubectl logs <pod> -c init-<name>",
            "4. Verify dependencies: kubectl get pvc,service -n <namespace>",
            "5. Check resource availability: kubectl describe nodes | grep Allocatable"
        ],
        "best_practices": [
            "Use init containers for pre-startup checks",
            "Pre-create required PVCs",
            "Ensure dependency services are running",
            "Set appropriate resource requests",
            "Monitor init container logs",
            "Use startup probes for slow-starting apps"
        ],
        "links": [
            "https://kubernetes.io/docs/concepts/workloads/pods/init-containers/",
            "https://kubernetes.io/docs/concepts/storage/persistent-volumes/"
        ]
    }
}


def get_remediation_steps(category: str) -> dict[str, Any]:
    """
    Get detailed remediation steps for an incident category.
    
    Returns complete troubleshooting guide, best practices, and documentation links.
    """
    if category not in REMEDIATION_LIBRARY:
        return {
            "category": category,
            "description": "Unknown incident type",
            "common_causes": ["Unable to determine root cause for this category"],
            "troubleshooting_steps": ["Review pod events and logs for more details"],
            "best_practices": ["Consult Kubernetes documentation for this error state"],
            "documentation_links": ["https://kubernetes.io/docs/tasks/debug-application-cluster/"]
        }
    
    remedy = REMEDIATION_LIBRARY[category]
    return {
        "category": category,
        "incident_type": f"INCIDENT_{category}",
        "description": remedy["description"],
        "common_causes": remedy["common_causes"],
        "troubleshooting_steps": remedy["troubleshooting_steps"],
        "best_practices": remedy["best_practices"],
        "documentation_links": remedy["links"]
    }
