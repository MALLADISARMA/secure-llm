const API_GATEWAY_URL =
  import.meta.env.VITE_API_BASE_URL || "http://localhost:8002";
const SESSION_STORAGE_KEY = "securellm_session_id";

function createSessionId() {
  if (typeof crypto !== "undefined" && crypto.randomUUID) {
    return crypto.randomUUID();
  }

  const values = new Uint32Array(4);
  crypto.getRandomValues(values);
  return Array.from(values, (value) => value.toString(36)).join("-");
}

export function getSessionId() {
  let sessionId = localStorage.getItem(SESSION_STORAGE_KEY);

  if (!sessionId) {
    sessionId = createSessionId();
    localStorage.setItem(SESSION_STORAGE_KEY, sessionId);
  }

  return sessionId;
}

function gatewayHeaders(sessionId = getSessionId()) {
  return {
    "Content-Type": "application/json",
    "X-Session-ID": sessionId,
  };
}

async function parseResponse(response) {
  const data = await response.json().catch(() => ({}));

  if (!response.ok) {
    throw new Error(data.detail || data.message || "Request failed");
  }

  return data;
}

async function requestJson(url, options, serviceName) {
  let response;

  try {
    response = await fetch(url, options);
  } catch (error) {
    if (error instanceof TypeError) {
      throw new Error(
        `Cannot reach the ${serviceName} at ${url}. Check that it is running and that the browser can access it.`
      );
    }

    throw error;
  }

  return parseResponse(response);
}

/*
 * Analyze a prompt using the SecureLLM API Gateway
 */
export async function analyzePrompt(prompt) {
  return requestJson(
    `${API_GATEWAY_URL}/chat`,
    {
      method: "POST",
      headers: gatewayHeaders(),
      body: JSON.stringify({
        message: prompt,
      }),
    },
    "API Gateway"
  );
}

export async function secureChat(message) {
  return requestJson(`${API_GATEWAY_URL}/secure-chat`, {
    method: "POST",
    headers: gatewayHeaders(),
    body: JSON.stringify({ message }),
  }, "API Gateway");
}

export async function getHistory(sessionId = getSessionId()) {
  return requestJson(
    `${API_GATEWAY_URL}/history`,
    { headers: gatewayHeaders(sessionId) },
    "API Gateway"
  );
}

const SESSION_LIST_KEY = "securellm_sessions";
export function getKnownSessions() {
  const current = getSessionId();
  let sessions = [];
  try { sessions = JSON.parse(localStorage.getItem(SESSION_LIST_KEY) || "[]"); } catch { sessions = []; }
  if (!sessions.some((item) => item.id === current)) {
    sessions.unshift({ id: current, title: "New conversation" });
    localStorage.setItem(SESSION_LIST_KEY, JSON.stringify(sessions));
  }
  return sessions;
}

export function setSessionTitle(sessionId, title) {
  const sessions = getKnownSessions().map((item) => item.id === sessionId ? { ...item, title: title.slice(0, 48) } : item);
  localStorage.setItem(SESSION_LIST_KEY, JSON.stringify(sessions));
}

export function startNewSession() {
  const id = createSessionId();
  const sessions = getKnownSessions();
  localStorage.setItem(SESSION_STORAGE_KEY, id);
  sessions.unshift({ id, title: "New conversation" });
  localStorage.setItem(SESSION_LIST_KEY, JSON.stringify(sessions.slice(0, 20)));
  return id;
}

export function switchSession(id) {
  localStorage.setItem(SESSION_STORAGE_KEY, id);
}

export async function clearHistory() {
  return requestJson(
    `${API_GATEWAY_URL}/history`,
    {
      method: "DELETE",
      headers: gatewayHeaders(),
    },
    "API Gateway"
  );
}

export async function startSecurityEvaluation() {
  return requestJson(
    `${API_GATEWAY_URL}/evaluation`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ version: "v1" }),
    },
    "API Gateway"
  );
}

export async function evaluatePrompt(prompt) {
  return requestJson(
    `${API_GATEWAY_URL}/evaluation/prompt`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ prompt }),
    },
    "API Gateway"
  );
}

export async function downloadPromptEvaluationPdf(prompt) {
  let response;
  try {
    response = await fetch(`${API_GATEWAY_URL}/evaluation/prompt/pdf`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ prompt }),
    });
  } catch (error) {
    if (error instanceof TypeError) {
      throw new Error("Cannot reach the API Gateway. Check that it is running.");
    }
    throw error;
  }

  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(data.detail || "Could not generate the prompt assessment PDF.");
  }
  return response.blob();
}

export async function getSecurityEvaluationStatus(reportId) {
  return requestJson(
    `${API_GATEWAY_URL}/evaluation/${encodeURIComponent(reportId)}`,
    {},
    "API Gateway"
  );
}

export async function downloadSecurityEvaluationPdf(reportId) {
  let response;
  try {
    response = await fetch(
      `${API_GATEWAY_URL}/evaluation/${encodeURIComponent(reportId)}/pdf`
    );
  } catch (error) {
    if (error instanceof TypeError) {
      throw new Error("Cannot reach the API Gateway. Check that it is running.");
    }
    throw error;
  }

  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(data.detail || "The evaluation PDF is not available.");
  }
  return response.blob();
}
