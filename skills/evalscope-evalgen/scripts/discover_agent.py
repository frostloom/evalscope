#!/usr/bin/env python3
"""Discover candidate business-agent endpoints from a read-only scan.

The scanner produces `scan.json`; this script only reads that snapshot. It
extracts HTTP routes, health paths, ports and explicit loopback URLs, then
probes the candidates. It never starts a service and never reads project files
directly.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit, urlunsplit
from urllib.request import Request, urlopen

from _common import probe_agent

ROUTE_PATTERNS = (
    re.compile(r'(?:HandleFunc|Handle)\(\s*"(/[^"]*)"'),
    re.compile(r'\.(?:GET|POST|PUT|PATCH|DELETE)\(\s*"(/[^"]*)"'),
    re.compile(r'\.(?:Get|Post|Put|Patch|Delete|Handle)\(\s*"(/[^"]*)"'),
    re.compile(r'@(?:app|router|bp|blueprint)\.(?:get|post|put|patch|delete|route)\(\s*["\'](/[^"\']*)'),
    re.compile(r'@(?:Get|Post|Put|Patch|Delete|Request)Mapping\(\s*(?:value\s*=\s*)?["\'](/[^"\']*)'),
    re.compile(r'\.(?:get|post|put|patch|delete)\(\s*["\'](/[^"\']*)'),
)
HEALTH_RE = re.compile(r'["\'](/(?:health|healthz|livez|readyz|ping))["\']')
PORT_PATTERNS = (
    re.compile(r'(?:PORT|port)\s*[:=]\s*["\']?(\d{2,5})'),
    re.compile(r'https?://(?:127\.0\.0\.1|localhost):(\d{2,5})'),
    re.compile(r'listen\([^)]*:(\d{2,5})'),
    re.compile(r'--port\s+(\d{2,5})'),
    re.compile(r':(\d{4,5})\b'),
)
LOOPBACK_RE = re.compile(r'https?://(?:127\.0\.0\.1|localhost)(?::\d{2,5})?')
EVAL_PATHS = ('/v1/eval/chat', '/v1/eval/state', '/v1/eval/reset')
COMMON_PORTS = (8000, 8080, 3000, 5000, 9201)
NON_HTTP_HINTS = {
    'database': ('tcp(', 'mysql', 'postgres', 'postgresql', 'mongodb', 'mongo'),
    'redis': ('redis', 'goredis', 'redigo'),
    'broker': ('kafka', 'amqp', 'rabbitmq'),
}


def _line_number(text: str, index: int) -> int:
    return text.count('\n', 0, index) + 1


def _origin(url: str) -> str:
    parsed = urlsplit(url.rstrip('/'))
    return urlunsplit((parsed.scheme, parsed.netloc, '', '', '')).rstrip('/')


def _files(scan: dict) -> list[dict]:
    files = scan.get('files')
    return [item for item in files if isinstance(item, dict)] if isinstance(files, list) else []


def _classify_port(excerpt: str, start: int, end: int) -> str:
    """Use the port's own line first to avoid crossing into a MySQL/Redis line."""
    line_start = excerpt.rfind('\n', 0, start) + 1
    line_end = excerpt.find('\n', end)
    if line_end == -1:
        line_end = len(excerpt)
    line = excerpt[line_start:line_end].lower()
    for kind, tokens in NON_HTTP_HINTS.items():
        if any(token in line for token in tokens):
            return kind
    window = excerpt[max(0, start - 80) : min(len(excerpt), end + 80)].lower()
    for kind, tokens in NON_HTTP_HINTS.items():
        if any(token in window for token in tokens):
            return kind
    return 'http'


