const endpoint = "https://mcp-server.district.in/v2/mcp";
const protocolVersion = "2025-03-26";

function parseRpc(text) {
  const dataLines = text.split(/\r?\n/).filter(line => line.startsWith("data:"));
  const candidates = dataLines.length ? dataLines.map(line => line.slice(5).trim()) : [text.trim()];
  for (const candidate of candidates) {
    if (!candidate || candidate === "[DONE]") continue;
    try { return JSON.parse(candidate); } catch {}
  }
  return { raw_preview: text.slice(0, 1200) };
}

async function postRpc(message, sessionId) {
  const headers = {
    "content-type": "application/json",
    "accept": "application/json, text/event-stream"
  };
  if (sessionId) headers["mcp-session-id"] = sessionId;
  if (message.method !== "initialize") headers["mcp-protocol-version"] = protocolVersion;
  const response = await fetch(endpoint, {
    method: "POST",
    headers,
    body: JSON.stringify(message),
    redirect: "manual",
    signal: AbortSignal.timeout(25000)
  });
  const body = await response.text();
  return {
    status: response.status,
    headers: {
      contentType: response.headers.get("content-type"),
      sessionId: response.headers.get("mcp-session-id"),
      wwwAuthenticate: response.headers.get("www-authenticate"),
      location: response.headers.get("location")
    },
    rpc: response.ok ? parseRpc(body) : undefined,
    errorPreview: response.ok ? undefined : body.slice(0, 1200)
  };
}

const report = {
  endpoint,
  mode: "unauthenticated_guest_handshake_probe",
  credentialsSent: false,
  cookiesSent: false,
  timestamp: new Date().toISOString()
};

try {
  const init = await postRpc({
    jsonrpc: "2.0",
    id: 1,
    method: "initialize",
    params: {
      protocolVersion,
      capabilities: {},
      clientInfo: { name: "dugout-github-actions-probe", version: "0.1.0" }
    }
  });
  report.initialize = init;
  if (init.status >= 200 && init.status < 300 && init.rpc?.result) {
    const sessionId = init.headers.sessionId;
    report.initializeResult = {
      serverInfo: init.rpc.result.serverInfo ?? null,
      negotiatedProtocolVersion: init.rpc.result.protocolVersion ?? null,
      hasSessionId: Boolean(sessionId)
    };
    const listed = await postRpc({
      jsonrpc: "2.0",
      id: 2,
      method: "tools/list",
      params: {}
    }, sessionId);
    report.toolsList = {
      status: listed.status,
      headers: listed.headers,
      toolNames: listed.rpc?.result?.tools?.map(tool => tool.name) ?? [],
      toolCount: listed.rpc?.result?.tools?.length ?? null,
      errorPreview: listed.errorPreview,
      rpcError: listed.rpc?.error ?? null
    };
  }
} catch (error) {
  report.networkError = String(error);
}
console.log(JSON.stringify(report, null, 2));
if (report.initialize?.status === 403) process.exitCode = 2;
