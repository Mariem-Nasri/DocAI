export default function PageLoading({ message = 'Loading page...' }) {
  return (
    <div className="loading-fallback" role="status" aria-live="polite">
      <div className="loading-dot loading-dot-1" />
      <div className="loading-dot loading-dot-2" />
      <div className="loading-dot loading-dot-3" />
      <span>{message}</span>
    </div>
  )
}
