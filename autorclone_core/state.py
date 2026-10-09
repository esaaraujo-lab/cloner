import json
from pathlib import Path
from threading import Lock

_state_lock = Lock()

DEFAULT_STATE_PATH = Path('autorclone_state.json')

class StateError(Exception):
    pass

class State:
    """Load, modify and persist the autorclone runtime state.

    The JSON file contains keys used by the orchestrator to resume work and
    report progress:
        - current_project_id
        - last_index
        - pending
        - success
        - failed
        - last_exit_reason
        - last_copy_status
    """

    def __init__(self, path: str | Path = DEFAULT_STATE_PATH):
        self.path = Path(path)
        self._data = self._load()
        self._ensure_keys()

    def _load(self) -> dict:
        with _state_lock:
            if not self.path.is_file():
                # Return a fresh template if the file does not exist
                return {}
            try:
                return json.loads(self.path.read_text(encoding='utf-8'))
            except Exception as exc:
                raise StateError(f'Could not read state file {self.path}: {exc}')

    def _ensure_keys(self):
        # Provide defaults for missing keys so the orchestrator can rely on them
        defaults = {
            'current_project_id': None,
            'last_index': 0,
            'pending': 0,
            'success': 0,
            'failed': 0,
            'last_exit_reason': None,
            'last_copy_status': None,
        }
        for k, v in defaults.items():
            self._data.setdefault(k, v)

    def save(self):
        with _state_lock:
            self.path.write_text(json.dumps(self._data, indent=2, ensure_ascii=False), encoding='utf-8')

    # Helper getters / setters used by the orchestrator
    def get(self, key, default=None):
        return self._data.get(key, default)

    def set(self, key, value):
        self._data[key] = value
        self.save()

    def increment(self, key, amount=1):
        self._data[key] = self._data.get(key, 0) + amount
        self.save()

    def __repr__(self):
        return f'<State {self._data}>'
