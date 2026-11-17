"""Real Gemini file tools: create then recycle a dedicated acceptance folder."""
import json
import uuid
from pathlib import Path
from launch import configure, ROOT
configure()
from virgo.providers.llm.gemini_provider import GeminiLLMProvider
from virgo.contracts.models import LLMRequest
from virgo.capabilities.tools.desktop_actions import execute_action
from virgo.capabilities.tools.recycle_bin import entries

path = ROOT.parent / ('Virgo-Recycle-Test-' + uuid.uuid4().hex[:8])
provider = GeminiLLMProvider()
reply = provider.generate(LLMRequest(model=provider.model, prompt=
    f'Use file_mkdir to create exactly this folder: {path}. Then use file_delete to send that same folder to Windows Recycle Bin. Never permanently delete anything. Report actual results.'))
matches = [item for item in entries() if item['original_path'].casefold() == str(path).casefold()]
assert not path.exists() and matches, 'Model did not complete verified create/recycle'
print(json.dumps({'folder': str(path), 'recycle_bin_verified': True, 'reply': reply.text}), flush=True)
restored = execute_action('file_restore', {'trash_id': matches[0]['trash_id']})
assert restored['ok'] and path.is_dir(), restored
result = execute_action('file_delete', {'path': str(path)})
assert result['ok'] and result['verified'], result
print('Restore and re-recycle verified; test folder remains in Windows Recycle Bin.', flush=True)
