import unittest
import tempfile
import json
from pathlib import Path

from autorclone_core.config import Config, ConfigError

class TestConfig(unittest.TestCase):
    def test_load_valid_config(self):
        with tempfile.TemporaryDirectory() as td:
            cfg_path = Path(td) / 'config.json'
            data = {
                "source_remote": "src",
                "dest_remote": "dst",
            }
            cfg_path.write_text(json.dumps(data), encoding='utf-8')
            cfg = Config(cfg_path)
            self.assertEqual(cfg.get('source_remote'), 'src')
            self.assertEqual(cfg.get('dest_remote'), 'dst')
            # defaults applied
            self.assertIn('service_accounts_dir', cfg._data)
            self.assertIn('log_dir', cfg._data)

    def test_missing_required_keys(self):
        with tempfile.TemporaryDirectory() as td:
            cfg_path = Path(td) / 'config.json'
            cfg_path.write_text(json.dumps({}), encoding='utf-8')
            with self.assertRaises(ConfigError):
                Config(cfg_path)

if __name__ == '__main__':
    unittest.main()
