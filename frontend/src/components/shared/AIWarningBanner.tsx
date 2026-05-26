import { AlertTriangle } from 'lucide-react'

export function AIWarningBanner() {
  return (
    <div
      aria-label="AI usage disclaimer"
      role="banner"
      style={{
        background: 'var(--warning-bg)',
        borderBottom: '1px solid var(--warning-border)',
        color: 'var(--warning-text)',
        display: 'flex',
        alignItems: 'center',
        gap: '10px',
        padding: '8px 20px',
        fontSize: 'var(--text-sm)',
        lineHeight: '1.5',
      }}
    >
      <AlertTriangle size={15} style={{ flexShrink: 0, color: 'var(--warning-text)' }} aria-hidden="true" />
      <span>
        GST-IA uses AI to generate summaries and notice responses. AI can make mistakes — always verify results before
        filing.{' '}
        <a
          href="https://support.anthropic.com/en/articles/8525154-claude-is-providing-incorrect-or-misleading-responses-what-s-going-on"
          target="_blank"
          rel="noopener noreferrer"
          style={{ color: 'var(--accent-primary)', textDecoration: 'none' }}
          onMouseEnter={(e) => ((e.target as HTMLAnchorElement).style.textDecoration = 'underline')}
          onMouseLeave={(e) => ((e.target as HTMLAnchorElement).style.textDecoration = 'none')}
        >
          Learn more about AI limitations
        </a>
      </span>
    </div>
  )
}
