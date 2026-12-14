function detectPortal(hostname: string): string {
  const portals = [
    "linkedin",
    "naukri",
    "instahyre",
    "indeed",
    "hirepro",
    "wellfound",
    "workatastartup",
    "unstop",
    "myworkdayjobs",
    "greenhouse",
    "lever",
  ];
  return portals.find((p) => hostname.includes(p)) || hostname;
}

let clippedJobId: string | null = null;

function getJobIdFromUrl(): string | null {
  if (clippedJobId) return clippedJobId;
  try {
    const u = new URL(window.location.href);
    return u.searchParams.get("careeros_job_id");
  } catch {
    return null;
  }
}

function setNativeInputValue(el: HTMLInputElement | HTMLTextAreaElement, value: string) {
  const proto =
    el instanceof HTMLTextAreaElement
      ? HTMLTextAreaElement.prototype
      : HTMLInputElement.prototype;
  const setter = Object.getOwnPropertyDescriptor(proto, "value")?.set;
  if (setter) setter.call(el, value);
  else el.value = value;
  el.dispatchEvent(new Event("input", { bubbles: true }));
  el.dispatchEvent(new Event("change", { bubbles: true }));
}

function matchFieldKey(el: HTMLElement): string | null {
  const attrs = [
    el.getAttribute("name"),
    el.getAttribute("id"),
    el.getAttribute("placeholder"),
    el.getAttribute("aria-label"),
  ]
    .filter(Boolean)
    .join(" ")
    .toLowerCase();

  if (attrs.includes("first") && attrs.includes("name")) return "first_name";
  if (attrs.includes("last") && attrs.includes("name")) return "last_name";
  if (attrs.includes("full") && attrs.includes("name")) return "full_name";
  if (attrs.includes("email")) return "email";
  if (attrs.includes("phone") || attrs.includes("mobile")) return "phone";
  if (attrs.includes("linkedin")) return "linkedin";
  if (attrs.includes("github")) return "github";
  if (attrs.includes("portfolio") || attrs.includes("website")) return "portfolio";
  if (attrs.includes("city") || attrs.includes("location")) return "location";
  if (attrs.includes("cgpa") || attrs.includes("gpa")) return "cgpa";
  if (attrs.includes("graduation") || attrs.includes("grad_year")) return "graduation_year";
  if (attrs.includes("cover")) return "cover_letter";
  return null;
}

async function attachResumePdf(apiOrigin: string, resumeUrl: string): Promise<boolean> {
  if (!resumeUrl) return false;
  const fileInputs = Array.from(
    document.querySelectorAll<HTMLInputElement>('input[type="file"]')
  );
  if (fileInputs.length === 0) return false;

  try {
    const res = await new Promise<any>((resolve) => {
      chrome.runtime.sendMessage(
        { type: "CAREEROS_FETCH_RESUME_PDF", apiOrigin, resumeUrl },
        resolve
      );
    });
    if (!res?.ok || !res.base64) return false;
    const binary = atob(res.base64 as string);
    const bytes = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i++) {
      bytes[i] = binary.charCodeAt(i);
    }
    const file = new File([bytes], "CareerOS_Tailored_Resume.pdf", {
      type: "application/pdf",
    });
    const dt = new DataTransfer();
    dt.items.add(file);
    fileInputs[0].files = dt.files;
    fileInputs[0].dispatchEvent(new Event("change", { bubbles: true }));
    return true;
  } catch {
    return false;
  }
}

async function runAutofill(): Promise<{ filled: number; attached: boolean }> {
  const inputs = Array.from(
    document.querySelectorAll<HTMLInputElement | HTMLTextAreaElement>(
      'input:not([type="hidden"]):not([type="file"]):not([type="submit"]), textarea'
    )
  );
  const detectedFields = inputs
    .map((el) => el.getAttribute("name") || el.getAttribute("id") || "")
    .filter(Boolean);

  const jobId = getJobIdFromUrl();

  const res = await new Promise<any>((resolve) => {
    chrome.runtime.sendMessage(
      {
        type: "CAREEROS_AUTOFILL_FETCH",
        pageUrl: window.location.href,
        jobId,
        detectedFields,
      },
      resolve
    );
  });

  if (!res?.ok || !res.data?.field_values) {
    return { filled: 0, attached: false };
  }

  const values = res.data.field_values as Record<string, string>;
  let filled = 0;
  for (const el of inputs) {
    const key = matchFieldKey(el);
    if (key && values[key]) {
      setNativeInputValue(el, String(values[key]));
      filled += 1;
    }
  }

  const attached = await attachResumePdf(res.apiOrigin, values.resume_url);
  return { filled, attached };
}

