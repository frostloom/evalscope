#!/usr/bin/env python3
"""Import a generated eval set into a running EvalScope service.

The service only accepts JSONL files below one of its ``--eval-set-root``
directories. This script validates that relationship locally, checks that the
service is reachable, and then calls the import API. It never runs the eval set.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


def _service_url(value: str) -> str:
    value = (value or '').strip().rstrip('/')
    if not value:
        return 'http://127.0.0.1:9010'
    if '://' not in value:
        value = f'http://{value}'
    return value


def _request_json(url: str, payload: dict | None, timeout: float) -> tuple[int, dict]:
    data = None if payload is None else json.dumps(payload).encode('utf-8')
    request = Request(
        url,
        data=data,
        headers={'Content-Type': 'application/json', 'User-Agent': 'evalscope-evalgen-import'},
        method='GET' if payload is None else 'POST',
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            body = response.read().decode('utf-8', errors='replace')
            return response.status, json.loads(body) if body else {}
    except HTTPError as exc:
        body = exc.read().decode('utf-8', errors='replace')
        try:
            parsed = json.loads(body) if body else {}
        except json.JSONDecodeError:
            parsed = {'error': body or str(exc)}
        return exc.code, parsed
    except (URLError, HTTPException, TimeoutError, OSError) as exc:
        return 0, {'error': str(exc)}


def _start_command(service_url: str, eval_set_root: str) -> str:
    parsed = urlsplit(service_url)
    port = parsed.port or 9010
    return (
        'evalscope service --host 127.0.0.1 '
        f'--port {port} --outputs ./outputs --enable-project-eval '
        f'--eval-set-root {eval_set_root}'
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--eval-set', required=True)
    parser.add_argument('--eval-set-root', required=True)
    parser.add_argument('--service-url', default='http://127.0.0.1:9010')
    parser.add_argument('--name', default=None, help='display name; defaults to the parent directory name')
    parser.add_argument('--agent-url', default=None, help='business agent URL to prefill on the Eval Sets page')
    parser.add_argument(
        '--state-dir',
        default=None,
        help='runtime state directory containing agent.db; prefilled as project_root',
    )
    parser.add_argument('--verified', action='store_true', help='mark the set as dry-run verified')
    parser.add_argument('--timeout', type=float, default=10.0)
    args = parser.parse_args()

    service = _service_url(args.service_url)
    eval_set = Path(args.eval_set).resolve()
    root = Path(args.eval_set_root).resolve()
    if not eval_set.is_file() or eval_set.suffix != '.jsonl':
        print(f'error: eval set must be an existing .jsonl file: {eval_set}')
        return 2
    try:
        common = os.path.commonpath([str(root), str(eval_set)])
    except ValueError:
        common = ''
    if common != str(root):
        print(f'error: eval set is outside the eval-set root: {eval_set}')
        print(f'       root: {root}')
        print('       Move the file under the root or start the service with this root:')
        print(f'       {_start_command(service, str(root))}')
        return 2

    status, health = _request_json(f'{service}/health', None, args.timeout)
    if status != 200:
        print(f'error: EvalScope service is not reachable at {service} (status {status})')
        print('       start it first:')
        print(f'       {_start_command(service, str(root))}')
        return 2

    name = (args.name or '').strip() or eval_set.parent.name or eval_set.stem
    payload = {
        'path': str(eval_set),
        'name': name,
        'verified': bool(args.verified),
    }
    if args.agent_url:
        payload['agent_url'] = args.agent_url.strip()
    if args.state_dir:
        payload['project_root'] = str(Path(args.state_dir).resolve())
    status, body = _request_json(f'{service}/api/v1/project-eval/import', payload, args.timeout)
    if status == 403:
        print(f'error: the service rejected the path: {body.get("error", "forbidden")}')
        print('       the eval-set root used by the service does not include this file:')
        print(f'       {_start_command(service, str(root))}')
        return 2
    if status != 200:
        print(f'error: import failed (status {status}): {body.get("error", body)}')
        return 1

    print(f'imported: {body.get("name", name)}')
    print(f'  id: {body.get("id", "?")}')
    print(f'  tasks: {body.get("task_count", "?")}')
    print(f'  path: {body.get("path", eval_set)}')
    if body.get('agent_url'):
        print(f'  agent: {body["agent_url"]}')
    if body.get('project_root'):
        print(f'  state: {body["project_root"]}')
    print(f'  open: {service}/eval-sets')
    return 0


if __name__ == '__main__':
    sys.exit(main())
