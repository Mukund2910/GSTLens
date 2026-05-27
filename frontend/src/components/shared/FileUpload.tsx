import { useState, useRef, type DragEvent, type ChangeEvent } from 'react'
import { Upload, CheckCircle, AlertCircle, X } from 'lucide-react'

interface Props {
  label: string
  accept: string[]
  helpText?: string
  required?: boolean
  onFile: (file: File) => void
}

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

export function FileUpload({ label, accept, helpText, required = false, onFile }: Props) {
  const [dragOver, setDragOver] = useState(false)
  const [selectedFile, setSelectedFile] = useState<File | null>(null)
  const [error, setError] = useState<string | null>(null)
  const inputRef = useRef<HTMLInputElement>(null)

  function validateFile(file: File): boolean {
    const ext = '.' + file.name.split('.').pop()?.toLowerCase()
    if (!accept.includes(ext)) {
      setError(`Invalid file type. Accepted: ${accept.join(', ')}`)
      return false
    }
    if (file.size > 50 * 1024 * 1024) {
      setError('File exceeds 50 MB limit.')
      return false
    }
    return true
  }

  function handleFile(file: File) {
    setError(null)
    if (validateFile(file)) {
      setSelectedFile(file)
      onFile(file)
    }
  }

  function onDrop(e: DragEvent<HTMLDivElement>) {
    e.preventDefault()
    setDragOver(false)
    const file = e.dataTransfer.files[0]
    if (file) handleFile(file)
  }

  function onChange(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0]
    if (file) handleFile(file)
  }

  function clear(e: React.MouseEvent) {
    e.stopPropagation()
    setSelectedFile(null)
    setError(null)
    if (inputRef.current) inputRef.current.value = ''
  }

  const isHovered = dragOver

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
      <label style={{ fontSize: 'var(--text-sm)', fontWeight: 500, color: 'var(--text-primary)' }}>
        {label}
        {required && <span style={{ color: 'var(--danger-text)', marginLeft: '2px' }}>*</span>}
      </label>

      <div
        onClick={() => inputRef.current?.click()}
        onDragOver={(e) => { e.preventDefault(); setDragOver(true) }}
        onDragLeave={() => setDragOver(false)}
        onDrop={onDrop}
        style={{
          background: isHovered ? 'var(--accent-subtle)' : 'var(--bg-elevated)',
          border: `1.5px dashed ${isHovered ? 'var(--accent-primary)' : error ? 'var(--danger-border)' : 'var(--border-medium)'}`,
          borderRadius: '10px',
          padding: '20px',
          cursor: 'pointer',
          transition: 'border-color 150ms ease, background 150ms ease',
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          gap: '8px',
          minHeight: '100px',
          justifyContent: 'center',
        }}
      >
        <input
          ref={inputRef}
          type="file"
          accept={accept.join(',')}
          onChange={onChange}
          style={{ display: 'none' }}
          aria-label={label}
        />

        {selectedFile ? (
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <CheckCircle size={18} style={{ color: 'var(--success-text)' }} />
            <span style={{ fontSize: 'var(--text-sm)', color: 'var(--text-primary)', fontWeight: 500 }}>
              {selectedFile.name}
            </span>
            <span style={{ fontSize: 'var(--text-xs)', color: 'var(--text-tertiary)' }}>
              ({formatSize(selectedFile.size)})
            </span>
            <button
              onClick={clear}
              style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--text-secondary)', padding: 0 }}
              aria-label="Remove file"
            >
              <X size={14} />
            </button>
          </div>
        ) : (
          <>
            <Upload size={22} style={{ color: 'var(--text-secondary)' }} />
            <span style={{ fontSize: 'var(--text-sm)', color: 'var(--text-secondary)' }}>
              Drag and drop or click to upload
            </span>
            <span style={{ fontSize: 'var(--text-xs)', color: 'var(--text-tertiary)' }}>
              {accept.join(', ')} — max 50 MB
            </span>
          </>
        )}
      </div>

      {error && (
        <div style={{ display: 'flex', alignItems: 'center', gap: '4px', color: 'var(--danger-text)', fontSize: 'var(--text-xs)' }}>
          <AlertCircle size={12} />
          {error}
        </div>
      )}

      {helpText && <p style={{ fontSize: 'var(--text-xs)', color: 'var(--text-tertiary)', margin: 0 }}>{helpText}</p>}
    </div>
  )
}
