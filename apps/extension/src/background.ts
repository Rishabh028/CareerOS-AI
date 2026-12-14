import { DEFAULT_API_BASE, DEFAULT_TOKEN, normalizeApiBase } from "./config";

async function getConfig() {
  const stored = await chrome.storage.local.get(["apiBase", "apiToken"]);
  return {
    apiBase: normalizeApiBase(stored.apiBase as string | undefined),
    apiToken: ((stored.apiToken as string) || DEFAULT_TOKEN).trim(),
  };
}

async function sendHeartbeat(): Promise<{ ok: boolean; status?: number; data?: any; error?: string }> {
  const { apiBase, apiToken } = await getConfig();
  try {
    const resp = await fetch(`${apiBase}/extension/heartbeat`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CareerOS-Token": apiToken,
      },
      body: JSON.stringify({
        extension_version: "1.0.0",
        timestamp: new Date().toISOString(),
      }),
    });
    const data = await resp.json().catch(() => ({}));
    return { ok: resp.ok, status: resp.status, data };
  } catch (err) {
    return { ok: false, error: String(err) };
  }
}

chrome.runtime.onInstalled.addListener(() => {
  chrome.alarms.create("careeros-heartbeat", { periodInMinutes: 2 });
  sendHeartbeat();
});

chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === "careeros-heartbeat") {
    sendHeartbeat();
  }
});

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (msg.type === "CAREEROS_AUTOFILL_FETCH") {
    (async () => {
      const { apiBase, apiToken } = await getConfig();
      const resp = await fetch(`${apiBase}/extension/autofill`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CareerOS-Token": apiToken,
        },
        body: JSON.stringify({
          page_url: msg.pageUrl,
          job_id: msg.jobId || null,
          detected_fields: msg.detectedFields || [],
        }),
      });
      const data = await resp.json();
      sendResponse({ ok: resp.ok, data, apiOrigin: apiBase.replace(/\/api\/v1$/, "") });
    })().catch((err) => sendResponse({ ok: false, error: String(err) }));
    return true;
  }

  if (msg.type === "CAREEROS_CONFIRM_SUBMIT") {
    (async () => {
      const { apiBase, apiToken } = await getConfig();
      const resp = await fetch(`${apiBase}/extension/confirm-submit`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CareerOS-Token": apiToken,
        },
        body: JSON.stringify({
          job_id: msg.jobId || null,
          page_url: msg.pageUrl,
          portal: msg.portal,
          human_approved: true,
        }),
      });
      const data = await resp.json();
      sendResponse({ ok: resp.ok, data });
    })().catch((err) => sendResponse({ ok: false, error: String(err) }));
    return true;
  }

  if (msg.type === "CAREEROS_CLIP_JOB") {
    (async () => {
      const { apiBase, apiToken } = await getConfig();
      const resp = await fetch(`${apiBase}/extension/clip-job`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CareerOS-Token": apiToken,
        },
        body: JSON.stringify(msg.payload),
      });
      const data = await resp.json();
      sendResponse({ ok: resp.ok, data });
    })().catch((err) => sendResponse({ ok: false, error: String(err) }));
    return true;
  }

  if (msg.type === "CAREEROS_TEST_CONNECTION") {
    sendHeartbeat().then(sendResponse);
    return true;
  }

  if (msg.type === "CAREEROS_FETCH_RESUME_PDF") {
    (async () => {
      const { apiBase } = await getConfig();
      const apiOrigin = apiBase.replace(/\/api\/v1$/, "");
      const targetUrl = String(msg.resumeUrl || "").startsWith("http")
        ? String(msg.resumeUrl)
        : `${apiOrigin}${msg.resumeUrl}`;
      const resp = await fetch(targetUrl);
      if (!resp.ok) {
        sendResponse({ ok: false, status: resp.status });
        return;
      }
      const buf = await resp.arrayBuffer();
      const bytes = new Uint8Array(buf);
      let binary = "";
      for (let i = 0; i < bytes.length; i++) {
        binary += String.fromCharCode(bytes[i]);
      }
      sendResponse({ ok: true, base64: btoa(binary) });
    })().catch((err) => sendResponse({ ok: false, error: String(err) }));
    return true;
  }

  return false;
});
