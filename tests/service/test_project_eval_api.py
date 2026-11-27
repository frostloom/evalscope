import json

import pytest

pytest.importorskip('flask')

from evalscope.service.app import create_app


def _eval_set(root, task_id='t1'):
    root.mkdir(parents=True, exist_ok=True)
    path = root / 'eval_set.v1.jsonl'
    task = {
        'id': task_id,
        'version': 1,
        'question': '查余额',
        'system': '客服',
        'messages': [],
        'rubric': [{'id': 'c1', 'criterion': '回答正确', 'must_pass': True,
                    'evidence_requirement': 'answer'}],
        'checks': [],
        'exec': {'type': 'agent_api', 'protocol': 'rest_steps',
                 'agent_url_env': 'EVAL_AGENT_URL', 'trace': {'mode': 'auto'},
                 'session': {'id_from': 'sample_id'}},
        'source_refs': [],
        'origin': 'fact',
        'materials': [],
        'metadata': {},
    }
    path.write_text(json.dumps(task, ensure_ascii=False), encoding='utf-8')
    return path


def test_feature_hidden_when_disabled(tmp_path):
    client = create_app(outputs=str(tmp_path / 'outputs')).test_client()
    assert client.get('/api/v1/project-eval').status_code == 404
    assert 'project_eval_enabled' not in client.get('/api/v1/config').get_json()


def test_config_reports_disabled_flag(tmp_path):
    client = create_app(outputs=str(tmp_path / 'outputs'), enable_project_eval=False).test_client()
    assert client.get('/api/v1/config').get_json()['project_eval_enabled'] is False


def test_env_flag_enables_project_eval(tmp_path, monkeypatch):
    root = tmp_path / 'root'
    root.mkdir()
    monkeypatch.setenv('EVALSCOPE_ENABLE_PROJECT_EVAL', '1')
    client = create_app(outputs=str(tmp_path / 'outputs'), eval_set_roots=[str(root)]).test_client()
    assert client.get('/api/v1/project-eval').status_code == 200
    assert client.get('/api/v1/config').get_json()['project_eval_enabled'] is True


def test_state_roots_endpoint(tmp_path):
    root = tmp_path / 'root'
    root.mkdir()
    state = tmp_path / 'state'
    state.mkdir()
    app = create_app(
        outputs=str(tmp_path / 'outputs'),
        enable_project_eval=True,
        eval_set_roots=[str(root)],
        state_roots=[str(state)],
    )
    response = app.test_client().get('/api/v1/project-eval/state-roots')
    assert response.status_code == 200
    assert response.get_json()['roots'] == [str(state.resolve())]


def test_import_rejects_path_outside_roots(tmp_path):
    root = tmp_path / 'root'
    root.mkdir()
    outside = _eval_set(tmp_path / 'outside')
    app = create_app(
        outputs=str(tmp_path / 'outputs'),
        enable_project_eval=True,
        eval_set_roots=[str(root)],
    )
    response = app.test_client().post('/api/v1/project-eval/import', json={'path': str(outside)})
    assert response.status_code == 403


def test_import_and_list(tmp_path):
    root = tmp_path / 'root'
    path = _eval_set(root)
    app = create_app(
        outputs=str(tmp_path / 'outputs'),
        enable_project_eval=True,
        eval_set_roots=[str(root)],
    )
    client = app.test_client()

    response = client.post('/api/v1/project-eval/import', json={'path': str(path)})
    assert response.status_code == 200
    entry = response.get_json()
    assert entry['task_count'] == 1

    listing = client.get('/api/v1/project-eval').get_json()
    assert listing['items'][0]['id'] == entry['id']
    assert listing['items'][0]['path'] == str(path.resolve())


def test_import_rejects_invalid_jsonl(tmp_path):
    root = tmp_path / 'root'
    root.mkdir()
    path = root / 'bad.jsonl'
    path.write_text('{"id": "t1"}', encoding='utf-8')
    app = create_app(
        outputs=str(tmp_path / 'outputs'),
        enable_project_eval=True,
        eval_set_roots=[str(root)],
    )
    response = app.test_client().post('/api/v1/project-eval/import', json={'path': str(path)})
    assert response.status_code == 422


def test_task_preview_endpoint(tmp_path):
    root = tmp_path / 'root'
    path = _eval_set(root)
    app = create_app(
        outputs=str(tmp_path / 'outputs'),
        enable_project_eval=True,
        eval_set_roots=[str(root)],
    )
    client = app.test_client()
    entry = client.post('/api/v1/project-eval/import', json={'path': str(path)}).get_json()
    preview = client.get(f"/api/v1/project-eval/{entry['id']}/tasks").get_json()
    assert preview['items'][0]['id'] == 't1'
    assert preview['items'][0]['checks'] == []
    assert preview['items'][0]['exec_type'] == 'agent_api'


