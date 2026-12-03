from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest
from kubernetes.client.exceptions import ApiException

from app import investigation


def pod(phase="Running", reason=None, last_reason=None, restarts=0):
    waiting = NS(reason=reason) if reason else None
    terminated = NS(reason=last_reason, exit_code=137) if last_reason else None
    status = NS(
        name="app", restart_count=restarts,
        state=NS(waiting=waiting, terminated=None),
        last_state=NS(terminated=terminated),
    )
    return NS(
        metadata=NS(uid="pod-uid"),
        spec=NS(init_containers=[], containers=[NS(name="app", image="example:missing")]),
        status=NS(phase=phase, init_container_statuses=[], container_statuses=[status]),
    )


def fake_api(pod_obj, events=None):
    api = Mock()
    api.read_namespaced_pod.return_value = pod_obj
    api.list_namespaced_event.return_value = NS(items=events or [], metadata=NS(_continue=None))
    return api


def test_image_pull_evidence_and_unconfirmed_cause(monkeypatch):
    event = NS(type="Warning", reason="Failed", message="pull access denied", last_timestamp=None, event_time=None, first_timestamp=None)
    api = fake_api(pod(reason="ImagePullBackOff"), [event])
    monkeypatch.setattr(investigation, "_client", lambda context: api)
    result = investigation.investigate("kind-local", "default", "example")
    assert result["status"] == "INCIDENT_IMAGE_PULL"
    assert "not confirmed" in result["root_cause"]
    assert result["primary_evidence"] == "EV-002"
    assert "example:missing" in result["evidence"][1]["detail"]
    assert any("pull access denied" in item["detail"] for item in result["evidence"])
    assert result["severity"] == "HIGH"  # IMAGE_PULL is now HIGH severity
    api.read_namespaced_pod_log.assert_not_called()
    assert api.list_namespaced_event.call_args.kwargs["field_selector"] == "involvedObject.uid=pod-uid"


def test_oom_precedes_crash_loop_and_logs_are_bounded(monkeypatch):
    api = fake_api(pod(reason="CrashLoopBackOff", last_reason="OOMKilled", restarts=2))
    api.read_namespaced_pod_log.return_value = "token=abc failure"
    monkeypatch.setattr(investigation, "_client", lambda context: api)
    result = investigation.investigate("kind-local", "default", "example", include_logs=True)
    assert result["status"] == "INCIDENT_OOM_KILLED"
    assert any("token=[REDACTED]" in item["detail"] for item in result["evidence"])
    assert api.read_namespaced_pod_log.call_args.kwargs["previous"] is True
    assert api.read_namespaced_pod_log.call_args.kwargs["limit_bytes"] == 8192


def test_pending_and_partial_event_denial(monkeypatch):
    api = fake_api(pod(phase="Pending"))
    api.list_namespaced_event.side_effect = ApiException(status=403)
    monkeypatch.setattr(investigation, "_client", lambda context: api)
    result = investigation.investigate("kind-local", "default", "example")
    assert result["status"] == "INCIDENT_PENDING"
    assert any("denied access" in item for item in result["limitations"])


def test_no_signature_is_inconclusive(monkeypatch):
    monkeypatch.setattr(investigation, "_client", lambda context: fake_api(pod()))
    result = investigation.investigate("kind-local", "default", "example")
    assert result["status"] == "INCONCLUSIVE"
    assert "does not establish" in result["summary"]


def test_missing_pod_is_reported(monkeypatch):
    api = fake_api(pod())
    api.read_namespaced_pod.side_effect = ApiException(status=404)
    monkeypatch.setattr(investigation, "_client", lambda context: api)
    with pytest.raises(investigation.InvestigationError, match="not found"):
        investigation.investigate("kind-local", "default", "missing")


def test_list_pods_is_bounded_and_reports_truncation(monkeypatch):
    api = fake_api(pod(reason="ImagePullBackOff"))
    api.list_namespaced_pod.return_value = NS(
        items=[NS(metadata=NS(name="broken"), status=pod(reason="ImagePullBackOff").status)],
        metadata=NS(_continue="next"),
    )
    monkeypatch.setattr(investigation, "_client", lambda context: api)
    result = investigation.list_pods("kind-local", "default")
    assert result["truncated"] is True
    assert result["pods"][0]["reasons"] == ["ImagePullBackOff"]
    assert api.list_namespaced_pod.call_args.kwargs["limit"] == 50


def deployment(available=0, generation=1, observed=1):
    return NS(
        metadata=NS(uid="deployment-uid", generation=generation),
        spec=NS(replicas=2, selector=NS(match_labels={"app": "web"}, match_expressions=None)),
        status=NS(ready_replicas=available, available_replicas=available, updated_replicas=2,
                  observed_generation=observed, conditions=[]),
    )


