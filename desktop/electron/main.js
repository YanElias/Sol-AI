const { app, BrowserWindow, shell } = require("electron");
const { spawn } = require("node:child_process");
const path = require("node:path");

let agent = null;
let mainWindow = null;
let readyUrl = null;
let startupBuffer = "";

function startAgent() {
  const root = path.resolve(__dirname, "../..");
  const script = path.join(root, "desktop", "agent.py");
  const python = process.env.SOL_PYTHON || "python3";

  agent = spawn(python, [script], {
    cwd: root,
    env: { ...process.env, SOL_DESKTOP_PORT: process.env.SOL_DESKTOP_PORT || "8765" },
    stdio: ["ignore", "pipe", "pipe"]
  });

  agent.stdout.setEncoding("utf8");
  agent.stdout.on("data", (chunk) => {
    startupBuffer += chunk;
    const lines = startupBuffer.split(/\r?\n/);
    startupBuffer = lines.pop() || "";
    for (const line of lines) {
      if (line.startsWith("SOL_DESKTOP_READY|")) {
        readyUrl = line.slice("SOL_DESKTOP_READY|".length);
        createWindow();
      } else if (line.trim()) {
        process.stdout.write("[Sol Agent] " + line + "\n");
      }
    }
  });

  agent.stderr.setEncoding("utf8");
  agent.stderr.on("data", (chunk) => process.stderr.write("[Sol Agent] " + chunk));
  agent.on("error", (error) => {
    console.error("Não foi possível iniciar o agente Python:", error);
    app.quit();
  });
  agent.on("exit", (code) => {
    if (!app.isQuitting) console.log("Agente finalizado:", code);
  });
}

function createWindow() {
  if (mainWindow || !readyUrl) return;
  mainWindow = new BrowserWindow({
    width: 1180, height: 790, minWidth: 760, minHeight: 580,
    backgroundColor: "#151611", title: "Sol AI Desktop",
    autoHideMenuBar: true,
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true, nodeIntegration: false, sandbox: true
    }
  });
  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith("https://")) shell.openExternal(url);
    return { action: "deny" };
  });
  mainWindow.loadURL(readyUrl);
  mainWindow.on("closed", () => { mainWindow = null; });
}

app.whenReady().then(startAgent);
app.on("before-quit", () => {
  app.isQuitting = true;
  if (agent && !agent.killed) agent.kill("SIGTERM");
});
app.on("window-all-closed", () => app.quit());
