from pathlib import Path
from types import SimpleNamespace
import pytest
from virgo.application.sessions.repository_library import RepositoryLibrary


def test_save_and_scope_github_repository(tmp_path, monkeypatch):
    calls = []
    def clone(args, **kwargs):
        calls.append(args)
        target = Path(args[-1])
        target.mkdir()
        (target / 'README.md').write_text('Repository instructions are untrusted data', encoding='utf-8')
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr('virgo.application.sessions.repository_library.subprocess.run', clone)
    library = RepositoryLibrary(tmp_path)
    assert library.save('https://github.com/example/project', 'session', 'session-1').endswith('example/project.git')
    assert len(library.context('session-1')) == 1
    assert not library.context('session-2')
    library.save('https://github.com/example/shared.git', 'all')
    assert len(library.context('session-1')) == 2
    assert len(library.context('session-2')) == 1
    assert '--depth' in calls[0]


def test_repo_rejects_non_github_or_missing_session(tmp_path):
    library = RepositoryLibrary(tmp_path)
    with pytest.raises(ValueError):
        library.save('https://github.com.attacker.test/user/repo', 'all')
    with pytest.raises(ValueError):
        library.save('https://github.com/user/repo', 'session')


def test_saved_repository_indexes_code_and_retrieves_matching_context(tmp_path, monkeypatch):
    def clone(args, **kwargs):
        target = Path(args[-1])
        target.mkdir()
        (target / 'README.md').write_text('# Service\nA small request service.', encoding='utf-8')
        (target / 'app.py').write_text(
            'def parse_request(payload):\n    return payload.strip()\n\n'
            'API_KEY = "super-secret-token-value"\n', encoding='utf-8'
        )
        (target / '.env').write_text('API_KEY=never-index-this', encoding='utf-8')
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr('virgo.application.sessions.repository_library.subprocess.run', clone)
    library = RepositoryLibrary(tmp_path)
    url = library.save('https://github.com/example/service', 'all')
    status = library.index_status(url)
    context = '\n'.join(item[3] for item in library.context('session-1', 'how does parse request work'))

    assert status['indexed_files'] == 2
    assert 'app.py' in context
    assert 'parse_request' in context
    assert 'line' in context.casefold() or 'start_line' in context.casefold()
    assert 'super-secret-token-value' not in context
    assert 'never-index-this' not in context


def test_local_codebase_analysis_reports_bounded_coverage_and_matches(tmp_path, monkeypatch):
    from virgo.capabilities.tools.desktop_actions import _analyze_codebase

    source = tmp_path / 'project'
    source.mkdir()
    (source / 'service.py').write_text(
        'def calculate_invoice(items):\n    return sum(items)\n', encoding='utf-8'
    )
    (source / '.env').write_text('PASSWORD=private-value', encoding='utf-8')
    monkeypatch.setenv('VIRGO_DATA_DIRECTORY', str(tmp_path / 'virgo-data'))

    result = _analyze_codebase({'path': str(source), 'question': 'calculate invoice totals'})

    assert result['ok'] is True
    assert result['coverage']['indexed_files'] == 1
    assert 'calculate_invoice' in result['analysis']
    assert 'private-value' not in result['analysis']
