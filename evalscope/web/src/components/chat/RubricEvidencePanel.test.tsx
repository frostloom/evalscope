import '@testing-library/jest-dom/vitest'
import { render, screen } from '@testing-library/react'

import { LocaleProvider } from '@/contexts/LocaleContext'
import RubricEvidencePanel from './RubricEvidencePanel'

it('renders verdicts and check evidence', () => {
  render(
    <LocaleProvider>
      <RubricEvidencePanel
        verdicts={[{
          criterion_id: 'c1',
          verdict: false,
          reason: 'missing ledger figure',
          evidence_refs: [{ type: 'check', id: 'audit-1' }],
        }]}
        checks={[{ check_id: 'audit-1', ok: true, evidence: { query: 'select 1', rows: [[1]] } }]}
      />
    </LocaleProvider>,
  )
  expect(screen.getByText('Rubric evidence')).toBeTruthy()
  expect(screen.getByText('not met')).toBeTruthy()
  expect(screen.getByText(/missing ledger figure/)).toBeTruthy()
  expect(screen.getAllByText(/audit-1/).length).toBeGreaterThan(0)
  expect(screen.getByText('Evidence')).toBeTruthy()
})

it('renders check evidence without verdicts', () => {
  render(
    <LocaleProvider>
      <RubricEvidencePanel
        checks={[{ check_id: 'db-1', ok: false, evidence: { query: 'select 1', rows: [] } }]}
      />
    </LocaleProvider>,
  )
  expect(screen.getByText('End-state checks')).toBeTruthy()
  expect(screen.getByText('Evidence')).toBeTruthy()
})
