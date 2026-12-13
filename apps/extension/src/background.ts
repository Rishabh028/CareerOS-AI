const DEFAULT_API_BASE = "http://localhost:8000/api/v1";
const DEFAULT_TOKEN = "careeros-local-extension-dev-token";

async function getConfig() {
  const stored = await chrome.storage.local.get(["apiBase", "apiToken"]);
  return {
    apiBase: (stored.apiBase as string) || DEFAULT_API_BASE,
    apiToken: (stored.apiToken as string) || DEFAULT_TOKEN,
  };
}

async function sendHeartbeat() {
  const { apiBase, apiToken } = await getConfig();
  try {
    await fetch(`${apiBase}/extension/heartbeat`, {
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
  } catch {
    // Local API may be offline; retry on next alarm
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

  return false;
});