function mountFloatingHud() {
  if (document.getElementById("careeros-hud-host")) return;

  const host = document.createElement("div");
  host.id = "careeros-hud-host";
  host.style.position = "fixed";
  host.style.bottom = "18px";
  host.style.right = "18px";
  host.style.zIndex = "2147483647";

  const shadow = host.attachShadow({ mode: "open" });
  shadow.innerHTML = `
    <style>
      .pill {
        font-family: Inter, -apple-system, sans-serif;
        background: #111113;
        color: #FAFAFA;
        border: 1px solid #27272A;
        border-radius: 8px;
        padding: 10px 12px;
        display: flex;
        align-items: center;
        gap: 10px;
        font-size: 12px;
      }
      .badge {
        font-family: ui-monospace, monospace;
        font-size: 10px;
        padding: 2px 6px;
        border-radius: 4px;
        border: 1px solid #27272A;
        color: #10B981;
      }
      button {
        background: #18181B;
        color: #FAFAFA;
        border: 1px solid #27272A;
        border-radius: 5px;
        padding: 5px 10px;
        font-size: 11px;
        cursor: pointer;
      }
      button.primary {
        background: #059669;
        border-color: #059669;
      }
      .status { color: #A1A1AA; font-size: 11px; }
    </style>
    <div class="pill">
      <span class="badge">CareerOS</span>
      <span class="status" id="status">Ready (${detectPortal(window.location.hostname)})</span>
      <button id="clip-btn">Clip & Score</button>
      <button id="fill-btn">Auto-Fill</button>
      <button id="log-btn" class="primary">Review & Log Applied</button>
    </div>
  `;

  document.body.appendChild(host);

  const statusEl = shadow.getElementById("status")!;
  const clipBtn = shadow.getElementById("clip-btn")!;
  const fillBtn = shadow.getElementById("fill-btn")!;
  const logBtn = shadow.getElementById("log-btn")!;

  clipBtn.addEventListener("click", () => {
    statusEl.textContent = "Scoring JD...";
    const heading =
      document.querySelector("h1")?.textContent?.trim() ||
      document.title.split("|")[0]?.trim() ||
      "Portal Role";
    const portal = detectPortal(window.location.hostname);
    const bodyText = (document.body.innerText || "").slice(0, 8000);
    chrome.runtime.sendMessage(
      {
        type: "CAREEROS_CLIP_JOB",
        payload: {
          title: heading,
          organization: portal.charAt(0).toUpperCase() + portal.slice(1),
          page_url: window.location.href,
          portal,
          description_raw: bodyText,
        },
      },
      (res) => {
        if (res?.ok && res.data?.job_id) {
          clippedJobId = res.data.job_id;
          statusEl.textContent = `${res.data.eligibility_status} (${Math.round(res.data.match_score)}%) — saved`;
        } else {
          statusEl.textContent = "Clip failed — check API";
        }
      }
    );
  });

  fillBtn.addEventListener("click", async () => {
    statusEl.textContent = "Filling...";
    const { filled, attached } = await runAutofill();
    statusEl.textContent = `Filled ${filled} fields${attached ? " + PDF" : ""} — review before submit`;
  });

  logBtn.addEventListener("click", () => {
    chrome.runtime.sendMessage(
      {
        type: "CAREEROS_CONFIRM_SUBMIT",
        jobId: getJobIdFromUrl(),
        pageUrl: window.location.href,
        portal: detectPortal(window.location.hostname),
      },
      (res) => {
        statusEl.textContent = res?.ok
          ? "Logged as APPLIED in CareerOS"
          : "API unreachable — retry";
      }
    );
  });
}

mountFloatingHud();

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (msg.type === "TRIGGER_AUTOFILL_FROM_POPUP") {
    runAutofill().then(sendResponse);
    return true;
  }
  return false;
});
