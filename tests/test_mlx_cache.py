"""MLX's reusable buffers are bounded before either kind of model loads."""
import json
import os
import sys
import tempfile
import types
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np

from imprint import config, config_schema, mlx_runtime


class MlxCacheTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)
        self.enterContext(patch.dict(os.environ, {'IMPRINT_DATA_DIR': folder.name}))
        os.environ.pop('IMPRINT_MLX_CACHE_MB', None)
        self.core = types.ModuleType('mlx.core')
        self.core.set_cache_limit = MagicMock()
        self.core.cpu, self.core.gpu = 'cpu', 'gpu'
        self.core.metal = types.SimpleNamespace(is_available=lambda: True)
        self.core.default_stream = lambda device: device
        self.core.stream = lambda stream: nullcontext()
        self.core.array, self.core.arange, self.core.float32 = np.array, np.arange, np.float32
        self.tokenizer = MagicMock()
        self.tokenizer.encode.side_effect = lambda text, add_special_tokens: [1, 2] if add_special_tokens else [1]
        self.backbone = MagicMock(return_value=np.ones((1, 2, 4)))
        self.load_embedding = MagicMock(return_value=(self.backbone, {'eos_token_id': 2}))
        self.load_text = MagicMock(return_value=(object(), self.tokenizer))
        package = types.ModuleType('mlx')
        package.core = self.core
        lm = types.ModuleType('mlx_lm')
        lm.load = self.load_text
        qwen = types.ModuleType('mlx_lm.models.qwen3')
        qwen.ModelArgs, qwen.Qwen3Model = object, object
        utils = types.ModuleType('mlx_lm.utils')
        utils.load_model = self.load_embedding
        utils.load_tokenizer = MagicMock(return_value=self.tokenizer)
        self.enterContext(patch.dict(sys.modules, {
            'mlx': package, 'mlx.core': self.core, 'mlx_lm': lm,
            'mlx_lm.models': types.ModuleType('mlx_lm.models'),
            'mlx_lm.models.qwen3': qwen, 'mlx_lm.utils': utils,
        }))
        for key, value in {'MODEL_FAMILY': 'qwen3', 'POOLING': 'auto', 'MODEL_FILE': '', 'DEVICE': 'auto'}.items():
            self.enterContext(patch.object(config, key, value))
        self.enterContext(patch.object(mlx_runtime, 'model_path', return_value=self.path))
        self.snapshot = self.enterContext(patch.object(mlx_runtime, 'snapshot'))

    def configured(self, mb):
        (self.path / 'config.json').write_text(json.dumps({'model': {'mlx_cache_mb': mb}}))

    def expect_limit_before_load(self, load, mb):
        def loaded(*args, **kwargs):
            self.core.set_cache_limit.assert_called_once_with(mb * 1024 * 1024)
            return load.return_value

        load.side_effect = loaded

    def test_embedding_default_is_applied_before_weights_load_and_not_on_each_embed(self):
        self.expect_limit_before_load(self.load_embedding, 256)
        model = mlx_runtime.EmbeddingModel(download=False)
        np.testing.assert_array_equal(model.embed(['text']), np.ones((1, 4)))
        model.embed(['another text'])
        self.core.set_cache_limit.assert_called_once_with(256 * 1024 * 1024)
        self.snapshot.assert_not_called()

    def test_embedding_load_uses_config_json(self):
        self.configured(512)
        self.expect_limit_before_load(self.load_embedding, 512)
        mlx_runtime.EmbeddingModel()
        self.snapshot.assert_called_once()

    def test_environment_overrides_config_and_zero_disables_cache(self):
        self.configured(512)
        for mb in (0, 64):
            with self.subTest(mb=mb), patch.dict(os.environ, {'IMPRINT_MLX_CACHE_MB': str(mb)}):
                self.core.set_cache_limit.reset_mock()
                self.expect_limit_before_load(self.load_embedding, mb)
                mlx_runtime.EmbeddingModel(download=False)

    def test_local_text_model_applies_the_same_setting_before_load(self):
        self.configured(128)
        self.expect_limit_before_load(self.load_text, 128)
        mlx_runtime.TextModel(self.path, context=2048, gpu_layers=0)
        self.core.set_cache_limit.assert_called_once_with(128 * 1024 * 1024)

    def test_cache_size_requires_whole_nonnegative_mib(self):
        for valid in ('0', 256, '65536'):
            self.assertEqual(config_schema.mlx_cache_mb(valid), int(valid))
        for invalid in (-1, 65537, True, 1.5, '1.5', 'many', None):
            with self.subTest(value=invalid), self.assertRaises(ValueError):
                config_schema.mlx_cache_mb(invalid)


if __name__ == '__main__':
    unittest.main()
