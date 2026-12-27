import test from "node:test";
import assert from "node:assert/strict";
import { check, elasticsearchToCases } from "../src/checks.js";

const NAMES = "Elasticsearch or OpenSearch";

function response(...ids) {
  const hits = ids.map((id) => ({ _id: id, _score: 1.2, _source: { title: "Synthetic" } }));
  return { hits: { total: { value: hits.length }, hits } };
}

test("Elasticsearch exports the first _id and records empty hits as null", () => {
  const cases = elasticsearchToCases(
    [response("shipping", "returns"), response("contact"), response()],
    ["returns", "contact", null],
    { questions: ["First", "Second", "Third"] },
  );
  assert.deepEqual(cases, [
    { question: "First", expected: "returns", actual: "shipping" },
    { question: "Second", expected: "contact", actual: "contact" },
    { question: "Third", expected: null, actual: null },
  ]);
});

test("Elasticsearch rejects invalid outer lists and responses without hits.hits", () => {
  assert.throws(
    () => elasticsearchToCases(response("returns"), ["returns"], { questions: ["First"] }),
    { name: "TypeError", message: new RegExp(`list of ${NAMES} responses`) },
  );

  for (const bad of [{}, { hits: {} }, { hits: { hits: null } }, null, "hits", [{ _id: "returns" }]]) {
    assert.throws(
      () => elasticsearchToCases([bad], ["returns"], { questions: ["First"] }),
      { name: "TypeError", message: new RegExp(`${NAMES} responses with a list in hits\.hits`) },
    );
  }
});

test("Elasticsearch rejects a missing first _id even when a later hit has one", () => {
  for (const badFirst of [{ _score: 1.2 }, { _id: null }, { _id: undefined }, null]) {
    assert.throws(
      () => elasticsearchToCases([{ hits: { hits: [badFirst, { _id: "returns" }] } }], ["returns"], { questions: ["First"] }),
      { name: "TypeError", message: new RegExp(`first ${NAMES} hit needs an _id`) },
    );
  }
});

test("Elasticsearch refuses partial responses from timeouts or failed shards", () => {
  for (const ids of [[], ["returns"]]) {
    assert.throws(
      () => elasticsearchToCases([{ ...response(...ids), timed_out: true }], ["returns"], { questions: ["First"] }),
      { name: "TypeError", message: new RegExp(`${NAMES} search timed out`) },
    );
    assert.throws(
      () =>
        elasticsearchToCases(
          [{ ...response(...ids), _shards: { total: 5, successful: 3, skipped: 0, failed: 2 } }],
          ["returns"],
          { questions: ["First"] },
        ),
      { name: "TypeError", message: new RegExp(`${NAMES} search failed on 2 shard\\(s\\)`) },
    );
  }

  // Complete search with skipped shards and failed: 0 is accepted.
  const complete = {
    ...response("returns"),
    timed_out: false,
    _shards: { total: 5, successful: 5, skipped: 4, failed: 0 },
  };
  assert.deepEqual(
    elasticsearchToCases([complete], ["returns"], { questions: ["First"] }),
    [{ question: "First", expected: "returns", actual: "returns" }],
  );
});

test("Elasticsearch reads own properties only and ignores prototype properties", () => {
  const inheritedHits = Object.create({ hits: { hits: [{ _id: "returns" }] } });
  assert.throws(
    () => elasticsearchToCases([inheritedHits], ["returns"], { questions: ["First"] }),
    { name: "TypeError", message: new RegExp(`${NAMES} responses with a list in hits\.hits`) },
  );

  const inheritedId = Object.create({ _id: "returns" });
  assert.throws(
    () => elasticsearchToCases([{ hits: { hits: [inheritedId] } }], ["returns"], { questions: ["First"] }),
    { name: "TypeError", message: new RegExp(`first ${NAMES} hit needs an _id`) },
  );

  // Null-prototype objects with own fields work cleanly.
  const nullProtoHit = Object.assign(Object.create(null), { _id: "returns" });
  const nullProtoHits = Object.assign(Object.create(null), { hits: [nullProtoHit] });
  const nullProtoResp = Object.assign(Object.create(null), { hits: nullProtoHits });
  assert.deepEqual(
    elasticsearchToCases([nullProtoResp], ["returns"], { questions: ["First"] }),
    [{ question: "First", expected: "returns", actual: "returns" }],
  );
});

test("Elasticsearch preserves pairing and detects reordered questions through check()", () => {
  const baseline = elasticsearchToCases(
    [response("returns"), response("shipping")],
    ["returns", "shipping"],
    { questions: ["First", "Second"] },
  );
  const candidate = elasticsearchToCases(
    [response("returns"), response("shipping")],
    ["returns", "shipping"],
    { questions: ["First", "Second"] },
  );
  const result = check(baseline, candidate);
  assert.equal(result.passed, true);

  const reordered = elasticsearchToCases(
    [response("shipping"), response("returns")],
    ["shipping", "returns"],
    { questions: ["Second", "First"] },
  );
  assert.throws(() => check(baseline, reordered), /question/i);

  assert.throws(
    () => elasticsearchToCases([response("returns")], [], { questions: ["First"] }),
    TypeError,
  );
  assert.throws(
    () => elasticsearchToCases([response("returns")], ["returns"], { questions: ["First", "Second"] }),
    TypeError,
  );
});
