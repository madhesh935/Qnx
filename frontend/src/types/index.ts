export type Status = 'supported' | 'supported_with_adapter' | 'driver_required' | 'unsupported' | 'unknown'
export interface Project { id: number; name: string; slug: string; path: string; manifest: Manifest | null }
export interface Manifest {
  name: string; platform: 'qnx' | 'esp32' | 'arduino' | 'generic'; arch: 'x86_64' | 'aarch64le'; language: 'c' | 'c++'
  sources: string[]; include_dirs: string[]; libraries: string[]; cflags: string[]; ldflags: string[]; output: string
  build_config: 'debug' | 'release'; target_id: number | null; fqbn?: string | null
}
export interface Target {
  id: number; name: string; host: string; port: number; username: string; auth_method: 'password' | 'key' | 'agent'; key_path: string | null
  has_secret: boolean; expected_arch: 'x86_64' | 'aarch64le'; target_type: string; profile_id: string | null; remote_dir: string
  host_key_fingerprint: string | null; last_test: any | null
}
export interface TreeNode { name: string; path: string; type: 'file' | 'dir'; size?: number; children?: TreeNode[] }
export interface Diag { file: string; line: number; col: number; severity: 'error' | 'warning' | 'note'; message: string; hint?: string }
export interface Finding {
  file: string; line: number; col: number; api: string; kind: string; category: string; severity: string; status: Status; explanation: string
  suggestion: string | null; adapter: string | null; confidence: number; manual_review: boolean; requires: string[]
}
export interface Notice { id: number; level: 'info' | 'success' | 'warn' | 'error'; text: string; ts: number }
export interface PLEvent { seq: number; ts: number; kind: string; [k: string]: any }
declare global {
  interface Window { pocketlink?: { getConfig(): Promise<{ backendUrl: string; token: string; platform: string; version: string }>; selectFolder(): Promise<string | null>; selectFile(): Promise<string | null> } }
}
