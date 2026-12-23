// 社区通用小工具：头像底色、首字、相对时间
// 没有上传头像时用「首字 + 稳定底色」占位，同一个人永远同一个颜色

const PALETTE = [
  '#c2e07c', '#f0d48a', '#a8d8c8', '#e9b9a8', '#c9c4ef',
  '#f2c6a0', '#a9cbe8', '#d9c2e8', '#b9dfae', '#e8cf9b',
]

export function avatarColor(uid = 0): string {
  const n = Math.abs(Number(uid) || 0)
  return PALETTE[n % PALETTE.length]
}

export function initial(name?: string | null): string {
  const s = (name || '').trim()
  return s ? s.slice(0, 1).toUpperCase() : '?'
}

/** 2026-12-02T15:07:35 → 刚刚 / 5 分钟前 / 3 小时前 / 昨天 / 12月2日 */
export function timeAgo(iso?: string | null): string {
  if (!iso) return ''
  const t = new Date(iso)
  if (Number.isNaN(t.getTime())) return ''
  const diff = Date.now() - t.getTime()
  const min = Math.floor(diff / 60000)
  if (min < 1) return '刚刚'
  if (min < 60) return `${min} 分钟前`
  const hour = Math.floor(min / 60)
  if (hour < 24) return `${hour} 小时前`
  const day = Math.floor(hour / 24)
  if (day === 1) return '昨天'
  if (day < 7) return `${day} 天前`
  return `${t.getMonth() + 1}月${t.getDate()}日`
}

/** 聊天气泡时间：今天只显示时分，跨天带日期 */
export function chatTime(iso?: string | null): string {
  if (!iso) return ''
  const t = new Date(iso)
  if (Number.isNaN(t.getTime())) return ''
  const hh = String(t.getHours()).padStart(2, '0')
  const mm = String(t.getMinutes()).padStart(2, '0')
  const today = new Date()
  const sameDay = t.toDateString() === today.toDateString()
  return sameDay ? `${hh}:${mm}` : `${t.getMonth() + 1}/${t.getDate()} ${hh}:${mm}`
}
