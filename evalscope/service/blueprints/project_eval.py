"""Optional eval-set import and run API.

This blueprint only consumes externally generated JSONL. It never scans a
source tree, builds knowledge bases, or generates tasks.
"""

from __future__ import annotations

import hashlib
import json
import os
import socket
from datetime import datetime
from http.client import HTTPException
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from flask import Blueprint, current_app, jsonify, request

from evalscope.project_eval.schema import load_eval_set
from evalscope.utils.logger import get_logger

from ..api_models.project_eval import (
    DeleteEvalSetResponse,
    EvalSetEntry,
    EvalSetListResponse,
    EvalSetTaskListResponse,
    ProbeEvalSetResponse,
    RunEvalSetResponse,
    StateRootsResponse,
)
from ..responses import json_response
from ..utils import (
    OUTPUT_DIR,
    build_task_info,
    create_log_file,
    finish_task,
    run_eval_wrapper,
    run_in_subprocess,
)

logger = get_logger()

bp_project_eval = Blueprint('project_eval', __name__, url_prefix='/api/v1/project-eval')

_REGISTRY_DIR = '.project_eval'
_REGISTRY_FILE = 'registry.json'


def _outputs_root() -> str:
    return current_app.config.get('OUTPUTS_ROOT') or OUTPUT_DIR


def _registry_path() -> str:
    return os.path.join(_outputs_root(), _REGISTRY_DIR, _REGISTRY_FILE)


def _read_registry() -> dict[str, dict]:
    try:
        with open(_registry_path(), 'r', encoding='utf-8') as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_registry(entries: dict[str, dict]) -> None:
    path = _registry_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temporary = f'{path}.tmp'
    with open(temporary, 'w', encoding='utf-8') as handle:
        json.dump(entries, handle, ensure_ascii=False, indent=2)
    os.replace(temporary, path)


def _entry_id(path: str) -> str:
    return hashlib.sha256(path.encode('utf-8')).hexdigest()[:12]


def _now() -> str:
    return datetime.now().isoformat(timespec='seconds')


def _normalize_entry(entry: dict) -> dict:
    item = dict(entry)
    path = Path(str(item.get('path') or ''))
    item.setdefault('name', path.parent.name or path.stem or item.get('id', ''))
    item.setdefault('status', 'imported')
    item.setdefault('verified', False)
    item.setdefault('agent_url', '')
    item.setdefault('project_root', '')
    item.setdefault('last_probe_at', None)
    item.setdefault('last_probe_error', None)
    return item


def _env_assumptions(tasks: list) -> dict:
    if not tasks:
        return {}
    metadata = getattr(tasks[0], 'metadata', {}) or {}
    env = metadata.get('env_assumptions') if isinstance(metadata, dict) else None
    return env if isinstance(env, dict) else {}


def _probe_agent_url(agent_url: str, timeout: float = 3.0) -> dict:
    """Probe a business Agent and report whether it is listening."""
    value = (agent_url or '').strip().rstrip('/')
    if not value:
        raise ValueError('agent_url is required')
    parsed = urlsplit(value)
    if parsed.scheme not in {'http', 'https'} or not parsed.hostname:
        raise ValueError('agent_url must be http:// or https://')
    for path in ('/health', '/healthz', '/livez', '/readyz', '/ping'):
        url = f'{value}{path}'
        try:
            request = Request(url, method='GET', headers={'User-Agent': 'evalscope-project-eval-probe'})
            with urlopen(request, timeout=timeout) as response:
                return {
                    'status': 'online',
                    'url': value,
                    'mode': 'health',
                    'endpoint': url,
                    'http_status': response.status,
                    'checked_at': _now(),
                    'error': None,
                }
        except HTTPError as exc:
            # Any HTTP answer still proves the service is listening.
            return {
                'status': 'online',
                'url': value,
                'mode': 'health',
                'endpoint': url,
                'http_status': exc.code,
                'checked_at': _now(),
                'error': None,
            }
        except (URLError, HTTPException, TimeoutError, OSError):
            continue
    port = parsed.port or (443 if parsed.scheme == 'https' else 80)
    try:
        with socket.create_connection((parsed.hostname, port), timeout=timeout):
            pass
        return {
            'status': 'online',
            'url': value,
            'mode': 'tcp',
            'endpoint': value,
            'http_status': None,
            'checked_at': _now(),
            'error': None,
        }
    except OSError as exc:
        return {
            'status': 'offline',
            'url': value,
            'mode': 'tcp',
            'endpoint': value,
            'http_status': None,
            'checked_at': _now(),
            'error': str(exc),
        }


