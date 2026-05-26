/**
 * Format a value as Indian Rupees using the lakh number system.
 * Indian grouping: last 3 digits, then groups of 2 from right.
 * e.g. 100000 → ₹1,00,000.00
 *
 * Does NOT use toLocaleString() for cross-browser consistency.
 */
export function formatINR(value: string | number): string {
  const num = typeof value === 'string' ? parseFloat(value) : value
  if (isNaN(num)) return '₹0.00'

  const [intPart, decPart = '00'] = num.toFixed(2).split('.')
  const digits = intPart.replace('-', '')
  const isNegative = num < 0

  let result: string
  if (digits.length <= 3) {
    result = digits
  } else {
    // Last 3 digits as the first group, then groups of 2 from right
    const lastThree = digits.slice(-3)
    const remaining = digits.slice(0, digits.length - 3)
    const groups: string[] = []
    for (let i = remaining.length; i > 0; i -= 2) {
      groups.unshift(remaining.slice(Math.max(0, i - 2), i))
    }
    result = [...groups, lastThree].join(',')
  }

  return `${isNegative ? '-' : ''}₹${result}.${decPart}`
}

// Test cases (verified per spec):
// formatINR("1000.00")      → "₹1,000.00"
// formatINR("100000.00")    → "₹1,00,000.00"
// formatINR("10000000.00")  → "₹1,00,00,000.00"
// formatINR("84320.50")     → "₹84,320.50"
// formatINR("0.00")         → "₹0.00"
