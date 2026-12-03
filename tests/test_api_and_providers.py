import httpx
import pytest
from fastapi.testclient import TestClient

from app import llm, server


client = TestClient(server.app, base_url="http://localhost:8000")


def test_api_requires_same_origin_and_valid_target(monkeypatch):
    monkeypatch.setattr(server, "investigate", lambda *args: {"summary": "observed", "status": "INCONCLUSIVE", "limitations": []})
    monkeypatch.setattr(server, "explain", lambda *args: None)
    payload = {"context": "kind-local", "namespace": "default", "pod": "app", "question": "why?"}
    assert client.post("/api/investigate", json=payload).status_code == 403
    assert client.post("/api/investigate", headers={"origin": "http://evil.example"}, json=payload).status_code == 403
    assert client.post("/api/investigate", headers={"origin": "http://localhost:8000"}, json={**payload, "pod": "../secret"}).status_code == 422
    response = client.post("/api/investigate", headers={"origin": "http://localhost:8000"}, json=payload)
    assert response.status_code == 200
    assert response.json()["ai_status"] == "disabled"


@pytest.mark.parametrize("provider", ["openai", "gemini", "ollama"])
def test_provider_contract_and_no_raw_evidence(monkeypatch, provider):
    monkeypatch.setenv("LLM_PROVIDER", provider)
    monkeypatch.setenv("ALLOW_LLM_DATA_SHARING", "true")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("LLM_MODEL", raising=False)
    sent = {}
    class FakeClient:
        def __init__(self, **kwargs): pass
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def post(self, url, headers, json):
            sent.update(json)
            responses = {
                "openai": {"choices": [{"message": {"content": "Check the image."}}]},
                "gemini": {"candidates": [{"content": {"parts": [{"text": "Check the image."}]}}]},
                "ollama": {"message": {"content": "Check the image."}},
            }
            return httpx.Response(200, json=responses[provider], request=httpx.Request("POST", url))
    monkeypatch.setattr(llm.httpx, "Client", FakeClient)
    report = {"status": "INCIDENT_IMAGE_PULL", "summary": "Image pull failed.", "evidence": [{"detail": "sensitive raw data"}]}
    assert llm.explain("What happened?", report) == "Check the image."
    assert "sensitive raw data" not in str(sent)


