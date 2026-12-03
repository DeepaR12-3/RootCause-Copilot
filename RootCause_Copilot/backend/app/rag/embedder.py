"""MiniLM sentence embeddings on ONNX Runtime, without PyTorch."""
import threading

import numpy as np

from app.core.config import get_settings

DIMENSION = 384
MAX_TOKENS = 256


class Embedder:
    def __init__(self, model_dir) -> None:
        import onnxruntime
        from tokenizers import Tokenizer

        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = 2
        options.enable_cpu_mem_arena = False  # Lower memory use, at a small speed cost.
        self.session = onnxruntime.InferenceSession(
            str(model_dir / "model.onnx"), options, providers=["CPUExecutionProvider"]
        )
        self.tokenizer = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=MAX_TOKENS)
        self.tokenizer.enable_padding()

    def embed(self, texts: list[str]) -> np.ndarray:
        """Return one L2-normalised vector per text, so inner product equals cosine similarity."""
        result = []
        for start in range(0, len(texts), 16):
            encodings = self.tokenizer.encode_batch(texts[start:start + 16])
            ids = np.array([e.ids for e in encodings], dtype=np.int64)
            mask = np.array([e.attention_mask for e in encodings], dtype=np.int64)
            types = np.array([e.type_ids for e in encodings], dtype=np.int64)
            tokens = self.session.run(None, {"input_ids": ids, "attention_mask": mask, "token_type_ids": types})[0]
            weights = mask[..., None].astype(np.float32)
            pooled = (tokens * weights).sum(axis=1) / np.clip(weights.sum(axis=1), 1e-9, None)
            result.append(pooled / np.clip(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-9, None))
        return np.vstack(result).astype(np.float32) if result else np.zeros((0, DIMENSION), dtype=np.float32)


_lock = threading.Lock()
_instance: Embedder | None = None


def get_embedder() -> Embedder:
    """Loaded on first use, so Monitor mode doesn't pay for it until RAG is needed."""
    global _instance
    with _lock:
        if _instance is None:
            settings = get_settings()
            _instance = Embedder(settings.resolve_path(settings.embedding_model_dir))
        return _instance