def _record_probe(entry: dict, probe: dict, agent_url: str) -> None:
    entry['agent_url'] = agent_url
    entry['status'] = probe['status']
    entry['last_probe_at'] = probe['checked_at']
    entry['last_probe_error'] = probe['error']


def _validate_eval_set_path(path: str) -> str:
    if not path:
        raise ValueError('path is required')
    resolved = os.path.realpath(path)
    roots = current_app.config.get('EVAL_SET_ROOTS') or []
    if not roots:
        raise PermissionError('no eval-set roots configured')
    if not any(os.path.commonpath([root, resolved]) == root for root in roots):
        raise PermissionError('path outside eval-set roots')
    if not os.path.isfile(resolved) or not resolved.endswith('.jsonl'):
        raise ValueError('path must be a .jsonl file')
    return resolved


def _state_roots() -> list[str]:
    return current_app.config.get('STATE_ROOTS') or current_app.config.get('EVAL_SET_ROOTS') or []


def _validate_project_root(path: str) -> str:
    if not path:
        raise ValueError('project_root is required')
    resolved = os.path.realpath(path)
    roots = _state_roots()
    if not roots:
        raise PermissionError('no state roots configured')
    if not any(os.path.commonpath([root, resolved]) == root for root in roots):
        raise PermissionError('project_root outside state roots')
    if not os.path.isdir(resolved):
        raise ValueError('project_root must be a directory')
    return resolved


def _build_task_config(entry: dict, payload: dict, task_id: str) -> Any:
    from evalscope.config import TaskConfig

    agent_url = (payload.get('agent_url') or os.environ.get('EVAL_AGENT_URL') or '').strip()
    if not agent_url:
        raise ValueError('agent_url is required')
    project_root = payload.get('project_root') or entry.get('project_root') or str(Path(entry['path']).parent)
    return TaskConfig(
        model=payload.get('model') or 'business-agent',
        eval_type='mock_llm',
        datasets=['project_eval'],
        dataset_args={
            'project_eval': {
                'local_path': entry['path'],
                'project_root': project_root,
                'agent_url': agent_url,
            }
        },
        judge=payload.get('judge') or {},
        eval_batch_size=1,
        no_timestamp=True,
        enable_progress_tracker=True,
        work_dir=os.path.join(_outputs_root(), task_id),
    )


def _write_run_meta(entry: dict, payload: dict, task_config: Any, task_id: str) -> None:
    """Freeze the inputs of one run next to its outputs, without API keys."""
    work_dir = getattr(task_config, 'work_dir', '') or os.path.join(_outputs_root(), task_id)
    os.makedirs(work_dir, exist_ok=True)
    with open(entry['path'], 'rb') as handle:
        digest = hashlib.sha256(handle.read()).hexdigest()
    judge = getattr(task_config, 'judge', None)
    judge_models = []
    for model in getattr(judge, 'models', []) or []:
        model_id = getattr(model, 'model_id', None)
        if model_id:
            judge_models.append(model_id)
    try:
        tasks = load_eval_set(entry['path'])
    except Exception:  # noqa: BLE001 - run meta is diagnostic
        tasks = []
    trace_modes = sorted({task.exec.trace.mode for task in tasks})
    check_types = sorted({check.type for task in tasks for check in task.checks})
    meta = {
        'eval_set': entry['path'],
        'eval_set_sha256': digest,
        'task_id': task_id,
        'agent_url': (payload.get('agent_url') or entry.get('agent_url') or '').strip(),
        'project_root': payload.get('project_root') or entry.get('project_root') or '',
        'model': getattr(task_config, 'model', ''),
        'trace_modes': trace_modes,
        'check_types': check_types,
        'judge_strategy': getattr(judge, 'strategy', None),
        'judge_models': judge_models,
        'created_at': _now(),
    }
    with open(os.path.join(work_dir, 'run.json'), 'w', encoding='utf-8') as handle:
        json.dump(meta, handle, ensure_ascii=False, indent=2)


