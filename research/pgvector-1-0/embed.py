"""Embed paragraphs and questions once, with Chroma's default model (all-MiniLM-L6-v2, ONNX). Stops and resumes.
usage: python embed.py CORPUS OUT [SHARD SHARDS]     then once more with no shard to join them"""
import json, sys
from pathlib import Path
import numpy as np

corpus, out = Path(sys.argv[1]), Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True)
STEP = 256
texts = {n: [json.loads(l)[k] for l in open(corpus / f"{n}.jsonl", encoding="utf-8")] for n, k in (("questions", "question"), ("docs", "text"))}
jobs = [(n, s) for n in texts for s in range(0, len(texts[n]), STEP)]
if len(sys.argv) > 3:
    from chromadb.utils.embedding_functions import DefaultEmbeddingFunction
    ef, shard, shards = DefaultEmbeddingFunction(), int(sys.argv[3]), int(sys.argv[4])
    for n, s in jobs[shard::shards]:
        f = out / f"part-{n}-{s}.npy"
        if not f.exists(): np.save(f, np.array(ef(texts[n][s:s + STEP]), dtype=np.float32)); print(f.name, flush=True)
else:
    for n in texts:
        e = np.concatenate([np.load(out / f"part-{n}-{s}.npy") for m, s in jobs if m == n])
        assert len(e) == len(texts[n]); np.save(out / f"{n}.npy", e); print(n, e.shape)
