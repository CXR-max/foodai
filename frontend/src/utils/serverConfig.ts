// 手机 App（Capacitor 原生壳）后端地址配置
// - 浏览器开发/部署：默认走 Vite 代理 '/api'（或构建时 VITE_API_BASE）
// - 打包成 APK 后没有 Vite 代理，需要指向真实后端（如 http://192.168.1.121:8000/api）
// - App 内「服务器设置」写入 localStorage，换 Wi-Fi / 换电脑后无需重新打包

const STORAGE_KEY = 'foodai_api_base'
/** 仅用于 UI 预览/自动化测试强制模拟原生环境（?native=1） */
const FORCE_NATIVE_KEY = 'foodai_force_native'

/** 是否运行在 Capacitor 原生壳里（Android / iOS） */
export function isNativeApp(): boolean {
  if (localStorage.getItem(FORCE_NATIVE_KEY) === '1') return true
  const cap = (window as unknown as { Capacitor?: { isNativePlatform?: () => boolean; getPlatform?: () => string } }).Capacitor
  if (!cap) return false
  if (typeof cap.isNativePlatform === 'function') return cap.isNativePlatform()
  return typeof cap.getPlatform === 'function' && cap.getPlatform() !== 'web'
}

/** 把用户输入整理成 .../api 形式：支持只填 IP:端口、带/不带 http、带/不带 /api */
export function normalizeApiBase(raw: string): string {
  let s = (raw || '').trim()
  if (!s) return ''
  if (!/^https?:\/\//i.test(s)) s = `http://${s}`
  s = s.replace(/\/+$/, '')
  if (!/\/api$/i.test(s)) s += '/api'
  return s
}

/** 用户手动保存的后端地址 */
export function getSavedApiBase(): string {
  return normalizeApiBase(localStorage.getItem(STORAGE_KEY) || '')
}

/** 构建时注入的默认地址（方便同一 Wi-Fi 下别人装上就能用） */
export function getDefaultApiBase(): string {
  const env = import.meta.env as ImportMetaEnv & { VITE_DEFAULT_SERVER?: string }
  return normalizeApiBase(env.VITE_DEFAULT_SERVER || '')
}

/** 当前生效的接口前缀 */
export function getApiBase(): string {
  return getSavedApiBase() || getDefaultApiBase() || (import.meta.env.VITE_API_BASE as string | undefined) || '/api'
}

export function saveApiBase(raw: string): string {
  const v = normalizeApiBase(raw)
  if (v) localStorage.setItem(STORAGE_KEY, v)
  else localStorage.removeItem(STORAGE_KEY)
  return v
}

export function resetApiBase(): void {
  localStorage.removeItem(STORAGE_KEY)
}

/** 探测后端是否可达（/api/health），用于设置页的「测试连接」 */
export async function pingServer(apiBase: string, timeoutMs = 4000): Promise<boolean> {
  const base = normalizeApiBase(apiBase)
  if (!base) return false
  const origin = base.replace(/\/api$/, '')
  const ctrl = new AbortController()
  const timer = setTimeout(() => ctrl.abort(), timeoutMs)
  try {
    const resp = await fetch(`${origin}/api/health`, { signal: ctrl.signal, cache: 'no-store' } as RequestInit)
    if (!resp.ok) return false
    const data = await resp.json()
    return data?.status === 'ok'
  } catch {
    return false
  } finally {
    clearTimeout(timer)
  }
}
