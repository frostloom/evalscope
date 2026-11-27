from typing import Any, Dict, List, Literal, Optional

from .common import ApiResponseModel


class LastRun(ApiResponseModel):
    task_id: str
    status: str
    at: str


class AgentProbe(ApiResponseModel):
    status: Literal['online', 'offline']
    url: str
    mode: str
    endpoint: str
    http_status: Optional[int] = None
    checked_at: str
    error: Optional[str] = None


class EvalSetEntry(ApiResponseModel):
    id: str
    path: str
    name: str
    task_count: int
    created_at: str
    primary_metric: str
    status: Literal['imported', 'online', 'offline'] = 'imported'
    agent_url: str = ''
    project_root: str = ''
    last_probe_at: Optional[str] = None
    last_probe_error: Optional[str] = None
    verified: bool = False
    verified_at: Optional[str] = None
    last_run: Optional[LastRun] = None


class EvalSetListResponse(ApiResponseModel):
    items: List[EvalSetEntry]


class RubricCriterionView(ApiResponseModel):
    id: str
    criterion: str
    weight: float
    must_pass: bool
    evidence_requirement: str


class EvalSetTask(ApiResponseModel):
    id: str
    question: str
    reference_answer: str
    expected_facts: List[str]
    rubric: List[RubricCriterionView]
    rubric_count: int
    checks: List[str]
    exec_type: str
    trace_mode: str
    source_refs: List[str]
    source_analysis: Dict[str, Any]


class EvalSetTaskListResponse(ApiResponseModel):
    items: List[EvalSetTask]


class ProbeEvalSetResponse(ApiResponseModel):
    entry: EvalSetEntry
    probe: AgentProbe


class RunEvalSetResponse(ApiResponseModel):
    status: str
    task_id: str
    result: Optional[bool] = None
    error: Optional[str] = None


class DeleteEvalSetResponse(ApiResponseModel):
    deleted: str


class StateRootsResponse(ApiResponseModel):
    roots: List[str]
