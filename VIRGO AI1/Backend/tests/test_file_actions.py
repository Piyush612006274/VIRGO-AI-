from virgo.capabilities.tools.desktop_actions import execute_action


def run(action, path=None, **kwargs):
    return execute_action('file_' + action, {**({'path': str(path)} if path else {}), **kwargs})


def test_real_file_lifecycle(tmp_path, monkeypatch):
    monkeypatch.setenv('VIRGO_DATA_DIRECTORY', str(tmp_path / 'state'))
    folder = tmp_path / 'documents'
    assert run('mkdir', folder)['ok']
    original = folder / 'hello.txt'
    assert run('create', original, content='Hello नमस्ते\n')['verified']
    assert run('read', original)['content'] == 'Hello नमस्ते\n'
    assert run('edit', original, old_text='Hello', new_text='Hi')['ok']
    assert original.read_text(encoding='utf-8') == 'Hi नमस्ते\n'
    copied = folder / 'copy.txt'
    assert run('copy', original, destination=str(copied))['verified']
    moved = folder / 'moved.txt'
    assert run('move', copied, destination=str(moved))['ok']
    assert not copied.exists() and moved.read_bytes() == original.read_bytes()
    deleted = run('delete', moved)
    assert deleted['verified'] and not moved.exists()
    assert any(e['trash_id'] == deleted['entries'][0]['trash_id'] for e in run('trash_list')['entries'])
    assert run('restore', trash_id=deleted['entries'][0]['trash_id'])['verified']
    assert moved.read_bytes() == original.read_bytes()
    assert not any(e['original_path'] == str(moved) for e in run('trash_list')['entries'])
    assert len(run('list', folder)['entries']) == 2


def test_conflicts_preserve_contents(tmp_path, monkeypatch):
    monkeypatch.setenv('VIRGO_DATA_DIRECTORY', str(tmp_path / 'state'))
    path = tmp_path / 'a.txt'
    run('create', path, content='original')
    assert not run('create', path, content='overwrite')['ok']
    assert not run('copy', path, destination=str(path))['ok']
    assert not run('edit', path, old_text='missing', new_text='bad')['ok']
    assert path.read_text() == 'original'
    deleted = run('delete', path)
    path.write_text('new')
    assert not run('restore', trash_id=deleted['entries'][0]['trash_id'])['ok']
    assert path.read_text() == 'new'
    path.unlink()
    assert run('restore', trash_id=deleted['entries'][0]['trash_id'])['ok']
    assert path.read_text() == 'original'


def test_invalid_inputs_and_missing_paths(tmp_path):
    assert not run('read', 'relative.txt')['ok']
    assert not run('read', tmp_path / 'missing')['ok']
    assert not run('delete', tmp_path, permanent=True)['ok']
    assert not run('restore', trash_id='../bad')['ok']
    binary = tmp_path / 'binary'
    binary.write_bytes(b'\xff')
    assert not run('read', binary)['ok']


def test_permission_error_reported(tmp_path, monkeypatch):
    from virgo.capabilities.tools import file_actions
    def denied(path):
        raise PermissionError('Access denied')
    monkeypatch.setattr(file_actions, '_text', denied)
    result = run('read', tmp_path / 'restricted')
    assert not result['ok'] and result['error'] == 'PermissionError'




def test_recursive_folder_lifecycle(tmp_path):
    source = tmp_path / 'nested'
    (source / 'inner').mkdir(parents=True)
    (source / 'inner' / 'data.bin').write_bytes(b'abc')
    destination = tmp_path / 'copy'
    assert run('copy', source, destination=str(destination))['ok']
    moved = tmp_path / 'moved'
    assert run('move', destination, destination=str(moved))['ok']
    assert not destination.exists() and moved.exists()
    result = run('delete', moved)
    assert result['verified'] and not moved.exists()
    assert run('restore', trash_id=result['entries'][0]['trash_id'])['ok']
    assert (moved / 'inner' / 'data.bin').read_bytes() == b'abc'


def test_permanent_delete_refused(tmp_path):
    path = tmp_path / 'keep'
    path.write_text('keep')
    assert not run('delete', path, permanent=True)['ok']
    assert not run('permanent_delete', path)['ok']
    assert path.read_text() == 'keep'


def test_recycle_failure_keeps_source(tmp_path, monkeypatch):
    from virgo.capabilities.tools import recycle_bin
    path = tmp_path / 'keep.txt'
    path.write_text('preserved')
    def unavailable(path):
        raise OSError('Recycle unavailable')
    monkeypatch.setattr(recycle_bin, 'recycle', unavailable)
    assert not run('delete', path)['ok']
    assert path.read_text() == 'preserved'


def test_text_larger_than_old_limit(tmp_path):
    path = tmp_path / 'large.txt'
    text = 'a' * 1_000_001
    assert run('create', path, content=text)['ok']
    assert run('read', path)['content'] == text
