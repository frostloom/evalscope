import { apiDeleteValidated, apiPostValidated, apiValidated } from './client'
import type {
  DeleteEvalSetResponse,
  EvalSetEntry,
  EvalSetListResponse,
  EvalSetTaskListResponse,
  ProbeEvalSetResponse,
  RunEvalSetResponse,
} from './generated/contracts'

export type {
  AgentProbe,
  DeleteEvalSetResponse,
  EvalSetEntry,
  EvalSetListResponse,
  EvalSetTask,
  EvalSetTaskListResponse,
  ProbeEvalSetResponse,
  RunEvalSetResponse,
} from './generated/contracts'

export type EvalSetStatus = NonNullable<EvalSetEntry['status']>

export function listEvalSets(signal?: AbortSignal): Promise<EvalSetListResponse> {
  return apiValidated<EvalSetListResponse>('/api/v1/project-eval', { signal })
}

export function importEvalSet(path: string, name?: string): Promise<EvalSetEntry> {
  return apiPostValidated<EvalSetEntry>('/api/v1/project-eval/import', { path, name })
}

export function listEvalSetTasks(id: string, signal?: AbortSignal): Promise<EvalSetTaskListResponse> {
  return apiValidated<EvalSetTaskListResponse>(`/api/v1/project-eval/${encodeURIComponent(id)}/tasks`, { signal })
}

export function probeEvalSet(id: string, agentUrl: string): Promise<ProbeEvalSetResponse> {
  return apiPostValidated<ProbeEvalSetResponse>(
    `/api/v1/project-eval/${encodeURIComponent(id)}/probe`,
    { agent_url: agentUrl },
  )
}

export function deleteEvalSet(id: string): Promise<DeleteEvalSetResponse> {
  return apiDeleteValidated<DeleteEvalSetResponse>(`/api/v1/project-eval/${encodeURIComponent(id)}`)
}

export function runEvalSet(
  id: string,
  payload: {
    agent_url: string
    model: string
    project_root?: string
    judge: Record<string, unknown>
  },
): Promise<RunEvalSetResponse> {
  return apiPostValidated<RunEvalSetResponse>(`/api/v1/project-eval/${encodeURIComponent(id)}/run`, payload)
}