@bp_project_eval.route('', methods=['GET'])
def list_eval_sets():
    entries = sorted(_read_registry().values(), key=lambda item: item.get('created_at', ''), reverse=True)
    return json_response(
        EvalSetListResponse,
        {'items': [_normalize_entry(entry) for entry in entries]},
    )


@bp_project_eval.route('/import', methods=['POST'])
def import_eval_set():
    payload = request.get_json(silent=True) or {}
    try:
        path = _validate_eval_set_path(payload.get('path', ''))
    except PermissionError as exc:
        return jsonify({'error': str(exc)}), 403
    except ValueError as exc:
        return jsonify({'error': str(exc)}), 422

    try:
        tasks = load_eval_set(path)
    except Exception as exc:  # noqa: BLE001 - report validation errors to the caller
        return jsonify({'error': f'invalid eval set: {exc}'}), 422

    entry_id = _entry_id(path)
    name = (payload.get('name') or '').strip() or Path(path).parent.name or Path(path).stem
    verified = bool(payload.get('verified'))
    env = _env_assumptions(tasks)
    agent_url = (payload.get('agent_url') or env.get('agent_url') or '').strip()
    raw_project_root = (payload.get('project_root') or env.get('state_dir') or env.get('project_root') or '').strip()
    project_root = ''
    if raw_project_root:
        try:
            project_root = _validate_project_root(raw_project_root)
        except PermissionError as exc:
            return jsonify({'error': str(exc)}), 403
        except ValueError as exc:
            return jsonify({'error': str(exc)}), 422
    entry = {
        'id': entry_id,
        'path': path,
        'name': name,
        'task_count': len(tasks),
        'created_at': _now(),
        'primary_metric': 'task_pass',
        'status': 'imported',
        'agent_url': agent_url,
        'project_root': project_root,
        'last_probe_at': None,
        'last_probe_error': None,
        'verified': verified,
        'verified_at': _now() if verified else None,
    }
    registry = _read_registry()
    registry[entry_id] = entry
    _write_registry(registry)
    return json_response(EvalSetEntry, entry)


@bp_project_eval.route('/state-roots', methods=['GET'])
def list_state_roots():
    return json_response(StateRootsResponse, {'roots': _state_roots()})


@bp_project_eval.route('/<entry_id>/tasks', methods=['GET'])
def list_tasks(entry_id: str):
    entry = _read_registry().get(entry_id)
    if entry is None:
        return jsonify({'error': 'eval set not found'}), 404
    try:
        tasks = load_eval_set(entry['path'])
    except Exception as exc:  # noqa: BLE001
        return jsonify({'error': f'invalid eval set: {exc}'}), 422
    return json_response(
        EvalSetTaskListResponse,
        {
            'items': [
                {
                    'id': task.id,
                    'question': task.question,
                    'reference_answer': task.reference_answer,
                    'expected_facts': task.expected_facts,
                    'rubric': [criterion.model_dump() for criterion in task.rubric],
                    'rubric_count': len(task.rubric),
                    'checks': [check.type for check in task.checks],
                    'exec_type': task.exec.type,
                    'trace_mode': task.exec.trace.mode,
                    'source_refs': task.source_refs,
                    'source_analysis': task.metadata.get('source_analysis', {}),
                }
                for task in tasks
            ]
        },
    )


@bp_project_eval.route('/<entry_id>/probe', methods=['POST'])
def probe_eval_set(entry_id: str):
    registry = _read_registry()
    entry = registry.get(entry_id)
    if entry is None:
        return jsonify({'error': 'eval set not found'}), 404
    payload = request.get_json(silent=True) or {}
    agent_url = (payload.get('agent_url') or entry.get('agent_url') or '').strip()
    if not agent_url:
        return jsonify({'error': 'agent_url is required'}), 422
    try:
        probe = _probe_agent_url(agent_url)
    except ValueError as exc:
        return jsonify({'error': str(exc)}), 422
    _record_probe(entry, probe, agent_url)
    registry[entry_id] = entry
    _write_registry(registry)
    return json_response(
        ProbeEvalSetResponse,
        {'entry': _normalize_entry(entry), 'probe': probe},
    )


