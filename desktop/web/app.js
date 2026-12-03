const token = new URLSearchParams(location.search).get("token") || "";
const $ = (id) => document.getElementById(id);
const messages = $("messages");
const input = $("message-input");
const sendButton = $("send-button");
let busy = false;

async function api(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: {
      "Authorization": "Bearer " + token,
      ...(options.body ? { "Content-Type": "application/json" } : {}),
      ...(options.headers || {})
    }
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || "Falha na comunicação com o agente.");
  return data;
}

function addMessage(role, text) {
  $("welcome").classList.add("hidden");
  const item = document.createElement("div");
  item.className = "message " + role;
  const avatar = document.createElement("div");
  avatar.className = "avatar";
  avatar.textContent = role === "user" ? "Y" : "☀";
  const bubble = document.createElement("div");
  bubble.className = "bubble";
  bubble.textContent = text;
  item.append(avatar, bubble);
  messages.append(item);
  messages.scrollTop = messages.scrollHeight;
  return bubble;
}

async function refreshStatus() {
  try {
    const status = await api("/api/status");
    $("connection-dot").parentElement.classList.add("online");
    $("connection-label").textContent = "Agente conectado";
    $("model-status").textContent = status.model_available
      ? (status.chat_running ? "Modelo disponível · chat iniciado" : "Modelo disponível · aguardando conversa")
      : "Modelo ainda não treinado";
  } catch (error) {
    $("connection-dot").parentElement.classList.remove("online");
    $("connection-label").textContent = "Agente desconectado";
    $("model-status").textContent = error.message;
  }
}

async function sendMessage(message) {
  if (busy || !message.trim()) return;
  busy = true;
  sendButton.disabled = true;
  addMessage("user", message.trim());
  const waiting = addMessage("assistant", "A Sol está pensando...");
  try {
    const result = await api("/api/chat", {
      method: "POST",
      body: JSON.stringify({ message: message.trim() })
    });
    waiting.textContent = result.reply;
  } catch (error) {
    waiting.textContent = "Não consegui falar com a Sol: " + error.message;
  } finally {
    busy = false;
    sendButton.disabled = false;
    input.focus();
    messages.scrollTop = messages.scrollHeight;
    refreshStatus();
  }
}

$("chat-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const message = input.value;
  if (!message.trim()) return;
  input.value = "";
  input.style.height = "auto";
  sendMessage(message);
});
input.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    $("chat-form").requestSubmit();
  }
});
input.addEventListener("input", () => {
  input.style.height = "auto";
  input.style.height = Math.min(input.scrollHeight, 130) + "px";
});
document.querySelectorAll(".suggestion").forEach((button) => {
  button.addEventListener("click", () => sendMessage(button.dataset.prompt || ""));
});

function showView(view) {
  const chat = view === "chat";
  $("chat-view").classList.toggle("hidden", !chat);
  $("screen-view").classList.toggle("hidden", chat);
  $("nav-chat").classList.toggle("active", chat);
  $("nav-screen").classList.toggle("active", !chat);
  $("page-title").textContent = chat ? "Conversa" : "Captura de tela";
}
$("nav-chat").addEventListener("click", () => showView("chat"));
$("nav-screen").addEventListener("click", () => showView("screen"));
$("refresh-status").addEventListener("click", refreshStatus);

$("capture-button").addEventListener("click", async () => {
  const button = $("capture-button");
  const note = $("screen-note");
  button.disabled = true;
  button.textContent = "Capturando...";
  note.textContent = "Aguardando a captura local...";
  try {
    const result = await api("/api/screen", { method: "POST", body: "{}" });
    $("screen-image").src = "data:" + result.mime + ";base64," + result.image;
    $("screen-image").classList.remove("hidden");
    document.querySelector(".screen-placeholder").classList.add("hidden");
    note.textContent = "Captura feita sob sua solicitação. A imagem está apenas nesta sessão local.";
  } catch (error) {
    note.textContent = error.message;
  } finally {
    button.disabled = false;
    button.textContent = "▣ Capturar agora";
  }
});
refreshStatus();
