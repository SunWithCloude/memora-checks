import test from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const pkgPath = fileURLToPath(new URL("../package.json", import.meta.url));
const cliPath = fileURLToPath(new URL("../cli/check.js", import.meta.url));
const expectedVersion = JSON.parse(readFileSync(pkgPath, "utf8")).version;

test("--version prints package.json version to stdout with empty stderr and exit code 0", () => {
  const result = spawnSync(process.execPath, [cliPath, "--version"], {
    encoding: "utf8",
  });

  assert.equal(result.status, 0);
  assert.equal(result.stdout.trim(), expectedVersion);
  assert.equal(result.stderr, "");
});
