import { useEffect, useState } from 'react'
import { Copy, Trash2 } from 'lucide-react'
import { useLocale } from '@/contexts/LocaleContext'
import { useAppConfig } from '@/contexts/ReportsContext'
import {
  type AgentProbe,
  type EvalSetEntry,
  type EvalSetStatus,
  type EvalSetTask,
  deleteEvalSet,
  importEvalSet,
  listEvalSetTasks,
  listEvalSets,
  probeEvalSet,
  runEvalSet,
} from '@/api/evalSets'
import PathBar from '@/components/ui/PathBar'
import Button from '@/components/ui/Button'
import Badge from '@/components/ui/Badge'
import ErrorAlert from '@/components/ui/ErrorAlert'
import ConfirmDialog from '@/components/ui/ConfirmDialog'

function CommandLine({ command, label }: { command: string; label: string }) {
  const { t } = useLocale()
  const [copied, setCopied] = useState(false)

  async function copy() {
    try {
      await navigator.clipboard.writeText(command)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1500)
    } catch {
      // Clipboard may be unavailable in an insecure context; keep the command visible.
    }
  }

  return (
    <div className="mt-2">
      <div className="text-[11px] text-[var(--text-muted)]">{label}</div>
      <div className="mt-1 flex items-start gap-2">
        <code className="min-w-0 flex-1 break-all rounded-[var(--radius-sm)] border border-[var(--border)] bg-[var(--bg-deep)] px-2 py-1.5 text-[11px] text-[var(--text)]">
          {command}
        </code>
        <button
          type="button"
          onClick={copy}
          className="coarse-target flex shrink-0 items-center gap-1 rounded-[var(--radius-sm)] border border-[var(--border)] px-2 py-1.5 text-[11px] text-[var(--text-muted)] hover:bg-[var(--bg-card2)] hover:text-[var(--text)]"
        >
          <Copy size={12} /> {copied ? t('evalSets.copied') : t('evalSets.copy')}
        </button>
      </div>
    </div>
  )
}

function statusOf(entry: EvalSetEntry, probe: AgentProbe | null): EvalSetStatus {
  return probe?.status ?? entry.status ?? 'imported'
}

function statusKey(status: EvalSetStatus): string {
  if (status === 'online') return 'evalSets.statusOnline'
  if (status === 'offline') return 'evalSets.statusOffline'
  return 'evalSets.statusImported'
}

function statusVariant(status: EvalSetStatus): 'default' | 'success' | 'danger' {
  if (status === 'online') return 'success'
  if (status === 'offline') return 'danger'
  return 'default'
}

