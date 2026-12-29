/* Always use a relative API path — NEVER hardcode a local development origin */
const API_BASE = "/api";
let token = sessionStorage.getItem("edxso_token") || "";
let pollTimer = null;

const loginPanel = document.getElementById("login-panel");
const studioPanel = document.getElementById("studio-panel");
const userBadge = document.getElementById("user-badge");
const loginError = document.getElementById("login-error");
const genStatus = document.getElementById("gen-status");
const jobsBody = document.getElementById("jobs-body");

function authHeaders() {
  return {
    "Content-Type": "application/json",
    "Authorization": `Bearer ${token}`,
  };
}

function showLoggedOut() {
  token = "";
  sessionStorage.removeItem("edxso_token");
  if (pollTimer) clearInterval(pollTimer);
  loginPanel.classList.remove("hidden");
  studioPanel.classList.add("hidden");
  userBadge.classList.add("hidden");
}

function showLoggedIn() {
  loginPanel.classList.add("hidden");
  studioPanel.classList.remove("hidden");
  userBadge.classList.remove("hidden");
  refreshAll();
  if (pollTimer) clearInterval(pollTimer);
  pollTimer = setInterval(refreshAll, 5000);
}

async function refreshAll() {
  if (!token) return;
  try {
    const meRes = await fetch(`${API_BASE}/me`, { headers: authHeaders() });
    if (meRes.status === 401) {
      showLoggedOut();
      return;
    }
    const me = await meRes.json();
    userBadge.textContent = `${me.email} (${me.role})`;
    document.getElementById("credit-total").textContent = me.credit_balance;
    document.getElementById("credit-reserved").textContent = me.reserved_credits;
    document.getElementById("credit-available").textContent = me.available_credits;

    const jobsRes = await fetch(`${API_BASE}/jobs`, { headers: authHeaders() });
    const data = await jobsRes.json();
    renderJobs(data.jobs || []);
  } catch (err) {
    genStatus.textContent = "Unable to reach API. Please check service status.";
    genStatus.classList.remove("hidden");
  }
}

function renderJobs(jobs) {
  jobsBody.innerHTML = "";
  for (const job of jobs) {
    const tr = document.createElement("tr");

    const idTd = document.createElement("td");
    idTd.textContent = job.id.slice(0, 8) + "…";
    idTd.title = job.id;

    const sumTd = document.createElement("td");
    sumTd.textContent = job.prompt_summary;

    const statusTd = document.createElement("td");
    statusTd.textContent = job.status;
    statusTd.className = `pill pill-${job.status}`;

    const credTd = document.createElement("td");
    credTd.textContent = `${job.credit_cost} (${job.credit_status})`;

    const retryTd = document.createElement("td");
    retryTd.textContent = `${job.retry_count}/${job.max_retries}`;

    const actTd = document.createElement("td");
    if (job.status === "failed" && job.retry_count < job.max_retries) {
      const btn = document.createElement("button");
      btn.className = "secondary small";
      btn.textContent = "Retry";
      btn.addEventListener("click", () => retryJob(job.id));
      actTd.appendChild(btn);
    } else if (job.status === "succeeded" && job.output_url) {
      actTd.textContent = "Ready (demo URL)";
    } else {
      actTd.textContent = "—";
    }

    tr.append(idTd, sumTd, statusTd, credTd, retryTd, actTd);
    jobsBody.appendChild(tr);
  }
}

async function retryJob(jobId) {
  const res = await fetch(`${API_BASE}/jobs/${jobId}/retry`, {
    method: "POST",
    headers: authHeaders(),
  });
  const data = await res.json();
  genStatus.textContent = res.ok
    ? `Job ${jobId.slice(0, 8)} re-queued (retry ${data.retry_count}).`
    : (data.detail || "Retry failed.");
  genStatus.classList.remove("hidden");
  refreshAll();
}

document.getElementById("login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  loginError.classList.add("hidden");
  const email = document.getElementById("email").value;
  const password = document.getElementById("password").value;
  const res = await fetch(`${API_BASE}/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
  const data = await res.json();
  if (!res.ok) {
    loginError.textContent = data.detail || "Login failed.";
    loginError.classList.remove("hidden");
    return;
  }
  token = data.access_token;
  sessionStorage.setItem("edxso_token", token);
  showLoggedIn();
});

document.getElementById("generate-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const prompt_summary = document.getElementById("prompt").value.trim();
  const simulate_failure = document.getElementById("simulate-failure").checked;
  const idempotency_key = crypto.randomUUID();
  const res = await fetch(`${API_BASE}/generate`, {
    method: "POST",
    headers: { ...authHeaders(), "Idempotency-Key": idempotency_key },
    body: JSON.stringify({ prompt_summary, simulate_failure }),
  });
  const data = await res.json();
  genStatus.textContent = res.ok
    ? `Queued job ${data.job_id.slice(0, 8)}… (${data.credit_cost} credits ${data.credit_status}).`
    : (data.detail || "Could not queue job.");
  genStatus.classList.remove("hidden");
  document.getElementById("prompt").value = "";
  refreshAll();
});

document.getElementById("refresh-btn").addEventListener("click", refreshAll);
document.getElementById("logout-btn").addEventListener("click", showLoggedOut);

if (token) {
  showLoggedIn();
}
