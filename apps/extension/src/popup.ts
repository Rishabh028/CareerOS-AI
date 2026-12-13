const apiBaseEl = document.getElementById("apiBase") as HTMLInputElement;
const apiTokenEl = document.getElementById("apiToken") as HTMLInputElement;
const saveBtn = document.getElementById("saveBtn")!;
const fillBtn = document.getElementById("fillBtn")!;
const msgEl = document.getElementById("msg")!;

chrome.storage.local.get(["apiBase", "apiToken"], (res) => {
  apiBaseEl.value = (res.apiBase as string) || "http://localhost:8000/api/v1";
  apiTokenEl.value = (res.apiToken as string) || "careeros-local-extension-dev-token";
});

saveBtn.addEventListener("click", async () => {
  await chrome.storage.local.set({
    apiBase: apiBaseEl.value.trim(),
    apiToken: apiTokenEl.value.trim(),
  });
  msgEl.textContent = "Saved CareerOS API configuration.";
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
