import base64
import copy
import struct
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from qdrant_client import QdrantClient, models

from imprint import config, embedding_migration as migration, mlx_runtime, queue, upkeep, vectorstore


class AppleSiliconConversionTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.dict("os.environ", {"IMPRINT_DATA_DIR": directory, "IMPRINT_WORKSPACE": "default",
                                                    "IMPRINT_SYNC_REEMBED_RECEIVED": "true"}))
        self.addCleanup(upkeep.reset)
        self.enterContext(patch.object(mlx_runtime, "enabled", return_value=True))
        self.enterContext(patch.multiple(config, MODEL_NAME=mlx_runtime.EMBEDDING[0],
                                        MODEL_REVISION=mlx_runtime.EMBEDDING[1],
                                        MODEL_FILE="", QDRANT_HOST="127.0.0.1", QDRANT_NO_SPAWN=False,
                                        EMBEDDING_DIM=2, POOLING="auto"))
        self.retired = config.retired_mlx_identity()
        self.info = SimpleNamespace(config=SimpleNamespace(
            metadata={"imprint_embedding_identity": self.retired, "other": "keep"},
            params=SimpleNamespace(vectors={config.QDRANT_VECTOR_NAME: SimpleNamespace(size=2)}),
        ))
        self.client = Mock()
        self.client.get_collection.return_value = self.info
        self.client.count.return_value.count = 3
        self.client.set_payload.return_value.status = models.UpdateStatus.COMPLETED
        self.client.delete_payload.return_value.status = models.UpdateStatus.COMPLETED
        self.client.update_collection.side_effect = self.save_metadata
        self.get_client = self.enterContext(patch.object(vectorstore, "_get_client", return_value=self.client))

    def collection(self, points):
        client = QdrantClient(":memory:")
        self.addCleanup(client.close)
        self.get_client.return_value = client
        name = config.collection_name()
        client.create_collection(name, metadata=self.info.config.metadata, vectors_config={
            config.QDRANT_VECTOR_NAME: models.VectorParams(size=2, distance=models.Distance.COSINE)})
        client.upsert(name, points)
        return client, name

    def save_metadata(self, name, metadata):
        self.info.config.metadata = copy.deepcopy(metadata)
        return True

    def test_a_mac_on_the_shipped_checkpoint_has_the_gguf_identity(self):
        gguf = config._embedding_identity(*config._GGUF)
        self.assertEqual(config.embedding_identity(), gguf)
        self.assertNotEqual(self.retired, gguf)
        self.assertEqual(config.sibling_identity(), self.retired)

    def test_conversion_marks_every_vector_but_the_ggufs_and_takes_the_shared_identity(self):
        self.client.scroll.side_effect = [([models.Record(id=1), models.Record(id=2)], 2),
                                          ([models.Record(id=3)], None)]
        marker = config.get_data_dir() / "provisional-vectors-default"
        migration.run()

        target = config.embedding_identity()
        marks = {"vector_provisional": True, "vector_identity": self.retired, "vector_from_peer": True}
        self.assertEqual([call.args[1:3] for call in self.client.set_payload.call_args_list],
                         [(marks, [1, 2]), (marks, [3])])
        # Every page skips the vectors received from a GGUF device...
        shared = models.FieldCondition(key="vector_identity", match=models.MatchValue(value=target))
        for call in self.client.scroll.call_args_list:
            self.assertEqual(call.kwargs["scroll_filter"], models.Filter(must_not=[shared]))
            self.assertFalse(call.kwargs["with_vectors"])
        # ...which lose their markers: they are this device's kind now.
        cleared = []
        for call in self.client.delete_payload.call_args_list:
            _, keys, selector = call.args
            self.assertEqual(selector, models.Filter(must=[shared]))
            cleared.extend(keys)
        self.assertCountEqual(cleared, vectorstore.PROVISIONAL_FIELDS)
        self.assertEqual(self.info.config.metadata["imprint_embedding_identity"], target)
        self.assertIsNone(self.info.config.metadata["imprint_embedding_migration"])
        self.assertEqual(self.info.config.metadata["other"], "keep")
        self.assertFalse(migration.pending(self.info))
        self.assertTrue(marker.read_text(encoding="utf-8"))  # upkeep re-embeds what no paired device sends
        self.client.update_vectors.assert_not_called()
        self.client.upsert.assert_not_called()
        self.client.delete.assert_not_called()

    def test_a_stop_while_marking_keeps_the_old_identity_and_a_rerun_finishes(self):
        self.client.scroll.side_effect = [([models.Record(id=1)], 2), RuntimeError("interrupted"),
                                          ([models.Record(id=1)], 2), ([models.Record(id=2)], None)]
        with self.assertRaisesRegex(RuntimeError, "interrupted"):
            migration.run()
        self.assertEqual(self.info.config.metadata["imprint_embedding_identity"], self.retired)
        self.assertTrue(migration.pending(self.info))
        migration.run()
        self.assertEqual(self.info.config.metadata["imprint_embedding_identity"], config.embedding_identity())
        self.assertEqual([call.kwargs["offset"] for call in self.client.scroll.call_args_list], [None, 2, None, 2])

    def test_conversion_reuses_only_valid_saved_gguf_vectors_even_on_retry(self):
        target = config.embedding_identity()
        saved = base64.b64encode(struct.pack("<2e", 0., 1.)).decode("ascii")
        # An old Mac's upkeep already replaced the GGUF vector with its own.
        client, name = self.collection([
            models.PointStruct(id=i, vector={config.QDRANT_VECTOR_NAME: [1., 0.]}, payload={
                "content": f"memory {i}", "received_identity": identity, "received_vector": encoded})
            for i, (identity, encoded) in enumerate([(target, saved), (target, "damaged"), (self.retired, saved)])
        ])
        with patch.object(client, "update_collection", return_value=False):
            with self.assertRaisesRegex(RuntimeError, "did not save"):
                migration.run()
        self.assertTrue(migration.pending(client.get_collection(name)))
        migration.run()
        kept, damaged, other = client.scroll(name, with_vectors=True)[0]
        self.assertEqual(kept.vector[config.QDRANT_VECTOR_NAME], [0., 1.])
        self.assertEqual(kept.payload, {"content": "memory 0"})
        for point in (damaged, other):
            self.assertEqual(point.vector[config.QDRANT_VECTOR_NAME], [1., 0.])
            self.assertIs(point.payload["vector_provisional"], True)
            self.assertIs(point.payload["vector_from_peer"], True)

    def test_a_stop_just_after_the_identity_switch_leaves_provisional_upkeep_due(self):
        client, name = self.collection([models.PointStruct(
            id=1, vector={config.QDRANT_VECTOR_NAME: [1., 0.]}, payload={"content": "only here"})])
        update = client.update_collection

        def stop_after_update(*args, **kwargs):
            update(*args, **kwargs)
            raise TimeoutError("interrupted")

        with patch.object(client, "update_collection", side_effect=stop_after_update):
            with self.assertRaisesRegex(TimeoutError, "interrupted"):
                migration.run()
        self.assertFalse(migration.pending(client.get_collection(name)))
        migration.run()  # The job already sees the shared identity.
        self.assertEqual(client.count(name, count_filter=vectorstore.provisional_filter()).count, 1)
        self.assertIn(("default", "provisional-vectors"), upkeep.due(fresh=True))

    def test_a_half_done_gguf_to_mlx_reindex_converts_too(self):
        self.info.config.metadata.update(imprint_embedding_identity=f"reindexing:{self.retired}",
                                         imprint_embedding_migration={"offset": 7, "done": 7})
        self.assertTrue(migration.pending(self.info))
        self.client.scroll.return_value = ([models.Record(id=1)], None)
        migration.run()
        self.assertEqual(self.info.config.metadata["imprint_embedding_identity"], config.embedding_identity())
        self.assertIsNone(self.info.config.metadata["imprint_embedding_migration"])

    def test_interrupted_reindex_keeps_gguf_vectors_beyond_the_unconfirmed_batch(self):
        self.info.config.metadata.update(imprint_embedding_identity=f"reindexing:{self.retired}",
                                         imprint_embedding_migration={
                                             "source": config.embedding_identity(), "target": self.retired,
                                             "offset": 33, "done": 32})
        # The old job could have written 33-64 without saving another cursor.
        # 65 is still GGUF. 66 had arrived from an old Mac before the reindex.
        client, name = self.collection([
            models.PointStruct(id=i, vector={config.QDRANT_VECTOR_NAME: [1., 0.] if i <= 64 else [0., 1.]},
                               payload={"content": str(i)}) for i in range(1, 67)])
        client.set_payload(name, {"vector_provisional": True, "vector_identity": self.retired}, [66])
        with patch.object(migration, "PAGE", 20):
            migration.run()
        points = {p.id: p for p in client.scroll(name, limit=100, with_vectors=True)[0]}
        self.assertEqual(points[65].payload, {"content": "65"})
        self.assertEqual(points[65].vector[config.QDRANT_VECTOR_NAME], [0., 1.])
        for i in (32, 33, 64, 66):
            self.assertIs(points[i].payload["vector_provisional"], True)
            self.assertIs(points[i].payload["vector_from_peer"], True)
        for i in (32, 66):
            self.assertEqual(points[i].payload["vector_identity"], self.retired)
        for i in (33, 64):
            self.assertEqual(points[i].payload["vector_identity"], vectorstore.REEMBEDDING)

    def half_reindexed(self, count=70):
        """A GGUF collection whose old reindex to MLX stopped after 32
        confirmed vectors, with points labelled GGUF in every part of it."""
        target = config.embedding_identity()
        self.info.config.metadata.update(imprint_embedding_identity=f"reindexing:{self.retired}",
                                         imprint_embedding_migration={
                                             "source": target, "target": self.retired, "offset": 33, "done": 32})
        client, name = self.collection([
            models.PointStruct(id=i, vector={config.QDRANT_VECTOR_NAME: [1., 0.]}, payload={"content": str(i)})
            for i in range(1, count + 1)])
        client.set_payload(name, {"vector_provisional": True, "vector_identity": target}, [2, 3, 40, 41, 68])
        client.set_payload(name, {"vector_provisional": True, "vector_identity": vectorstore.REEMBEDDING}, [4, 69])
        saved = base64.b64encode(struct.pack("<2e", 0., 1.)).decode("ascii")
        client.set_payload(name, {"received_identity": target, "received_vector": saved}, [3, 41])
        return client, name

    def assert_half_reindexed_converted(self, client, name):
        points = {p.id: p for p in client.scroll(name, limit=100, with_vectors=True)[0]}
        marks = {"vector_provisional": True, "vector_from_peer": True}
        for i in (2, 4):
            self.assertEqual(points[i].payload, {"content": str(i), "vector_identity": self.retired, **marks})
        for i in (40, 69):
            self.assertEqual(points[i].payload, {"content": str(i), "vector_identity": vectorstore.REEMBEDDING, **marks})
        for i, vector in ((3, [0., 1.]), (41, [0., 1.]), (68, [1., 0.])):
            self.assertEqual(points[i].payload, {"content": str(i)})
            self.assertEqual(points[i].vector[config.QDRANT_VECTOR_NAME], vector)
        info = client.get_collection(name)
        self.assertEqual(info.config.metadata["imprint_embedding_identity"], config.embedding_identity())
        self.assertIsNone(info.config.metadata["imprint_embedding_migration"])

    def test_a_label_does_not_vouch_for_a_vector_the_old_reindex_may_have_replaced(self):
        client, name = self.half_reindexed()
        with patch.object(migration, "PAGE", 20):
            migration.run()
        self.assert_half_reindexed_converted(client, name)

    def test_a_stop_at_any_write_of_an_interrupted_conversion_loses_no_restored_vector(self):
        writes = ("update_vectors", "set_payload", "delete_payload", "update_collection")
        for applied in (False, True):
            stops = 0
            while True:
                client, name = self.half_reindexed()
                left = [stops]

                def stopping(write):
                    def call(*args, **kwargs):
                        left[0] -= 1
                        if left[0] == -1:
                            if applied:
                                write(*args, **kwargs)
                            raise TimeoutError("interrupted")
                        return write(*args, **kwargs)
                    return call
                with self.subTest(applied=applied, write=stops), \
                        patch.multiple(client, **{w: stopping(getattr(client, w)) for w in writes}):
                    try:
                        migration.run()
                    except TimeoutError:
                        pass
                if left[0] >= 0:
                    break  # it ended before the stop: every write was tried
                with self.subTest(applied=applied, write=stops):
                    migration.run()
                    self.assert_half_reindexed_converted(client, name)
                stops += 1
            self.assertGreater(stops, 6)

    def test_a_failed_label_cleanup_after_the_switch_is_scheduled_and_finished_by_a_rerun(self):
        target = config.embedding_identity()
        (config.get_data_dir() / "qdrant_storage").mkdir()
        client, name = self.collection([
            models.PointStruct(id=i, vector={config.QDRANT_VECTOR_NAME: [1., 0.]}, payload={"content": str(i), **labels})
            for i, labels in ((1, {"vector_identity": target, "vector_provisional": True}), (2, {}))])
        delete = client.delete_payload

        def fail_last(name, keys, *args, **kwargs):
            if keys == ["vector_identity"]:
                raise TimeoutError("interrupted")
            return delete(name, keys, *args, **kwargs)

        def scheduled():
            with patch.object(queue, "submit") as submit, \
                    patch.object(config, "get_known_workspaces", return_value=["default"]):
                migration.schedule()
            return submit.call_count

        with patch.object(client, "delete_payload", side_effect=fail_last):
            with self.assertRaisesRegex(TimeoutError, "interrupted"):
                migration.run()
        self.assertFalse(migration.pending(client.get_collection(name)))  # open for use
        labelled = models.Filter(must=[models.FieldCondition(
            key="vector_identity", match=models.MatchValue(value=target))])
        self.assertEqual(client.count(name, count_filter=labelled).count, 1)
        provisional = client.retrieve(name, [2])
        self.assertEqual(scheduled(), 1)
        with patch.object(client, "set_payload") as marked:
            migration.run()
        marked.assert_not_called()
        self.assertEqual(client.count(name, count_filter=labelled).count, 0)
        self.assertEqual(client.retrieve(name, [1])[0].payload, {"content": "1"})
        self.assertEqual(client.retrieve(name, [2]), provisional)
        self.assertIs(provisional[0].payload["vector_provisional"], True)
        self.assertEqual(client.get_collection(name).config.metadata["other"], "keep")
        self.assertEqual(scheduled(), 0)

    def test_an_incomplete_or_inconsistent_checkpoint_cannot_exempt_a_vector(self):
        for cursor in ({}, {"offset": 1}):
            with self.subTest(cursor=cursor):
                self.info.config.metadata.update(imprint_embedding_identity=f"reindexing:{self.retired}",
                                                 imprint_embedding_migration={
                                                     "source": config.embedding_identity(), "target": self.retired,
                                                     "done": 0, **cursor})
                client, name = self.collection([
                    models.PointStruct(id=i, vector={config.QDRANT_VECTOR_NAME: [1., 0.]})
                    for i in range(33)])
                migration.run()
                last, = client.retrieve(name, [32])
                self.assertIs(last.payload.get("vector_provisional"), True)
                self.assertEqual(last.payload["vector_identity"], vectorstore.REEMBEDDING)

    def test_gguf_collections_and_custom_checkpoints_are_left_alone(self):
        self.info.config.metadata["imprint_embedding_identity"] = config._embedding_identity(*config._GGUF)
        self.assertFalse(migration.pending(self.info))
        migration.run()  # nothing to do
        self.client.set_payload.assert_not_called()
        self.info.config.metadata["imprint_embedding_identity"] = self.retired
        with patch.object(config, "MODEL_NAME", "custom/model"):
            self.assertFalse(migration.supported())
            self.assertFalse(migration.pending(self.info))

    def test_schedule_enqueues_only_eligible_managed_workspaces(self):
        (config.get_data_dir() / "qdrant_storage").mkdir()
        self.client.get_collections.return_value.collections = [SimpleNamespace(name=config.collection_name("default"))]
        with patch.object(queue, "submit") as submit, patch.object(config, "get_known_workspaces", return_value=["default", "other"]):
            migration.schedule()
            submit.assert_called_once_with(migration.COMMAND, {}, "default")
            submit.reset_mock()
            with patch.object(config, "QDRANT_NO_SPAWN", True):
                migration.schedule()
            submit.assert_not_called()
        argv = queue._build_argv(migration.COMMAND, {}, job_id="a" * 32)
        self.assertEqual(argv[1:4], ["-P", "-m", "imprint.embedding_migration"])

    def test_read_only_embedding_does_not_download_the_mlx_checkpoint(self):
        from imprint import embeddings

        with patch.object(mlx_runtime, "snapshot") as download, patch.object(embeddings, "_model", None):
            with self.assertRaises(embeddings.ModelNotDownloaded):
                embeddings.embed_query("look up a memory")
            download.assert_not_called()


