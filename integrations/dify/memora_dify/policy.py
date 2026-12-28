# SPDX-License-Identifier: Apache-2.0
"""Fail-closed release decision over two paired, labeled retrieval captures."""
from __future__ import annotations
import json
from .ranked import compare

MAX_BYTES = 512 * 1024
MAX_ROWS = 1000
MAX_IDS = 100
FIELDS = {"id", "relevant", "forbidden", "retrieved", "abstain"}
UNKNOWN_SOURCE = "The candidate has results with no source ID. See null_positions in findings, and check the exporter."
UNCONFIRMED = "A null in the candidate top-k could be the lost source, so these losses are not confirmed. recall_after counts them as lost."

def _partly_confirmed(case_id, lost, nulls):
    """More losses than nulls: some are real, but the capture can't say which."""
    real = len(lost) - nulls
    which = "either one" if len(lost) == 2 else "any one of them" if nulls == 1 else f"any {nulls} of them"
    return {"id": case_id, "lost": lost, "at_least": real,
            "note": f"At least {real} of these {len(lost)} sources {'is' if real == 1 else 'are'} missing. "
                    f"The {'null' if nulls == 1 else f'{nulls} nulls'} could account for {which}."}

class InvalidInput(ValueError):
    pass

def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise InvalidInput("Duplicate JSON field.")
        result[key] = value
    return result

def reject_constant(_):
    raise InvalidInput("Invalid JSON constant.")

def _id(value):
    if type(value) is not str or not value.strip() or len(value) > 256:
        raise InvalidInput("IDs must be nonempty text up to 256 characters.")
    return value

def _ids(value, gaps=False):
    if type(value) is not list or len(value) > MAX_IDS:
        raise InvalidInput("Source IDs must be bounded arrays.")
    return [None if gaps and item is None else _id(item) for item in value]

def _parse(value):
    if type(value) is not str:
        raise InvalidInput("Captures must be JSON text.")
    if len(value) > MAX_BYTES or len(value.encode("utf8")) > MAX_BYTES:
        raise InvalidInput("Capture exceeds 512 KiB.")
    try:
        data = json.loads(value, object_pairs_hook=_pairs, parse_constant=reject_constant)
    except (ValueError, RecursionError, UnicodeError) as error:
        if isinstance(error, InvalidInput):
            raise
        raise InvalidInput("Invalid capture JSON.") from None
    if type(data) is not list or not 1 <= len(data) <= MAX_ROWS:
        raise InvalidInput("A capture must contain 1–1000 rows.")
    result = {}
    for row in data:
        if type(row) is not dict or row.keys() != FIELDS:
            raise InvalidInput("Every row must have id, relevant, forbidden, retrieved, abstain.")
        key = _id(row["id"])
        if key in result:
            raise InvalidInput("Duplicate question ID.")
        relevant = _ids(row["relevant"])
        forbidden = _ids(row["forbidden"])
        retrieved = _ids(row["retrieved"], gaps=True)
        abstain = row["abstain"]
        if type(abstain) is not bool or (abstain and relevant) or (not abstain and not relevant):
            raise InvalidInput("Every row must have required sources or explicit abstention.")
        if len(set(relevant)) != len(relevant) or len(set(forbidden)) != len(forbidden):
            raise InvalidInput("Duplicate policy labels.")
        if set(relevant) & set(forbidden):
            raise InvalidInput("Required and forbidden sources overlap.")
        result[key] = (sorted(relevant), retrieved, abstain, sorted(forbidden))
    return result

def _compare(before_json, after_json, k, require_known_sources):
    if type(k) not in (int, float) or not 1 <= k <= MAX_IDS or k != int(k):
        raise InvalidInput("k must be an integer from 1 to 100.")
    if type(require_known_sources) is not bool:
        raise InvalidInput("require_known_sources must be a boolean.")
    k = int(k)
    before, after = _parse(before_json), _parse(after_json)
    if before.keys() != after.keys():
        raise InvalidInput("The two captures must contain the same question IDs.")
    for key, (want, _, abstain, forbidden) in before.items():
        if (want, abstain, forbidden) != (after[key][0], after[key][2], after[key][3]):
            raise InvalidInput("Policy labels changed between captures.")
    # The upstream comparator tracks paired losses and recovery. The policy below
    # independently enforces absolute candidate requirements, not average recall.
    pairs = [
        {key: (want, ranked, abstain, None) for key, (want, ranked, abstain, _) in snap.items()}
        for snap in (before, after)
    ]
    comparison = compare(*pairs, k)
    findings = []
    # BLOCK needs something seen to be wrong. A null only says evidence is missing.
    confirmed = False
    for key, (want, retrieved, abstain, forbidden) in after.items():
        top_k = retrieved[:k]
        seen = {source for source in top_k if source is not None}
        null_positions = []
        if require_known_sources:
            null_positions = [i for i, source in enumerate(top_k, 1) if source is None]
        missing = sorted(set(want) - seen)
        stale = sorted(set(forbidden) & seen)
        unexpected = abstain and bool(seen)
        if missing or stale or unexpected or null_positions:
            finding = {
                "id": key,
                "missing": missing,
                "forbidden_retrieved": stale,
                "unexpected_retrieval": unexpected,
            }
            if null_positions:
                finding["null_positions"] = null_positions
            # Each null could be hiding one missing source, no more than one.
            if stale or unexpected or len(missing) > len(null_positions):
                confirmed = True
            findings.append(finding)
    if require_known_sources:
        # Same rule as above: more losses than nulls means at least one is real.
        unconfirmed, partly = [], []
        for case in comparison["worse"] + comparison["mixed"]:
            nulls = after[case["id"]][1][:k].count(None)
            if 0 < len(case["lost"]) <= nulls:
                unconfirmed.append(case["id"])
            elif 0 < nulls < len(case["lost"]):
                partly.append(_partly_confirmed(case["id"], [item["source"] for item in case["lost"]], nulls))
        if unconfirmed:
            comparison.update(unconfirmed_losses=unconfirmed, note=UNCONFIRMED)
        if partly:
            comparison["partly_confirmed_losses"] = partly
    verdict = "PASS" if not findings else "BLOCK" if confirmed else "INVALID"
    return {
        "verdict": verdict,
        "allow_release": not findings,
        "k": k,
        "questions": len(before),
        "findings": findings,
        "comparison": comparison,
        "error": UNKNOWN_SOURCE if verdict == "INVALID" else None,
    }

def evaluate(before_json, after_json, k, require_known_sources=False):
    """Return stable INVALID on data errors; never release on an internal exception."""
    try:
        return _compare(before_json, after_json, k, require_known_sources)
    except InvalidInput as error:
        return {"verdict":"INVALID","allow_release":False,"findings":[],"error":str(error)}
    except Exception:
        return {"verdict":"INVALID","allow_release":False,"findings":[],"error":"Comparison could not complete."}