export default function EvalSetsPage() {
  const { t } = useLocale()
  const { config } = useAppConfig()
  const [items, setItems] = useState<EvalSetEntry[]>([])
  const [path, setPath] = useState('')
  const [selected, setSelected] = useState<EvalSetEntry | null>(null)
  const [tasks, setTasks] = useState<EvalSetTask[]>([])
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [agentUrl, setAgentUrl] = useState('')
  const [judgeUrl, setJudgeUrl] = useState('')
  const [judgeModel, setJudgeModel] = useState('deepseek-flash')
  const [judgeKey, setJudgeKey] = useState('')
  const [projectRoot, setProjectRoot] = useState('')
  const [runId, setRunId] = useState('')
  const [runStatus, setRunStatus] = useState('')
  const [probe, setProbe] = useState<AgentProbe | null>(null)
  const [testing, setTesting] = useState(false)
  const [deleteTarget, setDeleteTarget] = useState<EvalSetEntry | null>(null)

  useEffect(() => {
    listEvalSets()
      .then((response) => setItems(response.items))
      .catch((err: Error) => setError(err.message))
  }, [])

  function mergeEntry(entry: EvalSetEntry) {
    setItems((current) => current.map((item) => (item.id === entry.id ? entry : item)))
    setSelected((current) => (current?.id === entry.id ? entry : current))
  }

  async function refreshList(selectedId?: string) {
    try {
      const response = await listEvalSets()
      setItems(response.items)
      if (selectedId) {
        const updated = response.items.find((item) => item.id === selectedId)
        if (updated) setSelected(updated)
      }
    } catch {
      // Keep the current list; a later action will refresh it.
    }
  }

  async function handleImport() {
    setError('')
    setBusy(true)
    try {
      const entry = await importEvalSet(path.trim())
      setItems((current) => [entry, ...current.filter((item) => item.id !== entry.id)])
      setPath('')
      await handleSelect(entry)
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  async function handleSelect(entry: EvalSetEntry) {
    setSelected(entry)
    setTasks([])
    setRunId('')
    setRunStatus('')
    setProbe(null)
    setAgentUrl(entry.agent_url || '')
    setProjectRoot(entry.project_root || '')
    try {
      const response = await listEvalSetTasks(entry.id)
      setTasks(response.items)
    } catch (err) {
      setError((err as Error).message)
    }
  }

  async function handleProbe() {
    if (!selected) return
    setError('')
    setTesting(true)
    try {
      const response = await probeEvalSet(selected.id, agentUrl.trim())
      setProbe(response.probe)
      mergeEntry(response.entry)
    } catch (err) {
      setError((err as Error).message)
      if (selected) {
        const next = { ...selected, status: 'offline' as EvalSetStatus }
        setSelected(next)
        setItems((current) => current.map((item) => (item.id === next.id ? next : item)))
      }
    } finally {
      setTesting(false)
    }
  }

  async function handleRun() {
    if (!selected) return
    setError('')
    setRunStatus(t('evalSets.running'))
    setBusy(true)
    try {
      const result = await runEvalSet(selected.id, {
        agent_url: agentUrl.trim(),
        model: 'business-agent',
        project_root: projectRoot.trim(),
        judge: {
          strategy: 'llm',
          models: {
            model_id: judgeModel.trim(),
            api_url: judgeUrl.trim(),
            api_key: judgeKey,
            eval_type: 'openai_api',
          },
        },
      })
      setRunId(result.task_id)
      setRunStatus(result.status === 'completed' ? t('evalSets.runSuccess') : t('evalSets.runFailed'))
      await refreshList(selected.id)
    } catch (err) {
      setError((err as Error).message)
      setRunStatus(t('evalSets.runFailed'))
      await refreshList(selected.id)
    } finally {
      setBusy(false)
    }
  }

  async function handleDelete() {
    if (!deleteTarget) return
    setError('')
    setBusy(true)
    try {
      await deleteEvalSet(deleteTarget.id)
      setItems((current) => current.filter((item) => item.id !== deleteTarget.id))
      if (selected?.id === deleteTarget.id) {
        setSelected(null)
        setTasks([])
        setProbe(null)
      }
      setDeleteTarget(null)
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  if (config && config.project_eval_enabled === false) {
    return (
      <div className="p-6 max-w-[1600px] mx-auto">
        <ErrorAlert>Project Eval is disabled. Start the service with --enable-project-eval.</ErrorAlert>
      </div>
    )
  }

  const currentStatus = selected ? statusOf(selected, probe) : 'imported'
  const runDisabled = busy || !agentUrl.trim() || !judgeUrl.trim() || currentStatus !== 'online'

  return (
    <div className="p-6 max-w-[1600px] mx-auto flex flex-col gap-5">
      <header>
        <h1 className="text-xl font-bold text-[var(--text)]">{t('evalSets.title')}</h1>
        <p className="mt-1 text-sm text-[var(--text-muted)]">{t('evalSets.subtitle')}</p>
      </header>

      <section className="rounded-[var(--radius)] border border-[var(--border)] bg-[var(--bg-card)] p-4">
        <h2 className="text-sm font-semibold text-[var(--text)]">{t('evalSets.guideTitle')}</h2>
        <ol className="mt-3 grid gap-3 md:grid-cols-3">
          <li className="rounded-[var(--radius-sm)] border border-[var(--border)] bg-[var(--bg)] p-3">
            <div className="text-xs font-semibold text-[var(--text)]">{t('evalSets.guideStep1Title')}</div>
            <p className="mt-1 text-xs text-[var(--text-muted)]">{t('evalSets.guideStep1Body')}</p>
            <CommandLine
              label={t('evalSets.guideService')}
              command="evalscope service --host 127.0.0.1 --port 9010 --outputs ./outputs --enable-project-eval --eval-set-root <eval-set-root> --state-root <runtime-state-dir>"
            />
          </li>
          <li className="rounded-[var(--radius-sm)] border border-[var(--border)] bg-[var(--bg)] p-3">
            <div className="text-xs font-semibold text-[var(--text)]">{t('evalSets.guideStep2Title')}</div>
            <p className="mt-1 text-xs text-[var(--text-muted)]">{t('evalSets.guideStep2Body')}</p>
            <CommandLine
              label={t('evalSets.guideInstall')}
              command="git clone https://github.com/frostloom/evalgen-skill.git ~/.claude/skills/evalscope-evalgen"
            />
          </li>
          <li className="rounded-[var(--radius-sm)] border border-[var(--border)] bg-[var(--bg)] p-3">
            <div className="text-xs font-semibold text-[var(--text)]">{t('evalSets.guideStep3Title')}</div>
            <p className="mt-1 text-xs text-[var(--text-muted)]">{t('evalSets.guideStep3Body')}</p>
          </li>
        </ol>
      </section>

      {error && <ErrorAlert>{error}</ErrorAlert>}

      <PathBar
        value={path}
        onChange={setPath}
        onSubmit={handleImport}
        placeholder={t('evalSets.pathPlaceholder')}
        submitLabel={busy ? t('evalSets.running') : t('evalSets.importLabel')}
        scanning={busy}
      />
      <p className="-mt-3 text-xs text-[var(--text-muted)]">{t('evalSets.pathHint')}</p>

      <section className="rounded-[var(--radius)] border border-[var(--border)] bg-[var(--bg-card)]">
        <h2 className="px-4 py-3 text-xs font-semibold uppercase tracking-wider text-[var(--text-muted)]">
          {t('evalSets.imported')}
        </h2>
        {items.length === 0 ? (
          <p className="px-4 pb-4 text-sm text-[var(--text-muted)]">{t('evalSets.empty')}</p>
        ) : (
          <ul className="divide-y divide-[var(--border)]">
            {items.map((item) => {
              const status = statusOf(item, selected?.id === item.id ? probe : null)
              return (
                <li key={item.id} className="flex items-stretch">
                  <button
                    type="button"
                    onClick={() => handleSelect(item)}
                    className={`min-w-0 flex-1 text-left px-4 py-3 transition-colors hover:bg-[var(--bg-card2)] ${
                      selected?.id === item.id ? 'bg-[var(--bg-card2)]' : ''
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-sm font-medium text-[var(--text)] break-words">
                        {item.name || item.path}
                      </span>
                      <span className="flex flex-wrap items-center gap-1">
                        <Badge variant={statusVariant(status)}>{t(statusKey(status))}</Badge>
                        {item.verified && <Badge variant="success">{t('evalSets.verified')}</Badge>}
                        <Badge>{item.task_count} tasks</Badge>
                      </span>
                    </div>
                    {item.name && item.name !== item.path && (
                      <span className="mt-1 block text-xs text-[var(--text-muted)] break-all">{item.path}</span>
                    )}
                    <span className="mt-0.5 block text-xs text-[var(--text-muted)]">
                      {item.id} · {item.created_at}
                      {item.last_run ? ` · ${t('evalSets.lastRun')}: ${item.last_run.status}` : ''}
                    </span>
                  </button>
                  <button
                    type="button"
                    onClick={() => setDeleteTarget(item)}
                    title={t('evalSets.delete')}
                    aria-label={t('evalSets.delete')}
                    className="coarse-target shrink-0 px-3 text-[var(--text-muted)] hover:bg-[var(--bg-card2)] hover:text-[var(--danger)]"
                  >
                    <Trash2 size={15} />
                  </button>
                </li>
              )
            })}
          </ul>
        )}
      </section>

      {selected ? (
        <section className="rounded-[var(--radius)] border border-[var(--border)] bg-[var(--bg-card)]">
          <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 border-b border-[var(--border)]">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-muted)]">
              {t('evalSets.tasks')} · {selected.task_count}
            </h2>
            <div className="flex flex-wrap items-center gap-1">
              <Badge variant={statusVariant(currentStatus)}>{t(statusKey(currentStatus))}</Badge>
              {selected.verified ? (
                <Badge variant="success">{t('evalSets.verified')}</Badge>
              ) : (
                <Badge variant="warning">{t('evalSets.notVerified')}</Badge>
              )}
              <Badge>{selected.primary_metric}</Badge>
            </div>
          </div>
          <ul className="divide-y divide-[var(--border)]">
            {tasks.map((task) => (
              <li key={task.id} className="px-4 py-3">
                <div className="mt-1 flex items-start justify-between gap-3">
                  <span className="text-sm text-[var(--text)] break-words">{task.question}</span>
                  <span className="flex shrink-0 gap-1">
                    <Badge>{task.exec_type}</Badge>
                    <Badge>{task.trace_mode}</Badge>
                  </span>
                </div>
                <div className="mt-1 text-xs text-[var(--text-muted)]">
                  {task.rubric_count} {t('evalSets.rubric')} · {task.checks.length} {t('evalSets.checks')}
                  {task.checks.length > 0 ? ` (${task.checks.join(', ')})` : ''}
                </div>
                {(task.rubric?.length ?? 0) > 0 && (
                  <ul className="mt-1 flex flex-col gap-1">
                    {task.rubric.map((criterion) => (
                      <li key={criterion.id} className="text-[11px] text-[var(--text-muted)]">
                        <Badge variant={criterion.must_pass ? 'warning' : 'default'}>
                          {criterion.must_pass ? t('evalSets.mustPass') : t('evalSets.optional')}
                        </Badge>{' '}
                        {criterion.criterion}
                      </li>
                    ))}
                  </ul>
                )}
                {task.reference_answer && (
                  <p className="mt-1 text-xs text-[var(--text-muted)] break-words">
                    {t('evalSets.referenceAnswer')}: {task.reference_answer}
                  </p>
                )}
                {(task.expected_facts ?? []).length > 0 && (
                  <div className="mt-1 flex flex-wrap gap-1">
                    {task.expected_facts.map((fact) => (
                      <Badge key={fact} variant="success">{fact}</Badge>
                    ))}
                  </div>
                )}
                {(task.source_refs ?? []).length > 0 && (
                  <p className="mt-1 text-[11px] text-[var(--text-muted)] break-words">
                    {t('evalSets.sourceRefs')}: {task.source_refs.slice(0, 3).join(' · ')}
                  </p>
                )}
              </li>
            ))}
          </ul>
        </section>
      ) : (
        <p className="text-sm text-[var(--text-muted)]">{t('evalSets.selectPrompt')}</p>
      )}

      {selected && (
        <section className="rounded-[var(--radius)] border border-[var(--border)] bg-[var(--bg-card)] p-4 flex flex-col gap-3">
          <div className="grid gap-3 md:grid-cols-2">
            <label className="flex flex-col gap-1 text-xs uppercase tracking-wider text-[var(--text-muted)]">
              {t('evalSets.agentUrl')}
              <div className="flex gap-2">
                <input
                  className="min-w-0 flex-1 rounded-[var(--radius-sm)] border border-[var(--border)] bg-[var(--bg)] px-3 py-2 text-sm text-[var(--text)] focus:border-[var(--accent)] focus:outline-none focus:ring-1 focus:ring-[var(--accent)]"
                  placeholder="http://127.0.0.1:8080"
                  value={agentUrl}
                  onChange={(event) => {
                    const value = event.target.value
                    setAgentUrl(value)
                    setProbe(null)
                    if (selected.status && selected.status !== 'imported') {
                      const next = { ...selected, status: 'imported' as EvalSetStatus }
                      setSelected(next)
                      setItems((current) => current.map((item) => (item.id === next.id ? next : item)))
                    }
                  }}
                />
                <Button
                  variant="outline"
                  size="sm"
                  disabled={testing || !agentUrl.trim()}
                  onClick={handleProbe}
                >
                  {testing ? t('evalSets.testing') : t('evalSets.testConnection')}
                </Button>
              </div>
              <span className="text-[11px] text-[var(--text-muted)]">
                {currentStatus === 'online'
                  ? t('evalSets.probeOk')
                  : currentStatus === 'offline'
                    ? `${t('evalSets.probeFailed')} ${selected.last_probe_error || ''}`
                    : t('evalSets.agentUnknown')}
              </span>
            </label>
            <label className="flex flex-col gap-1 text-xs uppercase tracking-wider text-[var(--text-muted)]">
              {t('evalSets.judgeUrl')}
              <input
                className="rounded-[var(--radius-sm)] border border-[var(--border)] bg-[var(--bg)] px-3 py-2 text-sm text-[var(--text)] focus:border-[var(--accent)] focus:outline-none focus:ring-1 focus:ring-[var(--accent)]"
                value={judgeUrl}
                onChange={(event) => setJudgeUrl(event.target.value)}
              />
            </label>
            <label className="flex flex-col gap-1 text-xs uppercase tracking-wider text-[var(--text-muted)]">
              {t('evalSets.projectRoot')}
              <input
                className="rounded-[var(--radius-sm)] border border-[var(--border)] bg-[var(--bg)] px-3 py-2 text-sm text-[var(--text)] focus:border-[var(--accent)] focus:outline-none focus:ring-1 focus:ring-[var(--accent)]"
                value={projectRoot}
                onChange={(event) => setProjectRoot(event.target.value)}
              />
            </label>
            <label className="flex flex-col gap-1 text-xs uppercase tracking-wider text-[var(--text-muted)]">
              {t('evalSets.judgeModel')}
              <input
                className="rounded-[var(--radius-sm)] border border-[var(--border)] bg-[var(--bg)] px-3 py-2 text-sm text-[var(--text)] focus:border-[var(--accent)] focus:outline-none focus:ring-1 focus:ring-[var(--accent)]"
                value={judgeModel}
                onChange={(event) => setJudgeModel(event.target.value)}
              />
            </label>
            <label className="flex flex-col gap-1 text-xs uppercase tracking-wider text-[var(--text-muted)]">
              {t('evalSets.judgeKey')}
              <input
                type="password"
                autoComplete="off"
                className="rounded-[var(--radius-sm)] border border-[var(--border)] bg-[var(--bg)] px-3 py-2 text-sm text-[var(--text)] focus:border-[var(--accent)] focus:outline-none focus:ring-1 focus:ring-[var(--accent)]"
                value={judgeKey}
                onChange={(event) => setJudgeKey(event.target.value)}
              />
            </label>
          </div>
          {selected.verified && (
            <p className="text-xs text-[var(--yellow)]">{t('evalSets.dryRunStateWarning')}</p>
          )}
          <div className="flex flex-wrap items-center gap-3">
            <Button onClick={handleRun} disabled={runDisabled}>
              {busy ? t('evalSets.running') : t('evalSets.run')}
            </Button>
            {currentStatus === 'offline' && (
              <span className="text-sm text-[var(--danger)]">{t('evalSets.agentOffline')}</span>
            )}
            {runStatus && <span className="text-sm text-[var(--text-muted)]">{runStatus}</span>}
            {runId && (
              <a className="text-sm text-[var(--accent)] hover:underline" href={`/reports?search=${encodeURIComponent(runId)}`}>
                {t('evalSets.taskId')}: {runId} · {t('evalSets.viewReport')}
              </a>
            )}
          </div>
        </section>
      )}

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        title={t('evalSets.deleteTitle')}
        message={t('evalSets.deleteBody')}
        items={deleteTarget ? [deleteTarget.name || deleteTarget.path] : []}
        confirmLabel={t('evalSets.confirmDelete')}
        cancelLabel={t('evalSets.cancel')}
        danger
        busy={busy}
        onConfirm={handleDelete}
        onCancel={() => setDeleteTarget(null)}
      />
    </div>
  )
}
