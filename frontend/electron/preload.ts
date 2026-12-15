import { contextBridge, ipcRenderer } from 'electron'

contextBridge.exposeInMainWorld('pocketlink', {
  getConfig: () => ipcRenderer.invoke('pocketlink:config'),
  selectFolder: () => ipcRenderer.invoke('pocketlink:select-folder'),
  selectFile: () => ipcRenderer.invoke('pocketlink:select-file'),
})
