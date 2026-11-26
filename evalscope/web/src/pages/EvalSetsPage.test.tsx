import '@testing-library/jest-dom/vitest'
import { render, screen } from '@testing-library/react'
import { vi } from 'vitest'

import { LocaleProvider } from '@/contexts/LocaleContext'

vi.mock('@/contexts/ReportsContext', () => ({
  useAppConfig: () => ({ config: { project_eval_enabled: true, version: 'test' } }),
}))

vi.mock('@/api/evalSets', () => ({
  listEvalSets: vi.fn().mockResolvedValue({
    items: [{
      id: 'set-1',
      path: '/tmp/eval_set.v1.jsonl',
      task_count: 9,
      created_at: '2026-11-25T00:00:00',
      primary_metric: 'task_pass',
    }],
  }),
  importEvalSet: vi.fn(),
  listEvalSetTasks: vi.fn().mockResolvedValue({
    items: [{ id: 't1', question: '查余额', rubric_count: 3, checks: ['sqlite'], exec_type: 'agent_api' }],
  }),
  probeEvalSet: vi.fn(),
  deleteEvalSet: vi.fn(),
  runEvalSet: vi.fn(),
}))

import EvalSetsPage from './EvalSetsPage'

it('lists imported eval sets and previews tasks', async () => {
  vi.useRealTimers()
  render(
    <LocaleProvider>
      <EvalSetsPage />
    </LocaleProvider>,
  )
  expect(await screen.findByText('/tmp/eval_set.v1.jsonl')).toBeTruthy()
  expect(screen.getByText('9 tasks')).toBeTruthy()
  expect(screen.getByText('Import')).toBeTruthy()
})