def test_import_sets_name_status_and_verification(tmp_path):
    root = tmp_path / 'root'
    path = _eval_set(root)
    app = create_app(
        outputs=str(tmp_path / 'outputs'),
        enable_project_eval=True,
        eval_set_roots=[str(root)],
    )
    client = app.test_client()
    entry = client.post(
        '/api/v1/project-eval/import',
        json={'path': str(path), 'name': 'checkout-set', 'verified': True},
    ).get_json()
    assert entry['name'] == 'checkout-set'
    assert entry['status'] == 'imported'
    assert entry['verified'] is True
    listing = client.get('/api/v1/project-eval').get_json()
    assert listing['items'][0]['name'] == 'checkout-set'


def test_import_stores_agent_and_state_for_prefill(tmp_path):
    root = tmp_path / 'root'
    path = _eval_set(root)
    state = tmp_path / 'state'
    state.mkdir()
    app = create_app(
        outputs=str(tmp_path / 'outputs'),
        enable_project_eval=True,
        eval_set_roots=[str(root)],
        state_roots=[str(state)],
    )
    client = app.test_client()
    entry = client.post(
        '/api/v1/project-eval/import',
        json={
            'path': str(path),
            'agent_url': 'http://127.0.0.1:9301',
            'project_root': str(state),
        },
    ).get_json()
    assert entry['agent_url'] == 'http://127.0.0.1:9301'
    assert entry['project_root'] == str(state.resolve())


def test_import_reads_agent_and_state_from_env_assumptions(tmp_path):
    root = tmp_path / 'root'
    path = _eval_set(root)
    task = json.loads(path.read_text(encoding='utf-8'))
    state = tmp_path / 'state'
    state.mkdir()
    task['metadata'] = {
        'env_assumptions': {
            'agent_url': 'http://127.0.0.1:9301',
            'state_dir': str(state),
        }
    }
    path.write_text(json.dumps(task, ensure_ascii=False), encoding='utf-8')
    app = create_app(
        outputs=str(tmp_path / 'outputs'),
        enable_project_eval=True,
        eval_set_roots=[str(root)],
        state_roots=[str(state)],
    )
    entry = app.test_client().post('/api/v1/project-eval/import', json={'path': str(path)}).get_json()
    assert entry['agent_url'] == 'http://127.0.0.1:9301'
    assert entry['project_root'] == str(state.resolve())


def test_import_rejects_project_root_outside_state_roots(tmp_path):
    root = tmp_path / 'root'
    path = _eval_set(root)
    state = tmp_path / 'state'
    state.mkdir()
    outside = tmp_path / 'outside'
    outside.mkdir()
    app = create_app(
        outputs=str(tmp_path / 'outputs'),
        enable_project_eval=True,
        eval_set_roots=[str(root)],
        state_roots=[str(state)],
    )
    response = app.test_client().post(
        '/api/v1/project-eval/import',
        json={'path': str(path), 'project_root': str(outside)},
    )
    assert response.status_code == 403
    assert 'outside state roots' in response.get_json()['error']


def test_run_rejects_project_root_outside_state_roots(tmp_path, monkeypatch):
    root = tmp_path / 'root'
    path = _eval_set(root)
    state = tmp_path / 'state'
    state.mkdir()
    outside = tmp_path / 'outside'
    outside.mkdir()
    app = create_app(
        outputs=str(tmp_path / 'outputs'),
        enable_project_eval=True,
        eval_set_roots=[str(root)],
        state_roots=[str(state)],
    )
    client = app.test_client()
    entry = client.post('/api/v1/project-eval/import', json={'path': str(path)}).get_json()

    import evalscope.service.blueprints.project_eval as blueprint

    monkeypatch.setattr(
        blueprint,
        '_probe_agent_url',
        lambda agent_url: {
            'status': 'online',
            'url': agent_url,
            'mode': 'health',
            'endpoint': f'{agent_url}/health',
            'http_status': 200,
            'checked_at': '2026-11-27T00:00:00',
            'error': None,
        },
    )
    response = client.post(
        f"/api/v1/project-eval/{entry['id']}/run",
        json={'agent_url': 'http://127.0.0.1:9301', 'project_root': str(outside)},
    )
    assert response.status_code == 403
    assert 'outside state roots' in response.get_json()['error']


def test_probe_updates_status(tmp_path, monkeypatch):
    root = tmp_path / 'root'
    path = _eval_set(root)
    app = create_app(
        outputs=str(tmp_path / 'outputs'),
        enable_project_eval=True,
        eval_set_roots=[str(root)],
    )
    client = app.test_client()
    entry = client.post('/api/v1/project-eval/import', json={'path': str(path)}).get_json()

    import evalscope.service.blueprints.project_eval as blueprint

    monkeypatch.setattr(
        blueprint,
        '_probe_agent_url',
        lambda agent_url: {
            'status': 'offline',
            'url': agent_url,
            'mode': 'tcp',
            'endpoint': agent_url,
            'http_status': None,
            'checked_at': '2026-11-27T00:00:00',
            'error': 'connection refused',
        },
    )
    response = client.post(
        f"/api/v1/project-eval/{entry['id']}/probe",
        json={'agent_url': 'http://127.0.0.1:1'},
    )
    assert response.status_code == 200
    body = response.get_json()
    assert body['probe']['status'] == 'offline'
    assert body['entry']['status'] == 'offline'
    assert body['entry']['last_probe_error'] == 'connection refused'


