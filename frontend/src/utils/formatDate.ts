const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

/** "2024-03-15" → "15 Mar 2024" */
export function formatDate(iso: string): string {
  const d = new Date(iso)
  if (isNaN(d.getTime())) return iso
  return `${d.getDate()} ${MONTHS[d.getMonth()]} ${d.getFullYear()}`
}

/** "2024-03-15" → "15 Mar 2024, 08:05 AM" */
export function formatDateTime(iso: string): string {
  const d = new Date(iso)
  if (isNaN(d.getTime())) return iso
  const h = d.getHours()
  const m = d.getMinutes().toString().padStart(2, '0')
  const ampm = h >= 12 ? 'PM' : 'AM'
  const h12 = h % 12 || 12
  return `${d.getDate()} ${MONTHS[d.getMonth()]} ${d.getFullYear()}, ${h12}:${m} ${ampm}`
}

/** "032024" → "Mar 2024" */
export function formatPeriod(mmyyyy: string): string {
  if (mmyyyy.length !== 6) return mmyyyy
  const month = parseInt(mmyyyy.slice(0, 2), 10)
  const year = mmyyyy.slice(2)
  return `${MONTHS[month - 1] ?? mmyyyy.slice(0, 2)} ${year}`
}

/** "202403" → "Mar 2024" (YYYYMM format from trend data) */
export function formatYYYYMM(yyyymm: string): string {
  if (yyyymm.length !== 6) return yyyymm
  const year = yyyymm.slice(0, 4)
  const month = parseInt(yyyymm.slice(4), 10)
  return `${MONTHS[month - 1] ?? yyyymm.slice(4)} ${year}`
}

/** Returns days remaining until a deadline date. Negative = overdue. */
export function daysUntil(iso: string): number {
  const deadline = new Date(iso)
  const now = new Date()
  return Math.ceil((deadline.getTime() - now.getTime()) / 86_400_000)
}
