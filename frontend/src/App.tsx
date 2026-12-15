import { Component, useEffect, type ReactNode } from 'react'
import { Banner } from './components/ui'
import { useEvents } from './hooks/useEvents'
import { Shell } from './layouts/Shell'
import BuildDeploy from './pages/BuildDeploy'
import CodeWorkspace from './pages/CodeWorkspace'
import CompatibilityScanner from './pages/CompatibilityScanner'
import DeviceManager from './pages/DeviceManager'
import FileExplorer from './pages/FileExplorer'
import GpioController from './pages/GpioController'
import HardwareMonitor from './pages/HardwareMonitor'
import OSProvisioning from './pages/OSProvisioning'
import PackageManager from './pages/PackageManager'
import PeripheralManager from './pages/PeripheralManager'
import PiConnect from './pages/PiConnect'
import RemoteDesktop from './pages/RemoteDesktop'
import RemoteTerminal from './pages/RemoteTerminal'
import USBConnect from './pages/USBConnect'
import HardwareIntelligence from './pages/HardwareIntelligence'
import IpcInspector from './pages/IpcInspector'
import MigrationStudio from './pages/MigrationStudio'
import Overview from './pages/Overview'
import RealTimeAnalyzer from './pages/RealTimeAnalyzer'
import Reports from './pages/Reports'
import SerialMonitor from './pages/SerialMonitor'
import Settings from './pages/Settings'
import VirtualLab from './pages/VirtualLab'
import { initBackend } from './services/api'
import { useApp, type PageId } from './stores/app'

const PAGES: Record<PageId, () => ReactNode> = {
  overview: Overview, devices: DeviceManager, usb: USBConnect, desktop: RemoteDesktop, terminal: RemoteTerminal, files: FileExplorer, piconnect: PiConnect, monitor: HardwareMonitor, gpio: GpioController, periph: PeripheralManager, provision: OSProvisioning, packages: PackageManager, workspace: CodeWorkspace, hardware: HardwareIntelligence, scanner: CompatibilityScanner,
  migration: MigrationStudio, build: BuildDeploy, realtime: RealTimeAnalyzer, ipc: IpcInspector, vlab: VirtualLab, serial: SerialMonitor, reports: Reports, settings: Settings,
}

class Boundary extends Component<{ children: ReactNode; page: string }, { err: Error | null }> {
  state = { err: null as Error | null }
  static getDerivedStateFromError(err: Error) { return { err } }
  componentDidUpdate(p: { page: string }) { if (p.page !== this.props.page && this.state.err) this.setState({ err: null }) }
  render() { return this.state.err ? <div className="p-5"><Banner kind="error" title="This page crashed">{this.state.err.message}</Banner></div> : this.props.children }
}

export default function App() {
  const { page, setPage, refreshEnv, loadProjects, loadTargets } = useApp()
  useEvents()
  useEffect(() => {
    initBackend().then(() => { refreshEnv(); loadProjects().catch(() => {}); loadTargets().catch(() => {}) })
    const onHash = () => { const h = location.hash.replace('#/', '') as PageId; if (h in PAGES) useApp.setState({ page: h }) }
    window.addEventListener('hashchange', onHash)
    if (!(page in PAGES)) setPage('overview')
    return () => window.removeEventListener('hashchange', onHash)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  const Page = PAGES[page] ?? Overview
  return <Shell><Boundary page={page}><Page /></Boundary></Shell>
}