def discover(
    scan: dict, extra_urls: list[str] | None = None, *, timeout: float = 2.0, chat_probe: bool = False
) -> dict:
    routes: dict[tuple[str, str], dict] = {}
    health_paths: set[str] = set()
    ports: set[int] = set()
    non_http_ports: dict[str, str] = {}
    explicit_urls: set[str] = set()
    eval_paths: set[str] = set()

    for item in _files(scan):
        path = str(item.get('path') or '')
        excerpt = str(item.get('excerpt') or '')
        if not path or not excerpt:
            continue
        for pattern in ROUTE_PATTERNS:
            for match in pattern.finditer(excerpt):
                route = match.group(1)
                if not route.startswith('/'):
                    continue
                key = (route, path)
                routes.setdefault(
                    key,
                    {
                        'path': route,
                        'source': f'{path}:{_line_number(excerpt, match.start())}',
                    },
                )
        for match in HEALTH_RE.finditer(excerpt):
            health_paths.add(match.group(1))
        for pattern in PORT_PATTERNS:
            for match in pattern.finditer(excerpt):
                try:
                    port = int(match.group(1))
                except (TypeError, ValueError):
                    continue
                if not 1 <= port <= 65535:
                    continue
                kind = _classify_port(excerpt, match.start(), match.end())
                if kind == 'http':
                    ports.add(port)
                    non_http_ports.pop(str(port), None)
                else:
                    non_http_ports.setdefault(str(port), kind)
        for match in LOOPBACK_RE.finditer(excerpt):
            explicit_urls.add(_origin(match.group(0)))
        for eval_path in EVAL_PATHS:
            if eval_path in excerpt:
                eval_paths.add(eval_path)

    candidates: list[str] = []
    for url in extra_urls or []:
        if url.strip():
            candidates.append(_origin(url.strip()))
    candidates.extend(sorted(explicit_urls))
    candidates.extend(f'http://127.0.0.1:{port}' for port in sorted(ports))
    if not candidates:
        candidates.extend(f'http://127.0.0.1:{port}' for port in COMMON_PORTS)
    deduped: list[str] = []
    for candidate in candidates:
        if candidate and candidate not in deduped:
            deduped.append(candidate)

    probes = []
    for candidate in deduped:
        probe = probe_agent(candidate, timeout=timeout)
        if chat_probe and probe.get('online'):
            probe['chat'] = _probe_chat(candidate, timeout)
        probes.append(probe)
    recommended = next(
        (probe['url'] for probe in probes if probe.get('online') and probe.get('mode') == 'health'),
        '',
    )
    if not recommended:
        recommended = next((probe['url'] for probe in probes if probe.get('online')), '')
    return {
        'scan_root': scan.get('root', ''),
        'routes': sorted(routes.values(), key=lambda item: (item['path'], item['source'])),
        'health_paths': sorted(health_paths),
        'ports': sorted(ports),
        'non_http_ports': {port: kind for port, kind in sorted(non_http_ports.items(), key=lambda item: int(item[0]))},
        'explicit_urls': sorted(explicit_urls),
        'eval_envelope': {
            'chat': '/v1/eval/chat' in eval_paths,
            'state': '/v1/eval/state' in eval_paths,
            'reset': '/v1/eval/reset' in eval_paths,
        },
        'candidates': probes,
        'recommended': recommended,
        'online': bool(recommended),
    }


def _probe_chat(base_url: str, timeout: float) -> dict:
    url = f'{base_url.rstrip("/")}/v1/eval/chat'
    payload = json.dumps({'session_id': '__evalgen_probe__', 'message': 'ping'}).encode('utf-8')
    request = Request(
        url,
        data=payload,
        headers={'Content-Type': 'application/json', 'User-Agent': 'evalscope-evalgen-probe'},
        method='POST',
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            body = response.read().decode('utf-8', errors='replace')
            try:
                data = json.loads(body) if body else {}
            except json.JSONDecodeError:
                data = {}
            return {
                'ok': isinstance(data, dict) and isinstance(data.get('reply'), str),
                'status': response.status,
                'reply': str(data.get('reply', ''))[:120] if isinstance(data, dict) else '',
            }
    except HTTPError as exc:
        return {'ok': False, 'status': exc.code, 'error': str(exc)}
    except (URLError, HTTPException, TimeoutError, OSError) as exc:
        return {'ok': False, 'status': None, 'error': str(exc)}


def print_discovery(result: dict) -> None:
    print(f'scan root: {result["scan_root"]}')
    print('routes:')
    if result['routes']:
        for route in result['routes'][:20]:
            print(f'  {route["path"]}  ({route["source"]})')
    else:
        print('  (none found)')
    print('health paths: ' + (', '.join(result['health_paths']) or '(none found)'))
    print('ports: ' + (', '.join(str(port) for port in result['ports']) or '(none found)'))
    if result.get('non_http_ports'):
        print('non-http ports: ' + ', '.join(f'{port} ({kind})' for port, kind in result['non_http_ports'].items()))
    envelope = result['eval_envelope']
    print(
        'eval envelope: ' + ', '.join(name for name, present in envelope.items() if present)
        if any(envelope.values())
        else 'eval envelope: (none)'
    )
    print('candidates:')
    for probe in result['candidates']:
        if probe.get('online'):
            state = 'online' if probe.get('mode') == 'health' else 'tcp-open'
        else:
            state = 'offline'
        detail = probe.get('error') or (probe.get('health') or {}).get('status') or ''
        chat = probe.get('chat')
        chat_note = ''
        if isinstance(chat, dict):
            chat_note = f', chat={"ok" if chat.get("ok") else "failed"}'
        print(f'  {probe.get("url", "?")}: {state}{chat_note} {detail}'.rstrip())
    if result['online']:
        print(f'recommended: {result["recommended"]}')
    else:
        print('no reachable agent; start the service first, then re-run this command')


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--scan', required=True, help='scan.json produced by scan_sources.py')
    parser.add_argument('--base-url', action='append', default=[], help='extra agent base URL to probe (repeatable)')
    parser.add_argument('--timeout', type=float, default=2.0)
    parser.add_argument('--chat-probe', action='store_true', help='also POST a harmless ping to /v1/eval/chat')
    parser.add_argument('--json-out', default=None)
    args = parser.parse_args()

    path = Path(args.scan)
    if not path.is_file():
        print(f'error: scan not found: {path}')
        return 2
    try:
        scan = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError) as exc:
        print(f'error: could not read scan: {exc}')
        return 2
    if not isinstance(scan, dict):
        print('error: scan must be a JSON object')
        return 2

    result = discover(scan, args.base_url, timeout=args.timeout, chat_probe=args.chat_probe)
    print_discovery(result)
    if args.json_out:
        out = Path(args.json_out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return 0 if result['online'] else 1


if __name__ == '__main__':
    sys.exit(main())
