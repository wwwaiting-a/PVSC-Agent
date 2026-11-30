export function fmtClock(iso: string): string {
  const m = iso.match(/T(\d{2}:\d{2}:\d{2})/)
  return m ? m[1] : '--:--:--'
}

export function fmtDate(iso: string): string {
  const m = iso.match(/^(\d{4})-(\d{2})-(\d{2})/)
  if (!m) return ''
  const d = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]))
  const wd = '日一二三四五六'[d.getDay()]
  return `${m[1]}-${m[2]}-${m[3]} 周${wd}`
}

export function fmtHM(iso: string): string {
  const m = iso.match(/T(\d{2}:\d{2})/)
  return m ? m[1] : '--:--'
}

export function clamp(v: number, lo = 0, hi = 1): number {
  return Math.max(lo, Math.min(hi, v))
}

export function signed(v: number, digits = 1): string {
  return `${v > 0 ? '+' : ''}${v.toFixed(digits)}`
}