@bp_project_eval.route('/<entry_id>', methods=['DELETE'])
def delete_eval_set(entry_id: str):
    registry = _read_registry()
    if entry_id not in registry:
        return jsonify({'error': 'eval set not found'}), 404
    registry.pop(entry_id)
    _write_registry(registry)
    return json_response(DeleteEvalSetResponse, {'deleted': entry_id})


@bp_project_eval.route('/<entry_id>/run', methods=['POST'])
def run_eval_set(entry_id: str):
    entry = _read_registry().get(entry_id)
    if entry is None:
        return jsonify({'error': 'eval set not found'}), 404

    payload = request.get_json(silent=True) or {}
    agent_url = (payload.get('agent_url') or os.environ.get('EVAL_AGENT_URL') or '').strip()
    if not agent_url:
        return jsonify({'error': 'agent_url is required'}), 422
    try:
        probe = _probe_agent_url(agent_url)
    except ValueError as exc:
        return jsonify({'error': str(exc)}), 422
    _record_probe(entry, probe, agent_url)
    registry = _read_registry()
    registry[entry_id] = entry
    _write_registry(registry)
    if probe['status'] != 'online':
        return jsonify({'error': 'business agent is not reachable', 'probe': probe}), 409

    raw_project_root = payload.get('project_root') or entry.get('project_root') or str(Path(entry['path']).parent)
    try:
        project_root = _validate_project_root(raw_project_root)
    except PermissionError as exc:
        return jsonify({'error': str(exc)}), 403
    except ValueError as exc:
        return jsonify({'error': str(exc)}), 422
    payload = {**payload, 'project_root': project_root}

    task_id = f'project_eval_{entry_id}_{datetime.now():%Y%m%d_%H%M%S_%f}'
    try:
        task_config = _build_task_config(entry, payload, task_id)
    except Exception as exc:  # noqa: BLE001 - request validation
        return jsonify({'error': str(exc)}), 422
    _write_run_meta(entry, payload, task_config, task_id)

    create_log_file(task_id, os.path.join('logs', 'eval_log.log'))
    task_meta = build_task_info(task_id, 'eval', task_config, None)
    try:
        result = run_in_subprocess(run_eval_wrapper, task_config, task_id=task_id, task_meta=task_meta)
        finish_task(task_id, 'completed')
        entry['last_run'] = {'task_id': task_id, 'status': 'completed', 'at': _now()}
        registry = _read_registry()
        registry[entry_id] = entry
        _write_registry(registry)
        return json_response(
            RunEvalSetResponse,
            {'status': 'completed', 'task_id': task_id, 'result': bool(result)},
        )
    except Exception as exc:  # noqa: BLE001 - task failures are reported to the caller
        finish_task(task_id, 'error')
        entry['last_run'] = {'task_id': task_id, 'status': 'error', 'at': _now()}
        registry = _read_registry()
        registry[entry_id] = entry
        _write_registry(registry)
        logger.error(f'[{task_id}] project eval failed: {exc}')
        return jsonify({'status': 'error', 'task_id': task_id, 'error': 'Task failed; check the task log'}), 500


@bp_project_eval.route('/<entry_id>/runs', methods=['GET'])
def list_runs(entry_id: str):
    prefix = f'project_eval_{entry_id}_'
    runs = []
    try:
        names = os.listdir(_outputs_root())
    except OSError:
        names = []
    for name in sorted(names, reverse=True):
        if not name.startswith(prefix):
            continue
        run_dir = os.path.join(_outputs_root(), name)
        reports = os.path.join(run_dir, 'reports')
        runs.append(
            {
                'task_id': name,
                'has_reports': os.path.isdir(reports),
            }
        )
    return jsonify({'items': runs})