def test_deployment_checks_replicas_and_matching_pods(monkeypatch):
    api = fake_api(pod())
    api.list_namespaced_pod.return_value = NS(
        items=[NS(metadata=NS(name="web-1"), status=pod(reason="ImagePullBackOff").status)],
        metadata=NS(_continue=None),
    )
    apps = Mock()
    apps.read_namespaced_deployment.return_value = deployment()
    monkeypatch.setattr(investigation, "_client", lambda context: api)
    monkeypatch.setattr(investigation.client, "AppsV1Api", lambda api_client: apps)
    report = investigation.investigate_workload("ctx", "staging", "deployment", "web")
    assert report["status"] == "INCIDENT_DEPLOYMENT_UNAVAILABLE"
    assert any("ImagePullBackOff" in entry["detail"] for entry in report["evidence"])
    assert api.list_namespaced_pod.call_args.kwargs["label_selector"] == "app=web"
    assert api.list_namespaced_pod.call_args.kwargs["limit"] == 50
    assert api.list_namespaced_event.call_args.kwargs["field_selector"] == "involvedObject.uid=deployment-uid"


def test_stale_deployment_does_not_claim_unavailable(monkeypatch):
    api = fake_api(pod())
    api.list_namespaced_pod.side_effect = ApiException(status=403)
    apps = Mock()
    apps.read_namespaced_deployment.return_value = deployment(generation=2, observed=1)
    monkeypatch.setattr(investigation, "_client", lambda context: api)
    monkeypatch.setattr(investigation.client, "AppsV1Api", lambda api_client: apps)
    report = investigation.investigate_workload("ctx", "default", "deployment", "web")
    assert report["status"] == "INCONCLUSIVE"
    assert any("stale" in item for item in report["limitations"])
    assert any("denied" in item for item in report["limitations"])


@pytest.mark.parametrize(("ready", "continuation", "expected"), [
    (False, None, "INCIDENT_SERVICE_NO_READY_ENDPOINTS"),
    (True, None, "INCONCLUSIVE"),
    (False, "next", "INCONCLUSIVE"),
])
def test_service_endpoint_readiness_and_truncation(monkeypatch, ready, continuation, expected):
    api = fake_api(pod())
    api.read_namespaced_service.return_value = NS(
        metadata=NS(uid="service-uid"), spec=NS(type="ClusterIP", selector={"app": "web"})
    )
    discovery = Mock()
    discovery.list_namespaced_endpoint_slice.return_value = NS(
        items=[NS(endpoints=[NS(conditions=NS(ready=ready))])],
        metadata=NS(_continue=continuation),
    )
    monkeypatch.setattr(investigation, "_client", lambda context: api)
    monkeypatch.setattr(investigation.client, "DiscoveryV1Api", lambda api_client: discovery)
    report = investigation.investigate_workload("ctx", "default", "service", "web")
    assert report["status"] == expected
    assert discovery.list_namespaced_endpoint_slice.call_args.kwargs["label_selector"] == "kubernetes.io/service-name=web"
    if continuation:
        assert any("limited" in item for item in report["limitations"])


def test_external_name_service_does_not_check_endpoints(monkeypatch):
    api = fake_api(pod())
    api.read_namespaced_service.return_value = NS(
        metadata=NS(uid="service-uid"), spec=NS(type="ExternalName", selector=None)
    )
    discovery = Mock()
    monkeypatch.setattr(investigation, "_client", lambda context: api)
    monkeypatch.setattr(investigation.client, "DiscoveryV1Api", discovery)
    report = investigation.investigate_workload("ctx", "default", "service", "external")
    assert report["status"] == "INCONCLUSIVE"
    assert any("ExternalName" in item for item in report["limitations"])
    discovery.assert_not_called()


def test_service_endpoint_permission_denial_is_inconclusive(monkeypatch):
    api = fake_api(pod())
    api.read_namespaced_service.return_value = NS(
        metadata=NS(uid="service-uid"), spec=NS(type="ClusterIP", selector={"app": "web"})
    )
    discovery = Mock()
    discovery.list_namespaced_endpoint_slice.side_effect = ApiException(status=403)
    monkeypatch.setattr(investigation, "_client", lambda context: api)
    monkeypatch.setattr(investigation.client, "DiscoveryV1Api", lambda api_client: discovery)
    report = investigation.investigate_workload("ctx", "default", "service", "web")
    assert report["status"] == "INCONCLUSIVE"
    assert any("Endpoint slices unavailable" in item and "denied" in item for item in report["limitations"])


def test_pod_not_ready_is_reported(monkeypatch):
    obj = pod()
    obj.status.conditions = [NS(type="Ready", status="False", reason="ContainersNotReady", message="probe failed")]
    monkeypatch.setattr(investigation, "_client", lambda context: fake_api(obj))
    report = investigation.investigate("ctx", "default", "web")
    assert report["status"] == "INCIDENT_POD_NOT_READY"
    assert "ContainersNotReady" in report["evidence"][1]["detail"]
