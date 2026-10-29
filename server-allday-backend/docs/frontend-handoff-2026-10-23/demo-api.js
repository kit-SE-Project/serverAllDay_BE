/** Browser/React/Vue/Vite helper. Tokens stay in memory; reload requires login again. */
export function createDemoApi(baseUrl = "http://127.0.0.1:18082") {
  baseUrl = baseUrl.replace(/\/$/, "");
  const tunnelHeaders = /\.ngrok(?:-free)?\.(?:app|dev)$/.test(new URL(baseUrl).hostname) ? { 'ngrok-skip-browser-warning': 'true' } : {};
  let pair = null;
  let generation = 0;
  let refreshing = null;
  async function read(response) {
    if (response.status === 204) return null;
    const body = await response.json();
    if (!response.ok) {
      const error = new Error(body.message || `HTTP ${response.status}`);
      error.status = response.status;
      error.code = body.code;
      error.requestId = body.requestId;
      throw error;
    }
    return body;
  }
  async function refresh() {
    if (!pair) throw new Error("로그인이 필요합니다.");
    if (refreshing) return refreshing;
    const current = generation;
    const refreshToken = pair.refreshToken;
    const pending = fetch(`${baseUrl}/refresh`, {
      method: "POST", headers: { ...tunnelHeaders, "Content-Type": "application/json" },
      body: JSON.stringify({ refreshToken }),
    }).then(read).then(next => {
      if (current !== generation) throw new Error("로그인 상태가 변경되었습니다.");
      pair = next;
      return next;
    }).catch(error => {
      if (current === generation && error.status === 401) pair = null;
      throw error;
    });
    refreshing = pending;
    try { return await pending; }
    finally { if (refreshing === pending) refreshing = null; }
  }
  async function request(path, { method = "GET", body, idempotencyKey } = {}) {
    if (!pair) throw new Error("로그인이 필요합니다.");
    // Preserve this key when retrying the same user action, including after a network failure.
    const key = idempotencyKey || (method !== "GET" ? crypto.randomUUID() : undefined);
    const current = generation;
    const send = () => fetch(`${baseUrl}${path}`, {
      method, headers: {
        ...tunnelHeaders,
        Authorization: `Bearer ${pair.accessToken}`,
        ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
        ...(key ? { "Idempotency-Key": key } : {}),
      }, body: body === undefined ? undefined : JSON.stringify(body),
    });
    let response = await send();
    if (response.status === 401 && current === generation && pair) {
      await refresh();
      if (current !== generation) throw new Error("로그인 상태가 변경되었습니다.");
      response = await send();
    }
    return read(response);
  }
  return {
    async login(username, password, largeLogin = false) {
      const current = ++generation;
      pair = null; refreshing = null;
      const next = await fetch(`${baseUrl}/formLogin`, {
        method: "POST", headers: { ...tunnelHeaders, "Content-Type": "application/x-www-form-urlencoded" },
        body: new URLSearchParams({ username, password, largeLogin: String(largeLogin) }),
      }).then(read);
      if (current !== generation) throw new Error("로그인 상태가 변경되었습니다.");
      pair = next;
      return request("/mypage");
    },
    async logout() {
      if (!pair) return;
      const old = pair; ++generation; pair = null; refreshing = null;
      return fetch(`${baseUrl}/logoutProc`, {
        method: "POST", headers: { ...tunnelHeaders, "Authorization": `Bearer ${old.accessToken}`, "Content-Type": "application/json" },
        body: JSON.stringify({ refreshToken: old.refreshToken }),
      }).then(read);
    },
    refresh, request,
    me: () => request("/mypage"),
    scenarios: () => request("/api/v1/demo/scenarios"),
    servers: () => request("/api/v1/servers"),
    editServer: (id, body) => request(`/api/v1/admin/servers/${id}`, { method: "PATCH", body }),
    deleteServer: (id, expectedVersion, reason, idempotencyKey) => request(`/api/v1/admin/servers/${id}`, { method: "DELETE", body: { expectedVersion, reason }, idempotencyKey }),
    rentals: () => request("/api/v1/rentals"),
    preview: body => request("/api/v1/rental-previews", { method: "POST", body }),
    reserve: (body, idempotencyKey) => request("/api/v1/rentals", { method: "POST", body, idempotencyKey }),
    detail: id => request(`/api/v1/rentals/${id}`),
    connection: id => request(`/api/v1/rentals/${id}/connection`),
    credential: id => request(`/api/v1/rentals/${id}/credential`),
    cancel: (id, expectedVersion, idempotencyKey) => request(`/api/v1/rentals/${id}/cancel`, { method: "POST", body: { expectedVersion }, idempotencyKey }),
    returnRental: (id, expectedVersion, idempotencyKey) => request(`/api/v1/rentals/${id}/return`, { method: "POST", body: { expectedVersion }, idempotencyKey }),
    resetCredential: (id, expectedVersion, idempotencyKey) => request(`/api/v1/rentals/${id}/credential-resets`, { method: "POST", body: { expectedVersion }, idempotencyKey }),
  };
}