class EndTokenTests(unittest.TestCase):
    class Tokenizer:
        """Qwen3-Embedding's: <|endoftext|> after every input, while the chat
        template's <|im_end|> is what mlx_lm calls eos."""
        eos_token_id = 151645

        def __init__(self, appended):
            self.appended = appended

        def encode(self, text, add_special_tokens):
            return [ord(c) for c in text] + (self.appended if add_special_tokens else [])

    def test_the_vector_is_read_at_the_token_the_tokenizer_appends(self):
        self.assertEqual(mlx_runtime.end_token(self.Tokenizer([151643])), 151643)

    def test_a_tokenizer_that_appends_no_single_token_is_refused(self):
        for appended in ([], [151643, 151643]):
            with self.subTest(appended=appended), self.assertRaisesRegex(ValueError, "one end token"):
                mlx_runtime.end_token(self.Tokenizer(appended))

    @unittest.skipUnless(mlx_runtime.enabled(), "MLX runs on Apple Silicon")
    def test_embed_reads_each_row_at_its_end_token_not_its_padding(self):
        import mlx.core as mx
        import numpy as np

        class Backbone:
            def __call__(self, batch):
                # Each position's hidden state is its token, so the pooled
                # vector shows which token was read.
                return mx.broadcast_to(batch[:, :, None].astype(mx.float32), (*batch.shape, 2))

        model = mlx_runtime.EmbeddingModel.__new__(mlx_runtime.EmbeddingModel)
        model.tokenizer, model.backbone, model.device = self.Tokenizer([151643]), Backbone(), mx.cpu
        model.end = mlx_runtime.end_token(model.tokenizer)
        # Padding with another id than the end token: a read at a padded
        # position of the shorter row would show it.
        model.pad = 0
        pooled = model.embed(["a", "abc"])
        np.testing.assert_array_equal(pooled, [[151643, 151643], [151643, 151643]])


if __name__ == "__main__":
    unittest.main()
