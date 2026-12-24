"""Take a collection of the retired Apple Silicon vectors to the shared profile.

Releases before the end-token fix read each MLX vector at ``<|im_end|>``
instead of the ``<|endoftext|>`` Qwen3-Embedding was trained on
(``config._MLX``). Read there, MLX gives the GGUF's vectors, so a Mac now has
the GGUF's identity. Conversion keeps identifiable GGUF vectors, including
copies saved by upkeep and the untouched tail of an interrupted reindex.
Retired and uncertain vectors are provisional and requested from a paired
device (``vector_from_peer``). The next sync brings each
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
_OLD_BATCH = 32  # the GGUF to MLX job checkpointed after each batch of 32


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


def _labels_left(metadata: dict) -> bool:
    """Whether a conversion took the shared identity but has not yet removed
    the labels that repeat it. The collection is in use meanwhile."""
    checkpoint = metadata.get(_CHECKPOINT)
    return (metadata.get(_IDENTITY) == config.embedding_identity()
            and isinstance(checkpoint, dict) and checkpoint.get("labels_left") is True)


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
        if name not in collections:
            continue
        info = client.get_collection(name)
        if pending(info) or _labels_left(info.config.metadata or {}):
            queue.submit(COMMAND, {}, workspace)


def _completed(result, what: str) -> None:
    from qdrant_client import models as qm

    if result.status != qm.UpdateStatus.COMPLETED:
        raise RuntimeError(f"Qdrant did not finish {what}: {result.status}")


def _reindexed_count(checkpoint, target: str, total: int) -> int | None:
    """The prefix the old GGUF to MLX job acknowledged, if known."""
    if (not isinstance(checkpoint, dict) or checkpoint.get("source") != target
            or checkpoint.get("target") != config.retired_mlx_identity() or "offset" not in checkpoint):
        return None
    done = checkpoint.get("done")
    return done if type(done) is int and 0 <= done <= total else None


def _save_metadata(client, name: str, metadata: dict) -> None:
    if not client.update_collection(name, metadata=metadata):
        raise RuntimeError(f"Qdrant did not save the embedding profile of {name}")


def _remove_labels(client, name: str, metadata: dict, shared) -> None:
    """The last step: ``vector_identity`` labels that repeat the collection's own identity."""
    from qdrant_client import models as qm

    _completed(client.delete_payload(name, ["vector_identity"], qm.Filter(must=[shared]),
                                     wait=True, ordering=qm.WriteOrdering.STRONG),
               f"clearing redundant vector identities in {name}")
    metadata[_CHECKPOINT] = None
    _save_metadata(client, name, metadata)


