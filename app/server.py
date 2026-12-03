"""Local-only API for Kubernetes investigations."""

import logging
import os
import re
from pathlib import Path
from typing import Annotated
from urllib.parse import urlsplit

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.investigation import InvestigationError, contexts, investigate, investigate_workload, list_pods
from app.llm import ProviderError, answer_question, explain, interpret_target

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
log = logging.getLogger("k8s-agent")
app = FastAPI(title="K8sFixAgent")
app.mount("/static", StaticFiles(directory=ROOT / "frontend"), name="static")


@app.middleware("http")
async def local_only(request: Request, call_next):
    host = request.headers.get("host", "")
    parsed_host = urlsplit(f"//{host}")
    if parsed_host.hostname not in {"localhost", "127.0.0.1", "::1"}:
        return JSONResponse(status_code=403, content={"detail": "Localhost access only."})
    origin = request.headers.get("origin")
    if origin and origin != f"{request.url.scheme}://{host}":
        return JSONResponse(status_code=403, content={"detail": "Cross-origin requests are not allowed."})
    if request.method not in {"GET", "HEAD"} and not origin:
        return JSONResponse(status_code=403, content={"detail": "An origin is required for browser requests."})
    return await call_next(request)


class InvestigationRequest(BaseModel):
    context: Annotated[str, Field(min_length=1, max_length=253)]
    namespace: Annotated[str, Field(min_length=1, max_length=63, pattern=r"^[a-z0-9]([-a-z0-9]*[a-z0-9])?$")]
    pod: Annotated[str, Field(min_length=1, max_length=253, pattern=r"^[a-z0-9]([-a-z0-9.]*[a-z0-9])?$")]
    question: Annotated[str, Field(min_length=1, max_length=1000)]
    include_logs: bool = False


class ChatRequest(BaseModel):
    question: Annotated[str, Field(min_length=1, max_length=1000)]
    context: Annotated[str, Field(max_length=253)] = ""
    include_logs: bool = False


NAME = r"[a-z0-9](?:[-a-z0-9.]*[a-z0-9])?"
NAMESPACE = r"[a-z0-9](?:[-a-z0-9]*[a-z0-9])?"


def chat_target(question: str) -> tuple[str | None, str | None, bool]:
    namespace = re.search(rf"(?:\bnamespace\s+|(?:^|\s)-n\s+)({NAMESPACE})(?![-a-z0-9.])", question, re.IGNORECASE)
    pod = re.search(rf"\bpod(?:/|\s+)(?:['\"`])?({NAME})(?:['\"`])?(?![-a-z0-9.])", question, re.IGNORECASE)
    candidate = pod.group(1).lower() if pod else None
    if candidate in {"is", "are", "in", "the", "a", "an", "status", "logs", "and", "not", "failing", "pending"}:
        candidate = None
    # Listing is deliberately explicit: it never scans the whole cluster.
    listing = bool(re.search(r"\b(?:list|show|get|find|check)\b.{0,50}\bpods\b", question, re.IGNORECASE))
    live_intent = namespace or re.search(
        r"\b(?:investigate|inspect|troubleshoot|diagnose|check|status of|logs for|why is|why does|what is wrong with|failing|failed|stuck|unhealthy|not ready|not working|not reachable|unavailable|down)\b",
        question, re.IGNORECASE,
    )
    if not live_intent:
        candidate = None
    return candidate, namespace.group(1).lower() if namespace else None, listing


@app.get("/")
def index():
    return FileResponse(ROOT / "frontend" / "index.html")


@app.get("/api/contexts")
def list_contexts():
    try:
        return {"contexts": contexts(), "provider": os.getenv("LLM_PROVIDER", "none").lower()}
    except InvestigationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/api/status")
def status():
    return {
        "provider": os.getenv("LLM_PROVIDER", "none").strip().lower(),
        "sharing_enabled": os.getenv("ALLOW_LLM_DATA_SHARING", "").lower() == "true",
    }


@app.post("/api/investigate")
def run_investigation(body: InvestigationRequest):
    try:
        # Auto-enable logs for crash/failure diagnostics based on question keywords
        include_logs = body.include_logs or any(
            keyword in body.question.lower() 
            for keyword in ["crash", "fail", "error", "exit", "logs", "why", "what is wrong"]
        )
        report = investigate(body.context, body.namespace, body.pod, include_logs)
        
        # If investigation found evidence of crashes/errors/failures and logs weren't collected, re-investigate with logs
        if not include_logs and report.get("evidence"):
            has_crash_or_error = any(
                phrase in str(report.get("evidence", "")).lower()
                for phrase in ["crashed", "crash", "error", "exit code", "failed", "terminated", "oomkilled"]
            )
            if has_crash_or_error or report.get("incident") in ("CRASH_LOOP", "POD_FAILED", "CONTAINER_FAILED", "OOM_KILLED"):
                report = investigate(body.context, body.namespace, body.pod, include_logs=True)
    except InvestigationError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return add_explanation(body.question, report)


def add_explanation(question: str, report: dict):
    try:
        report["ai_explanation"] = explain(question, report)
        report["ai_status"] = "available" if report["ai_explanation"] else "disabled"
    except ProviderError as exc:
        log.warning("LLM explanation failed: %s", exc)
        report["ai_explanation"] = None
        report["ai_status"] = "unavailable"
        report["limitations"].append(str(exc))
    return report


