"""Monkeypatches for upstream llama-cpp-python bugs.

Import once after `import llama_cpp`; `apply()` is idempotent.
"""

from __future__ import annotations


_PATCHED = False


def apply() -> None:
    """Patch LlamaModel.close so a partially-initialized model doesn't spew
    ``AttributeError: 'LlamaModel' object has no attribute 'sampler'`` during
    garbage collection. Upstream close() touches ``self.sampler`` before
    __init__ sets it; when llama_model_load_from_file returns null the init
    raises and __del__ then drowns the real error in tracebacks.
    """
    global _PATCHED
    if _PATCHED:
        return

    try:
        from llama_cpp import _internals  # type: ignore
    except Exception:
        return

    model_cls = getattr(_internals, "LlamaModel", None)
    if model_cls is None:
        return

    orig_close = model_cls.close

    def _safe_close(self):
        if not hasattr(self, "_exit_stack"):
            return
        try:
            orig_close(self)
        except AttributeError:
            pass

    model_cls.close = _safe_close
    _PATCHED = True


def check_family(family: str) -> None:
    """Say so before a download when the installed llama.cpp is too old for the
    embedding model: Windows without a GPU runs 0.3.36, and EmbeddingGemma 2
    needs 0.3.37 (ADR 0658)."""
    if family != "embeddinggemma2":
        return
    from llama_cpp import __version__ as version

    if tuple(map(int, version.split(".")[:3])) < (0, 3, 37):
        raise RuntimeError(
            f"EmbeddingGemma 2 cannot run here: it needs llama-cpp-python 0.3.37, and this device has {version}, "
            "the build for Windows without a GPU. Go back to the default model with: istaryo config reset model.name")


def read_whole_vectors(model) -> None:
    """Make ``model.embed`` read vectors at the width the model gives them.

    The binding reads as many numbers as the model's hidden size. EmbeddingGemma 2
    has a hidden size of 512 and projects to 768, so the last third was dropped
    without an error (llama-cpp-python 0.3.38).
    """
    from llama_cpp import llama_model_n_embd_out

    width = llama_model_n_embd_out(model.model)
    if width != model.n_embd():
        model.n_embd = lambda: width
