"""Take a collection of the retired Apple Silicon vectors to the shared profile.

Releases before the end-token fix read each MLX vector at ``<|im_end|>``
instead of the ``<|endoftext|>`` Qwen3-Embedding was trained on
(``config._MLX``). Read there, MLX gives the GGUF's vectors, so a Mac now has
the GGUF's identity. A collection the retired MLX vectors fill, or that the
GGUF to MLX reindex left half done, changes identity in place: each vector not
already the GGUF's is marked provisional as the retired identity's and as one
to ask a paired device for (``vector_from_peer``). The next sync brings each
memory the paired device holds with its vector (``sync_delta.manifest``,
``vectorstore.store_batch_precomputed``); upkeep re-embeds the others here.
Search keeps working on the old vectors meanwhile.
"""
from __future__ import annotations

import sys

from . import config, mlx_runtime

COMMAND = "reindex-embeddings"
_IDENTITY = "imprint_embedding_identity"
_CHECKPOINT = "imprint_embedding_migration"
PAGE = 1000  # points marked per Qdrant write


def supported() -> bool:
    return (mlx_runtime.enabled()
            and (config.MODEL_NAME, config.MODEL_REVISION, config.MODEL_FILE) == (*mlx_runtime.EMBEDDING, "")
            and config.POOLING in ("auto", "last")
            and not config.QDRANT_NO_SPAWN and config.QDRANT_HOST in ("localhost", "127.0.0.1", "::1"))


def pending(info) -> bool:
    """Whether the collection holds the retired MLX vectors."""
    metadata = info.config.metadata or {}
    vectors = info.config.params.vectors
    dense = vectors.get(config.QDRANT_VECTOR_NAME) if isinstance(vectors, dict) else None
    retired = config.retired_mlx_identity()
    return (supported() and dense is not None and dense.size == config.EMBEDDING_DIM
            and metadata.get(_IDENTITY) in (retired, f"reindexing:{retired}"))


def schedule() -> None:
    if not supported():
        return
    from . import qdrant_runner, queue, vectorstore

    if not qdrant_runner._storage_dir().is_dir():
        return
    client = vectorstore._get_client()
    collections = {item.name for item in client.get_collections().collections}
    for workspace in config.get_known_workspaces():
        name = config.collection_name(workspace)
        if name in collections and pending(client.get_collection(name)):
            queue.submit(COMMAND, {}, workspace)


def _completed(result, what: str) -> None:
    from qdrant_client import models as qm

    if result.status != qm.UpdateStatus.COMPLETED:
        raise RuntimeError(f"Qdrant did not finish {what}: {result.status}")


def run() -> None:
    from qdrant_client import models as qm
    from . import progress, upkeep, vectorstore

    if not supported():
        raise ValueError("This job converts the retired Apple Silicon MLX vectors of the default Qwen profile")
    client = vectorstore._get_client()
    name = config.collection_name()
    info = client.get_collection(name)
    metadata = dict(info.config.metadata or {})
    target = config.embedding_identity()
    if metadata.get(_IDENTITY) == target:
        return
    if not pending(info):
        raise ValueError(f"{name} has a different embedding profile. This job only converts the retired MLX vectors.")
    # Vectors received from a GGUF device are this device's own kind now.
    shared = qm.FieldCondition(key="vector_identity", match=qm.MatchValue(value=target))
    marks = {"vector_provisional": True, "vector_identity": config.retired_mlx_identity(), "vector_from_peer": True}
    total = client.count(name, exact=True).count
    done = 0
    offset = None
    with progress.Task(COMMAND, phase="marking", unit="memories", total=total) as task:
        # Marked points still match, so the cursor moves on; a stop leaves
        # the identity as it was and the next run marks every page again.
        while True:
            points, offset = client.scroll(name, scroll_filter=qm.Filter(must_not=[shared]), offset=offset,
                                           limit=PAGE, with_payload=False, with_vectors=False)
            if points:
                _completed(client.set_payload(name, marks, [point.id for point in points], wait=True,
                                              ordering=qm.WriteOrdering.STRONG), f"marking vectors in {name}")
                done += len(points)
                task.update(done, stored=done)
            if offset is None:
                break
        _completed(client.delete_payload(name, vectorstore.PROVISIONAL_MARKERS, qm.Filter(must=[shared]),
                                         wait=True, ordering=qm.WriteOrdering.STRONG),
                   f"clearing markers of received vectors in {name}")
        metadata[_IDENTITY] = target
        metadata[_CHECKPOINT] = None
        if not client.update_collection(name, metadata=metadata):
            raise RuntimeError(f"Qdrant did not save the embedding profile of {name}")
        upkeep.received_provisional(config.get_active_workspace())
        task.finish(f"Marked {done} memories in {name} to take their vectors from a paired device, "
                    "or from upkeep here")


if __name__ == "__main__":
    from . import queue_lock

    descriptor = queue_lock.acquire(COMMAND, sys.argv[1], block=True)
    try:
        run()
    finally:
        queue_lock.release(descriptor)
