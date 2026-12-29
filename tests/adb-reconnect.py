import runpy
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import Mock, patch

g = runpy.run_path('adb-reconnect')['connect'].__globals__
target = g['resolve']('127.0.0.1', None)
serial = target.serial(43210)
with tempfile.TemporaryDirectory() as folder:
    cache = Path(folder) / 'port'
    adb = Mock(return_value='unreadable')
    states = Mock(side_effect=[{serial: 'connecting'}, {serial: 'device'}])
    with patch.dict(g, adb=adb, connections=states, cache_path=lambda: cache,
                    candidates=lambda target, skip: (), report=Mock(), say=Mock()), patch('time.sleep'):
        assert g['connect'](target) == 1
        assert not cache.exists()
        adb.assert_called_once()
        adb.return_value = g['boot_id']()
        states.side_effect = [{serial: 'device'}, {}, {}, {}, {}, {}, {}]
        assert g['connect'](target) == 0
        assert cache.read_text() == '43210'
        assert g['connect'](target) == 1
        assert target.port == 43210
        target.port = 1234
        adb.return_value = 'failed to connect: refused'
        g['candidates'] = lambda target, skip: [target.port]
        assert g['connect'](target) == 1
        g['say'].assert_called_with('127.0.0.1:1234: failed to connect: refused')
        states.side_effect = subprocess.TimeoutExpired(['adb', 'devices'], 10)
        assert 'timed out' in g['main']([])
print('PASS reconnect')

with tempfile.TemporaryDirectory() as folder, patch('time.sleep'):
    cache = Path(folder) / 'port'
    states = Mock(return_value={serial: 'device'})
    adb = Mock(return_value='failed to connect: refused')
    with patch.dict(g, adb=adb, connections=states, cache_path=lambda: cache,
                    candidates=lambda target, skip: (), report=Mock(), say=Mock(),
                    boot_id=lambda: None):
        assert g['connect'](target) == 1
        assert not cache.exists()
        adb.assert_not_called()
        states.return_value = {serial: 'authorizing'}
        assert g['connect'](target) == 1
        g['say'].assert_called_with(f'{serial}: authorizing')
        adb.assert_not_called()
        states.return_value = {serial: 'unauthorized'}
        assert g['connect'](target) == 1
        assert 'accept the prompt' in g['say'].call_args.args[0]
        states.side_effect = [{}, {serial: 'offline'}, {target.serial(43211): 'device'}]
        g['candidates'] = lambda target, skip: [43210, 43211]
        g['boot_id'] = lambda: 'a' * 36
        adb.side_effect = ['failed to connect: refused', '', 'connected', '00000000-0000-0000-0000-000000000000', '']
        assert g['connect'](target) == 1
        g['say'].assert_called_with(f'{serial}: offline: failed to connect: refused')
        with patch('os.replace', side_effect=OSError):
            assert g['success'](target, serial, 0) == 0
            assert not list(cache.parent.iterdir())
print('PASS reconnect review cases')

with patch('time.sleep'), patch.dict(g, adb=Mock(return_value='connected'), say=Mock(),
                                    connections=Mock(side_effect=[{}] + [{serial: 'connecting'}] * 21),
                                    candidates=lambda target, skip: [43210, 43210]):
    assert g['connect'](target) == 1
    g['adb'].assert_called_once_with('connect', serial)
    g['say'].assert_called_with(f'{serial}: connecting: connected')
print('PASS pending transport preserved')