def test_run_refuses_offline_agent(tmp_path, monkeypatch):
    root = tmp_path / 'root'
    path = _eval_set(root)
    app = create_app(
        outputs=str(tmp_path / 'outputs'),
        enable_project_eval=True,
        eval_set_roots=[str(root)],
    )
    client = app.test_client()
    entry = client.post('/api/v1/project-eval/import', json={'path': str(path)}).get_json()

    import evalscope.service.blueprints.project_eval as blueprint

    monkeypatch.setattr(
        blueprint,
        '_probe_agent_url',
        lambda agent_url: {
            'status': 'offline',
            'url': agent_url,
            'mode': 'tcp',
            'endpoint': agent_url,
            'http_status': None,
            'checked_at': '2026-11-27T00:00:00',
            'error': 'connection refused',
        },
    )
    response = client.post(
        f"/api/v1/project-eval/{entry['id']}/run",
        json={'agent_url': 'http://127.0.0.1:1', 'judge': {}},
    )
    assert response.status_code == 409
    assert 'not reachable' in response.get_json()['error']


def test_delete_removes_entry(tmp_path):
    root = tmp_path / 'root'
    path = _eval_set(root)
    app = create_app(
        outputs=str(tmp_path / 'outputs'),
        enable_project_eval=True,
        eval_set_roots=[str(root)],
    )
    client = app.test_client()
    entry = client.post('/api/v1/project-eval/import', json={'path': str(path)}).get_json()
    response = client.delete(f"/api/v1/project-eval/{entry['id']}")
    assert response.status_code == 200
    assert client.get('/api/v1/project-eval').get_json()['items'] == []
    assert path.is_file()


def test_run_records_success_when_agent_online(tmp_path, monkeypatch):
    root = tmp_path / 'root'
    path = _eval_set(root)
    app = create_app(
        outputs=str(tmp_path / 'outputs'),
        enable_project_eval=True,
        eval_set_roots=[str(root)],
    )
    client = app.test_client()
    entry = client.post('/api/v1/project-eval/import', json={'path': str(path)}).get_json()

    import evalscope.service.blueprints.project_eval as blueprint

    monkeypatch.setattr(
        blueprint,
        '_probe_agent_url',
        lambda agent_url: {
            'status': 'online',
            'url': agent_url,
            'mode': 'health',
            'endpoint': f'{agent_url}/health',
            'http_status': 200,
            'checked_at': '2026-11-27T00:00:00',
            'error': None,
        },
    )
    monkeypatch.setattr(blueprint, 'run_in_subprocess', lambda *args, **kwargs: True)
    monkeypatch.setattr(blueprint, 'create_log_file', lambda *args, **kwargs: None)
    monkeypatch.setattr(blueprint, 'build_task_info', lambda *args, **kwargs: {})
    monkeypatch.setattr(blueprint, 'finish_task', lambda *args, **kwargs: None)

    response = client.post(
        f"/api/v1/project-eval/{entry['id']}/run",
        json={'agent_url': 'http://127.0.0.1:9201', 'judge': {}},
    )
    assert response.status_code == 200
    assert response.get_json()['status'] == 'completed'
    listing = client.get('/api/v1/project-eval').get_json()
    assert listing['items'][0]['status'] == 'online'
    assert listing['items'][0]['last_run']['status'] == 'completed'
    assert listing['items'][0]['last_run']['task_id'] == response.get_json()['task_id']
    run_meta = tmp_path / 'outputs' / response.get_json()['task_id'] / 'run.json'
    assert run_meta.is_file()
    payload = json.loads(run_meta.read_text(encoding='utf-8'))
    assert payload['eval_set_sha256']
    assert 'api_key' not in json.dumps(payload)


def test_run_config_does_not_persist_api_keys(tmp_path):
    root = tmp_path / 'root'
    path = _eval_set(root)
    app = create_app(
        outputs=str(tmp_path / 'outputs'),
        enable_project_eval=True,
        eval_set_roots=[str(root)],
    )
    client = app.test_client()
    entry = client.post('/api/v1/project-eval/import', json={'path': str(path)}).get_json()
    from evalscope.service.blueprints.project_eval import _build_task_config

    with app.app_context():
        config = _build_task_config(
            entry,
            {'agent_url': 'http://127.0.0.1:9201',
             'judge': {'strategy': 'llm', 'models': {'model_id': 'stub',
                                                      'api_url': 'http://127.0.0.1:1/v1',
                                                      'api_key': 'secret'}}},
            'task-1',
        )
    assert 'secret' not in str(config.model_dump())
    assert config.eval_batch_size == 1