def test_provider_requires_explicit_data_sharing(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.delenv("ALLOW_LLM_DATA_SHARING", raising=False)
    with pytest.raises(llm.ProviderError, match="data sharing is disabled"):
        llm.explain("why?", {"status": "UNKNOWN", "summary": "unknown"})


def test_chat_investigates_named_pod_with_explicit_context_and_namespace(monkeypatch):
    seen = []
    def fake_investigate(*args):
        seen.append(args)
        return {"summary": "observed", "status": "INCIDENT_IMAGE_PULL", "limitations": []}
    monkeypatch.setattr(server, "investigate", fake_investigate)
    monkeypatch.setattr(server, "explain", lambda *args: None)
    headers = {"origin": "http://localhost:8000"}
    response = client.post("/api/chat", headers=headers, json={
        "question": "Investigate pod web-123 in namespace staging", "context": "kind-local"
    })
    assert response.status_code == 200
    assert response.json()["type"] == "report"
    assert seen == [("kind-local", "staging", "web-123", False)]
    response = client.post("/api/chat", headers=headers, json={"question": "Investigate pod web-123", "context": "kind-local"})
    assert "include the namespace" in response.json()["text"]
    response = client.post("/api/chat", headers=headers, json={"question": "Investigate pod web-123 in namespace staging"})
    assert "Select a Kubernetes context" in response.json()["text"]
    assert len(seen) == 1


def test_chat_lists_pods_only_in_requested_namespace(monkeypatch):
    seen = []
    def fake_list(context, namespace):
        seen.append((context, namespace))
        return {"context": context, "namespace": namespace, "pods": [], "truncated": False}
    monkeypatch.setattr(server, "list_pods", fake_list)
    response = client.post("/api/chat", headers={"origin": "http://localhost:8000"}, json={
        "question": "List pods in namespace default", "context": "kind-local"
    })
    assert response.json()["type"] == "pods"
    assert seen == [("kind-local", "default")]


def test_chat_separates_general_guidance_from_live_access(monkeypatch):
    monkeypatch.setattr(server, "answer_question", lambda question: "This is general guidance.")
    monkeypatch.setattr(server, "investigate", lambda *args: pytest.fail("must not access cluster"))
    monkeypatch.setattr(server, "interpret_target", lambda question: None)
    headers = {"origin": "http://localhost:8000"}
    response = client.post("/api/chat", headers=headers, json={"question": "What causes ImagePullBackOff?"})
    assert response.json() == {"type": "answer", "text": "This is general guidance."}
    response = client.post("/api/chat", headers=headers, json={"question": "What is pod security?"})
    assert response.json()["type"] == "answer"
    response = client.post("/api/chat", headers=headers, json={"question": "Investigate deployment api"})
    assert "include the namespace" in response.json()["text"]


def test_model_status_is_independent_of_kubeconfig(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    monkeypatch.setenv("ALLOW_LLM_DATA_SHARING", "true")
    response = client.get("/api/status")
    assert response.json() == {"provider": "ollama", "sharing_enabled": True}


def test_chat_routes_workload_and_supports_issue_phrasing(monkeypatch):
    seen = []
    def fake_workload(*args):
        seen.append(args)
        return {"summary": "observed", "status": "INCONCLUSIVE", "limitations": []}
    monkeypatch.setattr(server, "investigate_workload", fake_workload)
    monkeypatch.setattr(server, "explain", lambda *args: None)
    response = client.post("/api/chat", headers={"origin": "http://localhost:8000"}, json={
        "question": "Why is service api not reachable in namespace staging?", "context": "ctx"
    })
    assert response.json()["type"] == "report"
    assert seen == [("ctx", "staging", "service", "api")]


def test_llm_interpretation_routes_only_explicit_target(monkeypatch):
    monkeypatch.setattr(llm, "_complete", lambda *args: '{"kind":"deployment","name":"api"}')
    assert llm.interpret_target("The deployment api is stuck in namespace staging") == ("deployment", "api")
    monkeypatch.setattr(llm, "_complete", lambda *args: '{"kind":"service","name":"invented"}')
    with pytest.raises(llm.ProviderError, match="not explicitly present"):
        llm.interpret_target("The service api is broken")
    monkeypatch.setattr(llm, "_complete", lambda *args: '{"kind":"pod","name":"default"}')
    with pytest.raises(llm.ProviderError, match="not explicitly present"):
        llm.interpret_target("The pod is broken in namespace default")
    monkeypatch.setattr(llm, "_complete", lambda *args: "not JSON")
    with pytest.raises(llm.ProviderError, match="could not interpret"):
        llm.interpret_target("The service api is broken")


def test_chat_llm_fallback_and_failure_are_visible(monkeypatch):
    seen = []
    monkeypatch.setattr(server, "interpret_target", lambda question: ("deployment", "api"))
    monkeypatch.setattr(server, "investigate_workload", lambda *args: (
        seen.append(args) or {"summary": "observed", "status": "INCONCLUSIVE", "limitations": []}
    ))
    monkeypatch.setattr(server, "explain", lambda *args: None)
    headers = {"origin": "http://localhost:8000"}
    response = client.post("/api/chat", headers=headers, json={
        "question": "My deployment api seems unusual in namespace staging", "context": "ctx"
    })
    assert response.json()["type"] == "report"
    assert seen == [("ctx", "staging", "deployment", "api")]
    def fail(question):
        raise llm.ProviderError("provider unavailable")
    monkeypatch.setattr(server, "interpret_target", fail)
    response = client.post("/api/chat", headers=headers, json={
        "question": "My deployment api seems unusual in namespace staging", "context": "ctx"
    })
    assert "provider unavailable" in response.json()["text"]


def test_explicit_target_works_without_llm_interpretation(monkeypatch):
    monkeypatch.setattr(server, "interpret_target", lambda question: pytest.fail("local rules should handle this"))
    monkeypatch.setattr(server, "investigate_workload", lambda *args: {
        "summary": "observed", "status": "INCONCLUSIVE", "limitations": []
    })
    monkeypatch.setattr(server, "explain", lambda *args: None)
    response = client.post("/api/chat", headers={"origin": "http://localhost:8000"}, json={
        "question": "My deployment api is stuck in namespace staging", "context": "ctx", "include_logs": True
    })
    assert response.json()["type"] == "report"
    assert any("only collected" in item for item in response.json()["report"]["limitations"])
