"""Versioned defaults and encoding contracts. No inference dependencies."""

# Qwen's own GGUF of Qwen3-Embedding-0.6B. Q8_0 matches the full-precision
# model (mean cosine 0.9994 on real chunks) where the int8 ONNX export it
# replaced did not (0.84; ADR 0086).
EMBEDDING_REPO = "Qwen/Qwen3-Embedding-0.6B-GGUF"
EMBEDDING_REVISION = "370f27d7550e0def9b39c1f16d3fbaa13aa67728"
EMBEDDING_FILE = "Qwen3-Embedding-0.6B-Q8_0.gguf"
EMBEDDING_DIM = 1024
EMBEDDING_SHA256 = "06507c7b42688469c4e7298b0a1e16deff06caf291cf0a5b278c308249c3e439"
QUERY_INSTRUCTION = "Retrieve relevant source code, documentation, and engineering decisions for the query"
# EmbeddingGemma 2, opt-in through model.name (ADR 0636): the text part alone,
# without the image and sound encoders the repository keeps in files of their own.
GEMMA2_REPO = "ggml-org/embeddinggemma-2-GGUF"
GEMMA2_REVISION = "6ea3e3a309d12a4779cfda98b8c19800d2d5da71"
GEMMA2_FILE = "embeddinggemma-2-Q8_0.gguf"
GEMMA2_SHA256 = "2188ac1deca4b77dffefd603c2776a9d76d9d74ec01841392982ebb840b09135"
# The task its queries name, and what goes before a document that has no title,
# in the words of the model card.
GEMMA2_TASK = "search result"
GEMMA2_DOCUMENT_PREFIX = "title: none | text: "
HELPER_REPO = "unsloth/Qwen3.5-4B-GGUF"
HELPER_FILE = "Qwen3.5-4B-Q4_K_M.gguf"
HELPER_REVISION = "e87f176479d0855a907a41277aca2f8ee7a09523"
HELPER_SHA256 = "00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4"
# The larger local chat model, opt-in through chat.local_model (ADR 0153):
# Qwen3.5-35B-A3B, a mixture of experts with about 3B of its 35B parameters
# active per token. Same quantization as the helper; 22.0 GB, so it is
# offered only on machines with enough memory.
CHAT_MOE_REPO = "unsloth/Qwen3.5-35B-A3B-GGUF"
CHAT_MOE_FILE = "Qwen3.5-35B-A3B-Q4_K_M.gguf"
CHAT_MOE_REVISION = "bc014a17be43adabd7066b7a86075ff935c6a4e2"
CHAT_MOE_SHA256 = "3b46d1066bc91cc2d613e3bc22ce691dd77e6f0d33c9060690d24ce6de494375"
CHAT_MOE_BYTES = 22_016_023_168
# Total memory below which the dashboard offers the MoE as unavailable: its
# weights, the context, the embedding model and the rest of the system.
CHAT_MOE_MIN_MEMORY = 30 * 1024 ** 3

# Files Imprint downloads at a fixed revision and verifies by checksum.
PINNED = {
    (HELPER_REPO, HELPER_FILE): (HELPER_REVISION, HELPER_SHA256),
    (CHAT_MOE_REPO, CHAT_MOE_FILE): (CHAT_MOE_REVISION, CHAT_MOE_SHA256),
}


def pinned(repo: str, filename: str) -> tuple[str, str] | None:
    """(revision, sha256) of a file Imprint pins, else None."""
    return PINNED.get((repo, filename))
# OpenAI Privacy Filter (Apache-2.0), opt-in secret redaction (ADR 0060).
# The q4 ONNX export (float32 activations, 4-bit weights): as fast as q4f16
# on the CPU, and its labels on CUDA match the CPU's. The q4f16 export's
# mixture-of-experts layers run on CUDA but returned wrong labels on an RTX
# 5070 Ti (ADR 0122).
PRIVACY_FILTER_REPO = "openai/privacy-filter"
PRIVACY_FILTER_REVISION = "7ffa9a043d54d1be65afb281eddf0ffbe629385b"
PRIVACY_FILTER_FILE = "onnx/model_q4.onnx"
PRIVACY_FILTER_SHA256 = {
    PRIVACY_FILTER_FILE: "8f7dee8b46d096f052b359375dfba5d983cc4d18c44a783bf548615c472f8dea",
    PRIVACY_FILTER_FILE + "_data": "f30998e28c71c5374cc7e8b7de8f0f83e981592c0c2d652d2ad4928454dbb496",
    "tokenizer.json": "0614fe83cadab421296e664e1f48f4261fa8fef6e03e63bb75c20f38e37d07d3",
}
# The filter a synced record says its sender applied (ADR 0122): a receiver
# with the same identity does not run it again. Whatever changes the spans
# the filter produces (the model file, its revision, the kept categories,
# the decoder) must change this string; the execution provider does not.
PRIVACY_FILTER_IDENTITY = (f"{PRIVACY_FILTER_REPO}@{PRIVACY_FILTER_REVISION}/{PRIVACY_FILTER_FILE}"
                           ";secret,account_number;viterbi-0")


def pinned_embedding(repo: str) -> tuple[str, str, str] | None:
    """(revision, file, sha256) of an embedding model Istaryo pins, else None."""
    return {EMBEDDING_REPO: (EMBEDDING_REVISION, EMBEDDING_FILE, EMBEDDING_SHA256),
            GEMMA2_REPO: (GEMMA2_REVISION, GEMMA2_FILE, GEMMA2_SHA256)}.get(repo)


# The dimension of a family that has one of its own.
FAMILY_DIM = {"embeddinggemma": 768, "embeddinggemma2": 768}
# Families trained so that a vector may be cut short, and the shortest cut.
MATRYOSHKA = {"qwen3": 32, "embeddinggemma2": 128}


def query_text(family: str, instruction: str, query: str) -> str:
    """A query as the model family wants it, with ``model.query_instruction``."""
    if not instruction:
        return query
    if family == "embeddinggemma2":
        return f"task: {instruction} | query: {query}"
    return f"Instruct: {instruction}\nQuery: {query}"


def family(repo: str) -> str:
    name = repo.lower()
    if "qwen3-embedding" in name:
        return "qwen3"
    if "embeddinggemma-2" in name:
        return "embeddinggemma2"
    if "embeddinggemma" in name:
        return "embeddinggemma"
    if "bge-m3" in name:
        return "bge-m3"
    return "custom"
