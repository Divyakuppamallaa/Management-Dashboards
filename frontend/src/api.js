const apiOrigin = import.meta.env.VITE_API_URL?.trim();

export function apiUrl(path) {
  return apiOrigin ? new URL(path, apiOrigin).href : path;
}

export async function api(path, { method = "GET", body, signal } = {}) {
  const file = body instanceof Blob;
  const multipart = body instanceof FormData;
  const response = await fetch(apiUrl(path), {
    method,
    signal,
    credentials: apiOrigin ? "include" : "same-origin",
    headers: body === undefined || multipart ? undefined : { "Content-Type": file ? body.type || "application/octet-stream" : "application/json" },
    body: file || multipart ? body : JSON.stringify(body),
  });
  if (!response.ok) {
    const problem = await response.json().catch(() => null);
    const detail = Array.isArray(problem?.detail)
      ? problem.detail.map(item => [item.loc?.at(-1), item.msg].filter(Boolean).join(" — ")).join(" ")
      : problem?.detail;
    const error = Object.assign(new Error(detail || `HireFlow returned HTTP ${response.status}`), { status: response.status });
    if (response.status === 401 && !path.startsWith("/api/auth/")) {
      window.dispatchEvent(new Event("hireflow-session-expired"));
    }
    throw error;
  }
  return response.status === 204 ? null : response.json();
}
