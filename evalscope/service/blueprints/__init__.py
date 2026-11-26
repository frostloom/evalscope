# Copyright (c) Alibaba, Inc. and its affiliates.
"""Blueprint modules for EvalScope service."""

from .eval import bp_eval
from .perf import bp_perf
from .project_eval import bp_project_eval
from .reports import bp_reports
from .tasks import bp_tasks

__all__ = ['bp_eval', 'bp_perf', 'bp_project_eval', 'bp_reports', 'bp_tasks']
