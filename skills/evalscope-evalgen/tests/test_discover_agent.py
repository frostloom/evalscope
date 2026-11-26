import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

from discover_agent import discover  # noqa: E402

SCAN = {
    'root': 'project',
    'files': [
        {
            'path': 'cmd/server/main.go',
            'excerpt': 'mux.HandleFunc("/v1/eval/chat", chat)\n'
            'mux.HandleFunc("/v1/eval/reset", reset)\n'
            'addr := ":9201"\n',
        },
        {
            'path': 'docs/run.md',
            'excerpt': 'Start it on http://127.0.0.1:9201 and check /health.\n',
        },
        {
            'path': 'app/main.py',
            'excerpt': '@app.post("/chat")\ndef chat():\n    pass\n',
        },
    ],
}


class DiscoverAgentTest(unittest.TestCase):
    def test_extracts_routes_ports_and_envelope(self):
        with patch(
            'discover_agent.probe_agent',
            return_value={
                'online': True,
                'url': 'http://127.0.0.1:9201',
                'mode': 'health',
                'health': {'status': 200},
                'error': None,
            },
        ):
            result = discover(SCAN, ['http://127.0.0.1:9201'])
        paths = {route['path'] for route in result['routes']}
        self.assertIn('/v1/eval/chat', paths)
        self.assertIn('/v1/eval/reset', paths)
        self.assertIn('/chat', paths)
        self.assertIn(9201, result['ports'])
        self.assertTrue(result['eval_envelope']['chat'])
        self.assertTrue(result['eval_envelope']['reset'])
        self.assertEqual(result['recommended'], 'http://127.0.0.1:9201')

    def test_reports_no_reachable_agent(self):
        with patch(
            'discover_agent.probe_agent',
            return_value={
                'online': False,
                'url': 'http://127.0.0.1:9201',
                'mode': 'tcp',
                'health': None,
                'error': 'connection refused',
            },
        ):
            result = discover(SCAN)
        self.assertFalse(result['online'])
        self.assertEqual(result['recommended'], '')

    def test_falls_back_to_common_ports(self):
        def fake_probe(url, **_kwargs):
            return {
                'online': False,
                'url': url,
                'mode': 'tcp',
                'health': None,
                'error': 'connection refused',
            }

        with patch('discover_agent.probe_agent', side_effect=fake_probe):
            result = discover({'files': []})
        urls = [probe['url'] for probe in result['candidates']]
        self.assertIn('http://127.0.0.1:8000', urls)
        self.assertIn('http://127.0.0.1:9201', urls)

    def test_health_candidate_outranks_tcp_only_ports(self):
        scan = {
            'files': [
                {
                    'path': 'internal/agent/evalcore.go',
                    'excerpt': 'mysql 127.0.0.1:3307\nredis 127.0.0.1:6381\n',
                }
            ]
        }

        def fake_probe(url, **_kwargs):
            if url.endswith(':9301'):
                return {
                    'online': True,
                    'url': url,
                    'mode': 'health',
                    'health': {'status': 200},
                    'error': None,
                }
            return {
                'online': True,
                'url': url,
                'mode': 'tcp',
                'health': None,
                'error': None,
            }

        with patch('discover_agent.probe_agent', side_effect=fake_probe):
            result = discover(scan, ['http://127.0.0.1:9301'])
        self.assertEqual(result['recommended'], 'http://127.0.0.1:9301')
        self.assertEqual(result['non_http_ports'], {'3307': 'database', '6381': 'redis'})
        self.assertNotIn(3307, result['ports'])


if __name__ == '__main__':
    unittest.main()
