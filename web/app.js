const $ = (id) => document.getElementById(id);
const log = $("log");
const input = $("input");
const sendBtn = $("send");
const providerSel = $("provider");
const modelSel = $("model");
const refreshBtn = $("refresh");
const statusEl = $("status");

let state = { provider: "qwen", model: "", providers: [], messages: [], chatId: null, busy: false };

function setStatus(text) {
  statusEl.textContent = text;
}

function addMessage(role, text) {
  const wrap = document.createElement("div");
  wrap.className = "msg " + role;
  const who = document.createElement("div");
  who.className = "who";
  who.textContent = role === "assistant" ? (state.model || state.provider) : role;
  const body = document.createElement("div");
  body.className = "body";
  body.textContent = text;
  wrap.append(who, body);
  log.append(wrap);
  log.scrollTop = log.scrollHeight;
  return body;
}

async function loadProviders() {
  const res = await fetch("/api/providers");
  const data = await res.json();
  state.providers = data.providers;
  providerSel.innerHTML = "";
  for (const p of data.providers) {
    const opt = document.createElement("option");
    opt.value = p.id;
    opt.textContent = p.label;
    providerSel.append(opt);
  }
  const def = data.default || (data.providers[0] && data.providers[0].id);
  state.provider = def;
  providerSel.value = def;
  syncModels();
}

function syncModels() {
  const p = state.providers.find((x) => x.id === state.provider);
  if (!p) return;
  modelSel.innerHTML = "";
  for (const m of p.models) {
    const opt = document.createElement("option");
    opt.value = m;
    opt.textContent = m;
    modelSel.append(opt);
  }
  state.model = p.models[0] || "";
  modelSel.value = state.model;
}

async function refreshModels() {
  setStatus("ambil model…");
  try {
    const res = await fetch("/api/models?provider=" + encodeURIComponent(state.provider));
    const data = await res.json();
    const p = state.providers.find((x) => x.id === state.provider);
    if (data.items && data.items.length) {
      p.models = data.items;
      const keep = p.models.includes(state.model) ? state.model : p.models[0];
      syncModels();
      modelSel.value = keep;
      state.model = keep;
    }
    setStatus(data.error ? "model dari daftar bawaan (" + data.error.slice(0, 60) + ")" : "model terbarui");
  } catch (e) {
    setStatus("gagal ambil model: " + e.message);
  }
}

async function send() {
  const text = input.value.trim();
  if (!text || state.busy) return;
  state.busy = true;
  input.value = "";
  input.style.height = "auto";
  addMessage("user", text);
  state.messages.push({ role: "user", content: text });
  const bodyEl = addMessage("assistant", "");
  let acc = "";
  setStatus("mengirim…");
  try {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        provider: state.provider,
        model: state.model,
        chat_id: state.chatId,
        messages: state.messages,
      }),
    });
    if (!res.ok || !res.body) throw new Error("HTTP " + res.status);
    const reader = res.body.getReader();
    const dec = new TextDecoder();
    let buf = "";
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      const parts = buf.split("\n\n");
      buf = parts.pop();
      for (const part of parts) {
        const line = part.split("\n").find((l) => l.startsWith("data:"));
        if (!line) continue;
        let ev;
        try { ev = JSON.parse(line.slice(5).trim()); } catch { continue; }
        if (ev.type === "delta") {
          acc += ev.text;
          bodyEl.textContent = acc;
          log.scrollTop = log.scrollHeight;
        } else if (ev.type === "meta" && ev.chat_id) {
          state.chatId = ev.chat_id;
        } else if (ev.type === "error") {
          const errEl = addMessage("error", ev.msg);
          setStatus("error");
        } else if (ev.type === "done") {
          setStatus("selesai");
        }
      }
    }
    if (acc) state.messages.push({ role: "assistant", content: acc });
  } catch (e) {
    addMessage("error", e.message);
    setStatus("error");
  } finally {
    state.busy = false;
    setStatus("siap");
  }
}

providerSel.addEventListener("change", () => {
  state.provider = providerSel.value;
  state.messages = [];
  state.chatId = null;
  syncModels();
  setStatus("provider: " + state.provider);
});
modelSel.addEventListener("change", () => {
  state.model = modelSel.value;
  setStatus("model: " + state.model);
});
refreshBtn.addEventListener("click", refreshModels);
sendBtn.addEventListener("click", send);
input.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    send();
  }
});
input.addEventListener("input", () => {
  input.style.height = "auto";
  input.style.height = Math.min(input.scrollHeight, 160) + "px";
});

loadProviders().catch((e) => setStatus("gagal memuat provider: " + e.message));
