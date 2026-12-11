function StatusCard({ label, value, tone, detail, onClick, actionLabel }) {
  const Card = onClick ? 'button' : 'article'
  return (
    <Card
      className={`status-card tone-${tone}${onClick ? ' status-card-action' : ''}`}
      onClick={onClick}
      type={onClick ? 'button' : undefined}
      aria-label={onClick ? actionLabel : undefined}
    >
      <p className="status-card-label">{label}</p>
      <div className="status-card-row">
        <span className={`status-dot tone-${tone}`} aria-hidden="true" />
        <p className="status-card-value">{value}</p>
      </div>
      {detail ? <p className="status-card-detail">{detail}</p> : null}
      {onClick ? <span className="status-card-hint">Open incident database</span> : null}
    </Card>
  )
}

export default StatusCard
