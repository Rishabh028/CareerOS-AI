import { DEFAULT_TOKEN, normalizeApiBase } from "./config";

const apiBaseEl = document.getElementById("apiBase") as HTMLInputElement;
const apiTokenEl = document.getElementById("apiToken") as HTMLInputElement;
const saveBtn = document.getElementById("saveBtn")!;
const fillBtn = document.getElementById("fillBtn")!;
const msgEl = document.getElementById("msg")!;

chrome.storage.local.get(["apiBase", "apiToken"], (res) => {
  apiBaseEl.value = normalizeApiBase(res.apiBase as string | undefined);
  apiTokenEl.value = (res.apiToken as string) || DEFAULT_TOKEN;
});

saveBtn.addEventListener("click", async () => {
  const normalizedBase = normalizeApiBase(apiBaseEl.value);
  apiBaseEl.value = normalizedBase;
  await chrome.storage.local.set({
    apiBase: normalizedBase,
    apiToken: apiTokenEl.value.trim(),
  });
  msgEl.textContent = "Testing connection to CareerOS API...";
  msgEl.style.color = "#a1a1aa";
  chrome.runtime.sendMessage({ type: "CAREEROS_TEST_CONNECTION" }, (res) => {
    if (res?.ok && res.data?.ok) {
      msgEl.style.color = "#34d399";
      msgEl.textContent = `Connected as ${res.data.user_email || "user"}.`;
    } else {
      msgEl.style.color = "#f87171";
      msgEl.textContent = `Saved, but API check failed (${res?.status || res?.error || "unreachable"}). Render may be waking up—retry in 30s.`;
    }
  });
});

fillBtn.addEventListener("click", async () => {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab?.id) return;
  chrome.tabs.sendMessage(tab.id, { type: "TRIGGER_AUTOFILL_FROM_POPUP" }, (res) => {
    if (chrome.runtime.lastError || !res) {
      msgEl.textContent = "Open a supported ATS/job portal tab first.";
      return;
    }
    msgEl.textContent = `Auto-filled ${res.filled} fields. Review and submit manually.`;
  });
});
