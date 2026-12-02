import os
import types
import tempfile
from pathlib import Path
from unittest.mock import Mock, patch
from django.test import SimpleTestCase
from course.embeddings import local_sentence_transformer, _sentence_model
from aiassistant.gateway import AIUnavailable


class LocalEmbeddingAdapterTests(SimpleTestCase):
    def test_local_only_safe_model_loading_and_cpu_encoding(self):
        factory = Mock()
        factory.return_value.encode.return_value.tolist.return_value = [[1.0, 0.0]]
        _sentence_model.cache_clear()
        self.addCleanup(_sentence_model.cache_clear)
        with patch.dict("sys.modules", {"sentence_transformers": types.SimpleNamespace(SentenceTransformer=factory)}), \
                patch.dict(os.environ, {"AI_EMBEDDING_MODEL_PATH": str(Path(tempfile.gettempdir()) / "synthetic-approved-model")}), patch("pathlib.Path.is_dir", return_value=True):
            self.assertEqual(local_sentence_transformer(["Synthetic text"]), [[1.0, 0.0]])
        self.assertTrue(factory.call_args.kwargs["local_files_only"])
        self.assertFalse(factory.call_args.kwargs["trust_remote_code"])
        self.assertFalse(factory.call_args.kwargs["token"])
        self.assertEqual(factory.call_args.kwargs["device"], "cpu")

    def test_hub_names_cannot_trigger_implicit_downloads(self):
        with patch.dict(os.environ, {"AI_EMBEDDING_MODEL_PATH": "unreviewed/model-id"}):
            with self.assertRaises(AIUnavailable):
                local_sentence_transformer(["Synthetic text"])