@app.post("/api/chat")
def chat(body: ChatRequest):
    question = body.question.strip()
    if not question:
        raise HTTPException(status_code=422, detail="Enter a question.")
    pod, namespace, listing = chat_target(question)
    target = ("pod", pod) if pod else None
    live_intent = re.search(
        r"\b(?:investigate|inspect|troubleshoot|diagnose|check|status of|why is|why does|what is wrong with|failing|failed|stuck|unhealthy|not ready|not working|not reachable|unavailable|down)\b",
        question, re.IGNORECASE,
    )
    if not target and live_intent:
        match = re.search(rf"\b(deployment|service)(?:/|\s+)(?:['\"`])?({NAME})(?:['\"`])?(?![-a-z0-9.])", question, re.IGNORECASE)
        if match and match.group(2).lower() not in {"is", "are", "in", "the", "a", "an", "status", "not", "failing", "pending"}:
            target = (match.group(1).lower(), match.group(2).lower())
    if not target and not listing and re.search(r"\b(?:pod|deployment|service)\b", question, re.IGNORECASE):
        try:
            target = interpret_target(question)
        except ProviderError as exc:
            log.warning("LLM target interpretation failed: %s", exc)
            return {"type": "message", "text": f"{exc} Try: investigate deployment my-app in namespace default."}
    if target or listing:
        if not namespace:
            return {"type": "message", "text": "Please include the namespace, for example: investigate pod my-pod in namespace default."}
        if len(namespace) > 63 or (target and len(target[1]) > 253):
            return {"type": "message", "text": "The resource name or namespace is too long. Check the target and try again."}
        if not body.context:
            return {"type": "message", "text": "Select a Kubernetes context before investigating a cluster."}
        if listing and not target:
            try:
                return {"type": "pods", "result": list_pods(body.context, namespace)}
            except InvestigationError as exc:
                raise HTTPException(status_code=502, detail=str(exc)) from exc
        if target:
            kind, name = target
            if kind == "pod":
                request = InvestigationRequest(context=body.context, namespace=namespace, pod=name, question=question, include_logs=body.include_logs)
                return {"type": "report", "report": run_investigation(request)}
            try:
                report = investigate_workload(body.context, namespace, kind, name)
            except InvestigationError as exc:
                raise HTTPException(status_code=502, detail=str(exc)) from exc
            if body.include_logs:
                report["limitations"].append("Previous container logs are only collected when investigating a named pod.")
            return {"type": "report", "report": add_explanation(question, report)}
    if re.search(r"\b(?:investigate|inspect|troubleshoot|diagnose|check)\b.*\b(?:deployment|service|node|cluster|pod)\b", question, re.IGNORECASE):
        return {"type": "message", "text": "Provide a named pod, deployment or service and its namespace, for example: investigate deployment my-app in namespace default. Node and cluster-wide investigations are not yet supported."}
    try:
        answer = answer_question(question)
    except ProviderError as exc:
        log.warning("LLM answer failed: %s", exc)
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    if answer is None:
        return {"type": "message", "text": "General Kubernetes answers require a configured LLM provider. For live pod diagnostics, try: investigate pod my-pod in namespace default. See the README to configure OpenAI, Gemini or Ollama."}
    return {"type": "answer", "text": answer}


# ============================================================================
# NEW FEATURE ENDPOINTS
# ============================================================================

class TimelineRequest(BaseModel):
    context: Annotated[str, Field(min_length=1, max_length=253)]
    namespace: Annotated[str, Field(min_length=1, max_length=63, pattern=r"^[a-z0-9]([-a-z0-9]*[a-z0-9])?$")]
    pod: Annotated[str, Field(min_length=1, max_length=253, pattern=r"^[a-z0-9]([-a-z0-9.]*[a-z0-9])?$")]


class FixRequest(BaseModel):
    incident_category: Annotated[str, Field(min_length=1, max_length=50)]
    pod_name: Annotated[str, Field(min_length=1, max_length=253)]
    namespace: Annotated[str, Field(min_length=1, max_length=63)]
    deployment_name: Annotated[str, Field(max_length=253)] = ""


class RemediationRequest(BaseModel):
    incident_category: Annotated[str, Field(min_length=1, max_length=50)]


@app.post("/api/features/timeline")
def get_timeline(body: TimelineRequest):
    """Get event timeline and history for a pod."""
    try:
        report = investigate(body.context, body.namespace, body.pod, include_logs=False)
        return {
            "pod": body.pod,
            "namespace": body.namespace,
            "timeline": report.get("timeline", {}),
            "summary": report.get("timeline", {}).get("summary", {})
        }
    except InvestigationError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.post("/api/features/autofix")
def get_fixes(body: FixRequest):
    """Get auto-fix suggestions for an incident."""
    from app.features import get_autofix_suggestions
    
    try:
        suggestions = get_autofix_suggestions(
            body.incident_category,
            body.pod_name,
            body.namespace,
            body.deployment_name
        )
        return {
            "pod": body.pod_name,
            "namespace": body.namespace,
            "incident": body.incident_category,
            "suggestions": suggestions.get("suggestions", []),
            "note": suggestions.get("note", "")
        }
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/features/remediation")
def get_remediation(body: RemediationRequest):
    """Get detailed remediation guide for an incident type."""
    from app.features import get_remediation_steps
    
    try:
        guide = get_remediation_steps(body.incident_category)
        return {
            "incident": body.incident_category,
            "description": guide.get("description", ""),
            "common_causes": guide.get("common_causes", []),
            "troubleshooting_steps": guide.get("troubleshooting_steps", []),
            "best_practices": guide.get("best_practices", []),
            "documentation_links": guide.get("documentation_links", [])
        }
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

