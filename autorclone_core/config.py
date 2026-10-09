import json
import os
from pathlib import Path

DEFAULT_CONFIG_PATH = Path('config.json')

class ConfigError(Exception):
    pass

class Config:
    """Load and validate configuration for Autorclone.

    Expected keys (with defaults where applicable):
    - source_remote (required)
    - dest_remote (required)
    - service_accounts_dir (default: 'service_accounts')
    - log_dir (default: 'logs')
    - google_group_email (optional)
    - use_google_group (default: False)
    - transfers (default: 4)
    - checkers (default: 8)
    - tpslimit (default: 3)
    - max_transfer_per_sa (default: '15G')
    - dry_run (default: False)
    - stop_on_upload_limit (default: True)
    - ignore_existing (default: True)
    - extra_flags (default: [])
    """

    def __init__(self, path: str | os.PathLike = DEFAULT_CONFIG_PATH):
        self.path = Path(path)
        if not self.path.exists():
            raise ConfigError(f'Config file not found: {self.path}')
        try:
            self._data = json.loads(self.path.read_text(encoding='utf-8'))
        except Exception as exc:
            raise ConfigError(f'Could not parse config JSON: {exc}')
        self._apply_defaults()
        self._validate()

    def _apply_defaults(self):
        defaults = {
            'service_accounts_dir': 'service_accounts',
            'log_dir': 'logs',
            'use_google_group': False,
            'transfers': 4,
            'checkers': 8,
            'tpslimit': 3,
            'max_transfer_per_sa': '15G',
            'dry_run': False,
            'stop_on_upload_limit': True,
            'ignore_existing': True,
            'extra_flags': [],
        }
        for k, v in defaults.items():
            self._data.setdefault(k, v)

    def _validate(self):
        required = ['source_remote', 'dest_remote']
        missing = [k for k in required if not self._data.get(k)]
        if missing:
            raise ConfigError(f'Missing required config keys: {", ".join(missing)}')
        # Ensure extra_flags is a list
        if not isinstance(self._data.get('extra_flags'), list):
            raise ConfigError('extra_flags must be a list')

    def get(self, key, default=None):
        return self._data.get(key, default)

    def __getitem__(self, key):
        return self._data[key]

    def __repr__(self):
        return f'<Config {self._data}>'
