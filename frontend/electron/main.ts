/* PocketLink Electron main process: starts the Python backend, waits for readiness, opens the window, shuts everything down cleanly. */
import { app, BrowserWindow, dialog, ipcMain, shell } from 'electron'
import { ChildProcess, spawn, spawnSync } from 'node:child_process'
import * as crypto from 'node:crypto'
import * as fs from 'node:fs'
import * as http from 'node:http'
import * as net from 'node:net'
import * as path from 'node:path'

let backend: ChildProcess | null = null
let backendUrl = ''
const token = crypto.randomBytes(24).toString('hex')
let quitting = false
let backendLog = ''

const isWin = process.platform === 'win32'
const repoRoot = app.isPackaged ? process.resourcesPath : path.resolve(__dirname, '..', '..')

function freePort(): Promise<number> {
  return new Promise((resolve, reject) => {
    const s = net.createServer()
    s.listen(0, '127.0.0.1', () => { const p = (s.address() as net.AddressInfo).port; s.close(() => resolve(p)) })
    s.on('error', reject)
  })
}

function findPython(): string | null {
  const cands: string[] = []
  if (process.env.POCKETLINK_PYTHON) cands.push(process.env.POCKETLINK_PYTHON)
  const venv = path.join(repoRoot, 'backend', '.venv', isWin ? 'Scripts/python.exe' : 'bin/python')
  cands.push(venv)
  cands.push(isWin ? 'python' : 'python3', 'python', 'py')
  for (const c of cands) {
    if (path.isAbsolute(c) && !fs.existsSync(c)) continue
    const r = spawnSync(c, ['-c', 'import fastapi, uvicorn, serial, paramiko, sqlalchemy'], { encoding: 'utf8' })
    if (r.status === 0) return c
  }
  return null
}

function health(url: string): Promise<boolean> {
  return new Promise((resolve) => {
    const req = http.get(url + '/api/health', { timeout: 1500 }, (res) => { res.resume(); resolve(res.statusCode === 200) })
    req.on('error', () => resolve(false)); req.on('timeout', () => { req.destroy(); resolve(false) })
  })
}

async function startBackend(): Promise<void> {
  const py = findPython()
  if (!py) throw new Error('No Python interpreter with the backend dependencies was found.\nRun: scripts/setup.sh (Linux/macOS) or scripts\\setup.bat (Windows), or set POCKETLINK_PYTHON.')
  const port = await freePort()
  backendUrl = `http://127.0.0.1:${port}`
  backend = spawn(py, ['-m', 'app.main'], {
    cwd: path.join(repoRoot, 'backend'),
    env: { ...process.env, POCKETLINK_PORT: String(port), POCKETLINK_TOKEN: token, POCKETLINK_RESOURCES: repoRoot, POCKETLINK_PARENT_PID: String(process.pid), PYTHONUNBUFFERED: '1' },
    stdio: ['ignore', 'pipe', 'pipe'], detached: !isWin,
  })
  const keep = (b: Buffer) => { backendLog = (backendLog + b.toString()).slice(-8000) }
  backend.stdout?.on('data', keep); backend.stderr?.on('data', keep)
  backend.on('exit', (code) => { if (!quitting) dialog.showErrorBox('PocketLink backend stopped', `Exit code ${code}\n\n${backendLog.slice(-1500)}`) })
  for (let i = 0; i < 80; i++) {
    if (await health(backendUrl)) return
    if (backend.exitCode !== null) break
    await new Promise((r) => setTimeout(r, 250))
  }
  throw new Error('Backend did not become ready.\n\n' + backendLog.slice(-1500))
}

function backendAlive(): boolean { return !!backend && backend.exitCode === null && backend.signalCode === null }

/** SIGTERM the backend's process group, escalate to SIGKILL after 2.5 s (Windows: taskkill /T /F). Resolves when it is gone. */
function stopBackend(): Promise<void> {
  return new Promise((resolve) => {
    if (!backend || !backendAlive()) return resolve()
    const b = backend
    const done = () => { clearTimeout(timer); resolve() }
    b.once('exit', done)
    const timer = setTimeout(() => {
      try { if (isWin) spawnSync('taskkill', ['/pid', String(b.pid), '/T', '/F']); else process.kill(-b.pid!, 'SIGKILL') } catch { /* gone */ }
      setTimeout(resolve, 300)
    }, 2500)
    try { if (isWin) spawnSync('taskkill', ['/pid', String(b.pid), '/T', '/F']); else process.kill(-b.pid!, 'SIGTERM') } catch { done() }
  })
}

/** Only official Raspberry Pi / QNX / Espressif documentation and sign-in pages may be opened in the system browser. */
const ALLOWED_HOSTS = [/^connect\.raspberrypi\.com$/, /^(www\.)?raspberrypi\.com$/, /^www\.qnx\.com$/, /^docs\.espressif\.com$/, /^docs\.arduino\.cc$/]
function externalAllowed(u: string): boolean {
  try { const x = new URL(u); return x.protocol === 'https:' && ALLOWED_HOSTS.some((r) => r.test(x.hostname)) } catch { return false }
}

async function createWindow(): Promise<void> {
  const win = new BrowserWindow({
    width: 1480, height: 920, minWidth: 1100, minHeight: 700, backgroundColor: '#0b1220', title: 'PocketLink',
    webPreferences: { preload: path.join(__dirname, 'preload.cjs'), contextIsolation: true, nodeIntegration: false, sandbox: true },
  })
  win.webContents.setWindowOpenHandler(({ url }) => { if (externalAllowed(url)) shell.openExternal(url); return { action: 'deny' } })
  win.setMenuBarVisibility(false)
  const dev = process.env.VITE_DEV_SERVER_URL
  if (dev) await win.loadURL(dev)
  else await win.loadFile(path.join(__dirname, '..', 'dist', 'index.html'))
}

ipcMain.handle('pocketlink:config', () => ({ backendUrl, token, platform: process.platform, version: app.getVersion() }))
ipcMain.handle('pocketlink:select-folder', async () => {
  const r = await dialog.showOpenDialog({ properties: ['openDirectory'] }); return r.canceled ? null : r.filePaths[0]
})
ipcMain.handle('pocketlink:select-file', async () => {
  const r = await dialog.showOpenDialog({ properties: ['openFile'] }); return r.canceled ? null : r.filePaths[0]
})

if (process.env.POCKETLINK_NO_SANDBOX === '1') { app.commandLine.appendSwitch('no-sandbox') }
const lock = app.requestSingleInstanceLock()
if (!lock) app.quit()
app.whenReady().then(async () => {
  try { await startBackend() } catch (e) {
    dialog.showErrorBox('PocketLink could not start its backend', String((e as Error).message)); app.quit(); return
  }
  await createWindow()
})
let stopping = false
app.on('before-quit', (e) => {
  quitting = true
  if (backendAlive() && !stopping) {
    e.preventDefault(); stopping = true
    stopBackend().finally(() => app.quit())
  }
})
app.on('window-all-closed', () => app.quit())
process.on('exit', () => { if (backendAlive()) { try { if (isWin) spawnSync('taskkill', ['/pid', String(backend!.pid), '/T', '/F']); else process.kill(-backend!.pid!, 'SIGKILL') } catch { /* gone */ } } })
