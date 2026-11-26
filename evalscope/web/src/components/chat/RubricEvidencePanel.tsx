import Badge from '@/components/ui/Badge'
import { useLocale } from '@/contexts/LocaleContext'

export interface Verdict {
  criterion_id: string
  verdict: boolean
  not_evaluable?: boolean
  reason?: string
  evidence_refs?: Array<{ type: string; step?: number; event?: string; id?: string }>
}

export interface CheckEvidence {
  check_id: string
  ok: boolean
  error?: string | null
  evidence?: Record<string, unknown> | null
}

export default function RubricEvidencePanel({
  verdicts,
  checks,
}: {
  verdicts?: Verdict[]
  checks?: CheckEvidence[]
}) {
  const { t } = useLocale()
  const safeVerdicts = verdicts ?? []
  const safeChecks = checks ?? []
  if (safeVerdicts.length === 0 && safeChecks.length === 0) return null
  return (
    <div className="border-t border-[var(--border)] px-4 py-3">
      {safeVerdicts.length > 0 && (
        <>
          <div className="type-label-xs mb-2">{t('evalSets.rubricEvidence')}</div>
          <ul className="flex flex-col gap-2">
            {safeVerdicts.map((verdict) => (
              <li
                key={verdict.criterion_id}
                className="rounded-[var(--radius-sm)] border border-[var(--border)] p-2"
              >
                <div className="flex items-center gap-2">
                  <Badge
                    variant={verdict.not_evaluable ? 'warning' : verdict.verdict ? 'success' : 'danger'}
                  >
                    {verdict.not_evaluable
                      ? t('evalSets.verdictNotEvaluable')
                      : verdict.verdict
                        ? t('evalSets.verdictMet')
                        : t('evalSets.verdictMissed')}
                  </Badge>
                  <span className="text-sm text-[var(--text)] break-words">{verdict.criterion_id}</span>
                </div>
                {verdict.reason && (
                  <p className="mt-1 text-xs text-[var(--text-muted)] break-words">{verdict.reason}</p>
                )}
                {verdict.evidence_refs && verdict.evidence_refs.length > 0 && (
                  <div className="mt-1 flex flex-wrap gap-1">
                    {verdict.evidence_refs.map((ref, index) => (
                      <span
                        key={`${verdict.criterion_id}-${index}`}
                        className="rounded-[var(--radius-sm)] bg-[var(--bg-card2)] px-2 py-0.5 text-[11px] text-[var(--text-muted)]"
                      >
                        {ref.type === 'trace'
                          ? `${ref.type} step ${ref.step} ${ref.event}`
                          : `${ref.type} ${ref.id}`}
                      </span>
                    ))}
                  </div>
                )}
              </li>
            ))}
          </ul>
        </>
      )}
      {safeChecks.length > 0 && (
        <div className={safeVerdicts.length > 0 ? 'mt-2' : ''}>
          <div className="type-label-xs mb-1">{t('evalSets.checksEvidence')}</div>
          <ul className="flex flex-col gap-1">
            {safeChecks.map((check) => (
              <li
                key={check.check_id}
                className="rounded-[var(--radius-sm)] border border-[var(--border)] p-2 text-xs"
              >
                <div className="flex items-center gap-2">
                  <Badge variant={check.ok ? 'success' : 'danger'}>{check.ok ? 'ok' : 'fail'}</Badge>
                  <span className="text-[var(--text-muted)] break-words">
                    {check.check_id}
                    {check.error ? `: ${check.error}` : ''}
                  </span>
                </div>
                {check.evidence && Object.keys(check.evidence).length > 0 && (
                  <details className="mt-1">
                    <summary className="cursor-pointer text-[11px] text-[var(--accent)]">
                      {t('evalSets.checkEvidence')}
                    </summary>
                    <pre className="mt-1 max-h-40 overflow-auto rounded-[var(--radius-sm)] bg-[var(--bg-deep)] p-2 text-[11px] text-[var(--text-muted)]">
                      {JSON.stringify(check.evidence, null, 2)}
                    </pre>
                  </details>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}