def _convert_page(client, name: str, points: list, target: str, start: int, confirmed: int | None,
                  trust_labels: bool) -> int:
    """Keep known GGUF vectors and mark the rest for sync or upkeep."""
    from qdrant_client import models as qm
    from . import vectorstore

    retired = config.retired_mlx_identity()
    saved = []
    replace = {retired: [], vectorstore.REEMBEDDING: []}
    for index, point in enumerate(points, start):
        payload = point.payload or {}
        identity = payload.get("vector_identity")
        # The old job could replace the vector and leave any earlier label,
        # including a provisional GGUF identity or an upkeep marker.
        if not trust_labels and (confirmed is None or index < confirmed + _OLD_BATCH):
            identity = None
        if identity == target:
            continue
        # An old Mac may already have saved the GGUF copy (ADR 0439).
        if payload.get("received_identity") == target:
            vector = vectorstore.received_vector(payload.get("received_vector"))
            if vector and any(vector):
                saved.append(qm.PointVectors(id=point.id, vector={config.QDRANT_VECTOR_NAME: vector}))
                continue
        # The old job could stop after writing the next batch but before
        # saving its cursor. Never forward that batch as either runtime's.
        if (confirmed is None or confirmed <= index < confirmed + _OLD_BATCH
                or identity == vectorstore.REEMBEDDING):
            replace[vectorstore.REEMBEDDING].append(point.id)
        elif index < confirmed or identity:
            replace[retired].append(point.id)
        # Beyond that batch an unlabelled dense vector is still GGUF.
    if saved:
        # The collection is gated. Until the label is written a retry
        # still has the saved copy and can repeat the vector write.
        _completed(client.update_vectors(name, saved, wait=True, ordering=qm.WriteOrdering.STRONG),
                   f"restoring saved vectors in {name}")
        _completed(client.set_payload(name, {"vector_identity": target}, [point.id for point in saved],
                                      wait=True, ordering=qm.WriteOrdering.STRONG),
                   f"labelling restored vectors in {name}")
    for identity, ids in replace.items():
        if ids:
            marks = {"vector_provisional": True, "vector_identity": identity, "vector_from_peer": True}
            _completed(client.set_payload(name, marks, ids, wait=True, ordering=qm.WriteOrdering.STRONG),
                       f"marking vectors in {name}")
    return sum(len(ids) for ids in replace.values())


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
    # Vectors received from a GGUF device are this device's own kind now.
    shared = qm.FieldCondition(key="vector_identity", match=qm.MatchValue(value=target))
    if metadata.get(_IDENTITY) == target:
        if _labels_left(metadata):
            _remove_labels(client, name, metadata, shared)
        return
    if not pending(info):
        raise ValueError(f"{name} has a different embedding profile. This job only converts the retired MLX vectors.")
    total = client.count(name, exact=True).count
    interrupted = metadata[_IDENTITY] == f"reindexing:{config.retired_mlx_identity()}"
    checkpoint = metadata.get(_CHECKPOINT)
    confirmed = _reindexed_count(checkpoint, target, total) if interrupted else total
    # Once every vector was checked, a GGUF label is this job's own word for it.
    trust_labels = not interrupted or (isinstance(checkpoint, dict) and checkpoint.get("checked") is True)
    # The old cursor counts every point, including any already labelled GGUF.
    selector = None if interrupted else qm.Filter(must_not=[shared])
    done = marked = 0
    offset = None
    with progress.Task(COMMAND, phase="marking", unit="memories", total=total) as task:
        # A retry scans from the start under the old collection identity.
        while True:
            points, offset = client.scroll(name, scroll_filter=selector, offset=offset, limit=PAGE,
                                           with_payload=["vector_identity", *vectorstore.RECEIVED_FIELDS],
                                           with_vectors=False)
            if interrupted and confirmed is not None and done <= confirmed < done + len(points):
                expected = points[confirmed - done].id if confirmed else None
                if checkpoint["offset"] != expected:
                    confirmed = None  # The cursor no longer agrees with the count.
            marked += _convert_page(client, name, points, target, done, confirmed, trust_labels)
            done += len(points)
            task.update(done, stored=marked)
            if offset is None:
                break
        if not trust_labels:
            # The next write drops the saved copies: from here a retry must
            # trust the labels of the vectors restored from them.
            metadata[_CHECKPOINT] = {**(checkpoint if isinstance(checkpoint, dict) else {}), "checked": True}
            _save_metadata(client, name, metadata)
        # Keep the target label until the switch succeeds. Without it a
        # retry would mark these GGUF vectors as retired.
        clear = [key for key in vectorstore.PROVISIONAL_FIELDS if key != "vector_identity"]
        _completed(client.delete_payload(name, clear, qm.Filter(must=[shared]),
                                         wait=True, ordering=qm.WriteOrdering.STRONG),
                   f"clearing markers of received vectors in {name}")
        # After the switch a retry only removes the labels left. Signal upkeep
        # first, while the queue lock still keeps it from this collection.
        upkeep.received_provisional(config.get_active_workspace())
        metadata[_IDENTITY] = target
        metadata[_CHECKPOINT] = {"labels_left": True}  # schedule() brings a run back for them
        _save_metadata(client, name, metadata)
        _remove_labels(client, name, metadata, shared)
        task.finish(f"Marked {marked} memories in {name} to take their vectors from a paired device, "
                    "or from upkeep here")


if __name__ == "__main__":
    from . import queue_lock

    descriptor = queue_lock.acquire(COMMAND, sys.argv[1], block=True)
    try:
        run()
    finally:
        queue_lock.release(descriptor)
