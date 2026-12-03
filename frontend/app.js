"use strict";
const $ = id => document.getElementById(id);
const messages = $("messages");
const welcome = $("welcome");

function markdownToHTML(markdown) {
  let html = markdown;
  
  // Headers: ## Header
  html = html.replace(/^## (.+)$/gm, '<h5>$1</h5>');
  html = html.replace(/^### (.+)$/gm, '<h6>$1</h6>');
  
  // Bold: **text**
  html = html.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
  
  // Italic: *text*
  html = html.replace(/\*(.+?)\*/g, '<em>$1</em>');
  
  // Code blocks: ```code```
  html = html.replace(/```([\s\S]*?)```/g, '<pre><code>$1</code></pre>');
  
  // Inline code: `code`
  html = html.replace(/`(.+?)`/g, '<code>$1</code>');
  
  // Numbered lists: 1. item
  html = html.replace(/^\d+\. (.+)$/gm, '<li>$1</li>');
  html = html.replace(/(<li>.*<\/li>)/s, '<ol>$1</ol>');
  
  // Bullet lists: - item or * item
  html = html.replace(/^[\-\*] (.+)$/gm, '<li>$1</li>');
  html = html.replace(/(<li>.*<\/li>)/s, (match) => {
    if (!match.includes('<ol>')) return '<ul>' + match + '</ul>';
    return match;
  });
  
  // Line breaks
  html = html.replace(/\n\n/g, '</p><p>');
  html = '<p>' + html + '</p>';
  
  return html;
}

function element(parent, tag, text, className = "") {
  const node = document.createElement(tag);
  node.className = className;
  node.textContent = text;
  parent.appendChild(node);
  return node;
}

function message(text, kind = "") {
  const node = element(messages, "div", text, "message " + kind);
  messages.scrollTop = messages.scrollHeight;
  return node;
}

function setQuestion(text) {
  $("question").value = text;
  $("question").focus();
}

function renderReport(report) {
  const card = element(messages, "article", "", "message report");
  
  // Professional header with status indicators
  const header = element(card, "div", "", "report-header");
  element(header, "h3", "🔍 KUBERNETES INCIDENT INVESTIGATION");
  
  const statusBar = element(header, "div", "", "status-bar");
  const statusMap = {
    "INCIDENT_IMAGE_PULL": "🔴",
    "INCIDENT_CRASH_LOOP": "🔴",
    "INCIDENT_OOM_KILLED": "🔴",
    "INCIDENT_POD_FAILED": "🔴",
    "INCIDENT_PENDING": "🟡",
    "INCIDENT_CONTAINER_WAITING": "🟡",
    "INCIDENT_CONTAINER_FAILED": "🟡",
    "INCIDENT_POD_NOT_READY": "🟡",
    "INCONCLUSIVE": "⚪"
  };
  const severityIcon = statusMap[report.status] || "⚪";
  const confidenceIcon = report.confidence === "98%" ? "🟢" : report.confidence === "85%" ? "🟡" : "⚪";
  
  element(statusBar, "span", `INCIDENT ${severityIcon} ${report.incident.toUpperCase()}`, "incident-title");
  element(statusBar, "span", `STATUS ${severityIcon} ${report.status.replace(/_/g, " ")}`, "incident-status");
  element(statusBar, "span", `SEVERITY ${severityIcon} ${report.severity}`, "incident-severity");
  element(statusBar, "span", `CONFIDENCE ${confidenceIcon} ${report.confidence}`, "incident-confidence");
  
  element(card, "p", `${report.context} / ${report.namespace} / ${report.resource_type || "pod"} / ${report.resource_name || report.pod}`, "meta");
  
  // Core findings
  element(card, "h4", "📋 SUMMARY");
  element(card, "p", report.summary);
  
  element(card, "h4", "🎯 ROOT CAUSE");
  element(card, "p", report.root_cause);
  
  element(card, "h4", "⚠️ IMPACT");
  element(card, "p", report.impact);
  
  // Evidence section
  element(card, "h4", "🔎 EVIDENCE");
  for (const item of report.evidence) {
    const block = element(card, "div", "", "evidence");
    element(block, "strong", `${item.id} · ${item.source}${item.timestamp ? " · " + item.timestamp : ""}`);
    element(block, "p", item.detail);
  }
  
  // Remediation
  element(card, "h4", "🛠️ REMEDIATION");
  const steps = element(card, "ol", "");
  report.remediation.forEach(step => element(steps, "li", step));
  
  // Limitations
  if (report.limitations && report.limitations.length > 0) {
    element(card, "h4", "📌 LIMITATIONS");
    const limitations = element(card, "ul", "");
    report.limitations.forEach(item => element(limitations, "li", item));
  }
  
  element(card, "p", `Signature: ${report.signature || "none"} · Confidence: ${report.confidence} · Primary evidence: ${report.primary_evidence}`, "meta");
  
  // AI explanation
  if (report.ai_explanation) {
    element(card, "h4", "🤖 AI INVESTIGATION RESULT");
    const aiDiv = element(card, "div", "", "ai-explanation");
    aiDiv.innerHTML = markdownToHTML(report.ai_explanation);
  } else if (report.ai_status === "unavailable") {
    element(card, "p", `AI explanation unavailable; check the provider configuration and server logs.`, "meta ai");
  }
}

function renderPods(result) {
  const card = element(messages, "article", "", "message");
  element(card, "h3", `Pods in ${result.namespace}`);
  element(card, "p", `Context: ${result.context} · ${result.pods.length} returned`, "meta");
  if (!result.pods.length) element(card, "p", "No pods were returned in this namespace.");
  result.pods.forEach(pod => {
    const detail = pod.reasons.length ? ` · ${pod.reasons.join(", ")}` : "";
    const button = element(card, "button", `${pod.name} · ${pod.phase}${detail}`, "pod-button");
    button.type = "button";
    button.addEventListener("click", () => setQuestion(`Investigate pod ${pod.name} in namespace ${result.namespace}`));
  });
  if (result.truncated) element(card, "p", "Results are limited to the first 50 pods; additional pods were not listed.", "meta");
  element(card, "p", "Select a pod to prepare an investigation. This list does not establish workload health.", "meta");
}

async function loadContexts() {
  const selected = $("context").value;
  $("connection").textContent = "Reading local kubeconfig...";
  try {
    const response = await fetch("/api/contexts");
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "Could not read contexts.");
    $("context").replaceChildren(new Option("Select a cluster", ""));
    data.contexts.forEach(name => $("context").add(new Option(name, name)));
    if (data.contexts.includes(selected)) $("context").value = selected;
    $("connection").textContent = data.contexts.length ? "Select a context for live investigations. Connectivity is checked on request." : "No context found. Start Minikube or kind, then refresh.";
  } catch (error) {
    $("context").replaceChildren(new Option("No cluster available", ""));
    $("connection").textContent = error.message;
  }
}

async function loadProvider() {
  try {
    const response = await fetch("/api/status");
    if (!response.ok) throw new Error("Cannot read model settings.");
    const data = await response.json();
    if (data.provider === "none") $("provider").textContent = "Model: not configured · workload rules available";
    else if (!data.sharing_enabled) $("provider").textContent = `Model: ${data.provider} · data sharing disabled`;
    else $("provider").textContent = `Model: ${data.provider} · verified`;
  } catch (error) {
    $("provider").textContent = error.message;
  }
}

$("refresh").addEventListener("click", loadContexts);
$("new-chat").addEventListener("click", () => {
  messages.replaceChildren(welcome);
  welcome.hidden = false;
  $("question").value = "";
  $("question").focus();
});
document.querySelectorAll("[data-prompt]").forEach(button => {
  button.addEventListener("click", () => setQuestion(button.dataset.prompt));
});
$("form").addEventListener("submit", async event => {
  event.preventDefault();
  const question = $("question").value.trim();
  if (!question) return;
  welcome.hidden = true;
  message(question, "user");
  $("question").value = "";
  const progress = message("Working on your request...");
  $("submit").disabled = true;
  $("new-chat").disabled = true;
  try {
    const response = await fetch("/api/chat", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({context: $("context").value, question, include_logs: $("logs").checked})
    });
    const data = await response.json();
    if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Invalid request.");
    progress.remove();
    if (data.type === "report") renderReport(data.report);
    else if (data.type === "pods") renderPods(data.result);
    else if (data.type === "answer") message(`GENERAL GUIDANCE · AI GENERATED\nNo cluster data was inspected.\n\n${data.text}`);
    else message(data.text);
  } catch (error) {
    progress.remove();
    message(error.message || "Request failed.", "error");
  } finally {
    $("submit").disabled = false;
    $("new-chat").disabled = false;
    messages.scrollTop = messages.scrollHeight;
  }
});
loadContexts();
loadProvider();
