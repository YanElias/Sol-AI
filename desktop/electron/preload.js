const { contextBridge } = require("electron");

contextBridge.exposeInMainWorld("solDesktop", Object.freeze({
  appName: "Sol AI Desktop",
  version: "0.1.0"
}));
