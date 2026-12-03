"""Score saved experiment JSON lines. Citations are judged against the cause they were cited for.

Three things are kept apart:
  validity    the ID is a section retrieved for this analysis
  relevance   the section's guide is the hand-labelled guide for the cited cause (precision)
  recall      where the right guide was retrieved, the model cited it

"checked" applies the production-style check: cause description vs section similarity >= THRESHOLD.
The labels are used only for scoring, never by the check.
"""
import json
import sys
from pathlib import Path

ROOT = Path(r"D:\New\Projects\RootCause Copilot")
sys.path.insert(0, str(ROOT / "backend"))

from app.diagnosis.taxonomy import CAUSES  # noqa: E402
from app.llm.prompts import CAUSE_SIGNS  # noqa: E402
from app.rag.embedder import get_embedder  # noqa: E402
from app.services.evaluation import _is_relevant_document  # noqa: E402

THRESHOLD = 0.45
HERE = Path(__file__).parent
embedder = get_embedder()
cache = {}


def fit(cause, doc):
    key = (cause, doc["chunk_id"])
    if key not in cache:
        vectors = embedder.embed([f"{CAUSES[cause]}. {CAUSE_SIGNS[cause]}", f"{doc['title']}. {doc['heading'] or ''}. {doc['text']}"])
        cache[key] = float(vectors[0] @ vectors[1])
    return cache[key]


def claims(row, variant):
    """(cause, cited ID) pairs the model made. Failed calls make none."""
    if not row.get("ok"):
        return []
    data = row["data"]
    if variant == "v3":
        # The validator keeps only the first hypothesis for each cause.
        first = {}
        for h in data.get("hypotheses", []):
            if isinstance(h, dict):
                first.setdefault(h.get("cause"), h)
        return [(cause, d) for cause, h in first.items() for d in dict.fromkeys(h.get("documents") or [])]
    if variant == "list":
        return [(row["top_cause"], d) for d in dict.fromkeys(data.get("documents") or [])]
    return [(row["top_cause"], d) for d, value in (data.get("sections") or {}).items() if value is True]


def score(rows, variant, checked):
    out = dict(calls=len(rows), failed=sum(not r.get("ok") for r in rows), cited=0, valid=0, relevant=0, analyses_citing=0, right_available=0, right_cited=0, gave_up=0)
    positions = {}
    for row in rows:
        made = claims(row, variant)
        if checked:
            made = [(c, d) for c, d in made if d in row["documents"] and c in CAUSES and fit(c, row["documents"][d]) >= THRESHOLD]
        available = [key for key, doc in row["documents"].items() if _is_relevant_document(row["top_cause"], doc["source"])]
        out["right_available"] += int(bool(available))
        hit = False
        for cause, key in made:
            out["cited"] += 1
            positions[key] = positions.get(key, 0) + 1
            if key in row["documents"]:
                out["valid"] += 1
                good = _is_relevant_document(cause, row["documents"][key]["source"])
                out["relevant"] += int(good)
                hit = hit or (cause == row["top_cause"] and good)
        out["right_cited"] += int(bool(available) and hit)
        out["analyses_citing"] += int(bool(made))
        out["gave_up"] += int(bool(row.get("ok")) and not made)
    out["positions"] = dict(sorted(positions.items()))
    return out


def baseline(rows, top_only):
    """No model at all: pick by the same cause-vs-section similarity."""
    out = dict(calls=len(rows), failed=0, cited=0, valid=0, relevant=0, analyses_citing=0, right_available=0, right_cited=0, gave_up=0, positions={})
    for row in rows:
        scored = sorted(((fit(row["top_cause"], doc), key) for key, doc in row["documents"].items()), reverse=True)
        chosen = [key for value, key in scored if value >= THRESHOLD][: 1 if top_only else None]
        available = [key for key, doc in row["documents"].items() if _is_relevant_document(row["top_cause"], doc["source"])]
        out["right_available"] += int(bool(available))
        good = [key for key in chosen if _is_relevant_document(row["top_cause"], row["documents"][key]["source"])]
        out.update(cited=out["cited"] + len(chosen), valid=out["valid"] + len(chosen), relevant=out["relevant"] + len(good), analyses_citing=out["analyses_citing"] + int(bool(chosen)), right_cited=out["right_cited"] + int(bool(good)), gave_up=out["gave_up"] + int(not chosen))
    return out


def line(label, s):
    rate = f"{s['relevant'] / s['cited']:.0%}" if s["cited"] else "n/a"
    recall = f"{s['right_cited']}/{s['right_available']}"
    print(f"{label:34} failed={s['failed']} citing={s['analyses_citing']}/{s['calls']} cited={s['cited']:2} valid={s['valid']:2} relevance={s['relevant']}/{s['cited']} ({rate}) right_cited={recall} none_cited={s['gave_up']} {s.get('positions', '')}")


results = {}
for path in sorted(HERE.glob("exp_*.jsonl")):
    rows = [json.loads(text) for text in path.read_text(encoding="utf-8").splitlines()]
    variant = path.stem.split("_")[1]
    name = path.stem[4:]
    line(name + " raw", score(rows, variant, False))
    line(name + " checked", score(rows, variant, True))
    results[name] = {"raw": score(rows, variant, False), "checked": score(rows, variant, True)}
    if "reversed" not in name:
        line(name.split("_")[1] + " no-model best section", baseline(rows, True))
        line(name.split("_")[1] + " no-model all above", baseline(rows, False))
        results[f"baseline_{name.split('_')[1]}"] = {"top": baseline(rows, True), "all": baseline(rows, False)}
    if "-v" in sys.argv:
        for row in rows:
            print(" ", row["scenario"], row["top_cause"], {k: f"{d['title'][:22]}>{d['heading'][:14]} {fit(row['top_cause'], d):.2f}" for k, d in row["documents"].items()}, "cited", [k for _, k in claims(row, variant)], row.get("error", "")[:60])
(HERE / "scores.json").write_text(json.dumps(results, indent=1), encoding="utf-8")
