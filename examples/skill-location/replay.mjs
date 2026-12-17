// Run under the pinned LintLang environment. All operations use local files.
import { Client } from "@modelcontextprotocol/client";
import { StdioClientTransport } from "@modelcontextprotocol/client/stdio";
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import {
  existsSync,
  renameSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  writeFileSync,
  copyFileSync,
  rmSync,
} from "node:fs";
import { resolve, join, dirname } from "node:path";
import { tmpdir } from "node:os";
import assert from "node:assert/strict";

const read = (file) => JSON.parse(readFileSync(file, "utf8"));
const put = (file, obj) => writeFileSync(file, JSON.stringify(obj, null, 2) + "\n");
const digest = (data) => createHash("sha256").update(data).digest("hex");
const source = readFileSync("fixture.md");
const cases = [
  ["aligned", "ship-check/SKILL.md", "PASS", [], 1, "The containing folder matches the declared name."],
  [
    "mismatch",
    "release-step/SKILL.md",
    "REVIEW",
    ["H1.9"],
    1,
    "The containing folder differs from the declared name. Check the host convention before renaming it.",
  ],
  [
    "ordinary",
    "note.md",
    "PASS",
    [],
    0,
    "Only instructions were counted. This pass cannot settle the skill directory check.",
  ],
];
const tags = cases.map((c) => c[0]);

// Local acceptance criteria for this one fixture, not a verdict policy for other projects.
function matchesTarget(row, target, bytes) {
  return (
    row.file === target &&
    row.sha256 === digest(bytes) &&
    row.skillDescription === 1 &&
    row.verdict === "PASS" &&
    row.codes.length === 0
  );
}

function scan(home, env) {
  const opts = { cwd: home, env, encoding: "utf8", timeout: 30000 };
  const lint = (...args) => execFileSync("lintlang", args, opts);
  assert.equal(lint("--version").trim(), "lintlang 0.10.0");
  for (const [, file] of cases) {
    const out = join(home, file);
    mkdirSync(dirname(out), { recursive: true });
    writeFileSync(out, source);
  }
  const scans = JSON.parse(lint("scan", ...cases.map((c) => c[1]), "--format", "json"));
  assert.equal(scans.length, cases.length);
  const rows = cases.map(([tag, file, verdict, codes, skillDescription]) => {
    const report = scans.find((r) => r.file === file);
    assert(report && !report.input_error && !report.skipped && !report.not_inspected.length);
    assert.equal(report.verdict, verdict);
    assert.deepEqual(
      report.structural_findings.map((f) => f.code),
      codes,
    );
    assert.equal(report.inspected.skill_description ?? 0, skillDescription);
    assert.equal(report.inspected.instructions, 1);
    return {
      tag,
      file,
      verdict,
      codes,
      skillDescription,
      sha256: digest(readFileSync(join(home, file))),
    };
  });
  assert.equal(new Set(rows.map((r) => r.sha256)).size, 1);
  assert(matchesTarget(rows[0], cases[0][1], source));
  assert(!matchesTarget(rows[0], cases[1][1], source), "different folder");
  assert(!matchesTarget(rows[2], cases[2][1], source), "generic Markdown pass");
  assert(!matchesTarget(rows[1], cases[1][1], source), "review is not a pass");
  assert(
    !matchesTarget(rows[0], cases[0][1], Buffer.concat([source, Buffer.from("x")])),
    "different bytes",
  );
  return rows;
}
function note(row, index) {
  return [
    "# Skill location check",
    "",
    "Case: " + row.tag + ". LintLang 0.10.0.",
    "Scanned path: " + row.file + ". Declared name: ship-check.",
    "Verdict: " + row.verdict + ". Rules: " + (row.codes.join(", ") || "none") + ".",
    "Skill description count: " + row.skillDescription + ". " + cases[index][5],
    "Input SHA-256: " + row.sha256,
  ].join("\n");
}

async function replay(home, building, dir) {
  const path = (...parts) => join(home, ...parts);
  const env = { HOME: home, PATH: process.env.PATH, TMPDIR: home };
  const bin = (name) =>
    resolve(
      "node_modules/@knolo/" + name + "/bin/" + (name === "cli" ? "knolo" : "knolo-" + name) + ".mjs",
    );
  const run = (name, ...args) =>
    execFileSync(process.execPath, [bin(name), ...args], {
      cwd: home,
      env,
      encoding: "utf8",
      timeout: 30000,
      stdio: ["ignore", "pipe", "pipe"],
    });
  const rows = scan(home, env);
  const file = (name) => join(dir, name);
  const pack = file("skills.v5");
  const policy = file("policy.json");
  if (building) {
    // A fresh, empty HOME avoids importing host skills, memory or session history.
    rows.forEach((row, i) => {
      mkdirSync(path("skills", row.tag), { recursive: true });
      writeFileSync(path("skills", row.tag, "SKILL.md"), note(row, i) + "\n");
    });
    mkdirSync(path("managed"));
    mkdirSync(path("export"));
    const config = path("box.json");
    run(
      "box",
      "init",
      "--config",
      config,
      "--skills",
      path("skills"),
      "--managed-skills",
      path("managed"),
      "--agent",
      "reader",
    );
    run("box", "build", "--config", config);
    run("box", "export", "--config", config, "--out", path("export"), "--license", "Apache-2.0");
    const box = path(".knolo", "box");
    const mounted = read(join(box, "knolo-mcp.json")).mounts;
    assert.deepEqual(
      mounted.map((m) => m.id),
      ["skills"],
    );
    const { sha256, stateRoot } = mounted[0];
    assert.equal(digest(readFileSync(path("export", "skills.v5"))), sha256);
    copyFileSync(path("export", "skills.v5"), pack);
    copyFileSync(join(box, "policy.json"), policy);
    put(file("pin.json"), { sha256, stateRoot });
    put(file("scans.json"), rows);
  }
  const pin = read(file("pin.json"));
  assert.equal(digest(readFileSync(pack)), pin.sha256);
  assert.deepEqual(read(file("scans.json")), rows);
  const mount = path("mount.json");
  put(mount, {
    agentId: "reader",
    auditDir: path("audit"),
    mounts: [
      {
        id: "skills",
        path: pack,
        sha256: pin.sha256,
        stateRoot: pin.stateRoot,
        policyPath: policy,
        agents: ["reader"],
        principal: "box:reader",
      },
    ],
  });
  const client = new Client({ name: "location-replay", version: "1.0.0" });
  const transport = new StdioClientTransport({
    command: process.execPath,
    args: [bin("mcp"), "--config", mount],
    env,
    cwd: home,
  });
  try {
    await client.connect(transport);
    for (const [i, tag] of tags.entries()) {
      const reply = await client.callTool({
        name: "knolo_search",
        arguments: { query: tag, limit: 3 },
      });
      assert(!reply.isError);
      const { hits, receipts } = reply.structuredContent;
      assert.equal(hits.length, 1);
      assert.equal(receipts.length, 1);
      assert.equal(hits[0].stateRoot, pin.stateRoot);
      assert(
        hits[0].excerpt.endsWith(note(rows[i], i)),
        "The retrieved record must match the fresh scan for " + tag,
      );
      const bundle = file(tag + ".receipt.json");
      if (building)
        run(
          "cli",
          "receipt",
          "export",
          receipts[0].receiptId,
          "--config",
          mount,
          "--redact",
          "--out",
          bundle,
        );
      const verify = JSON.parse(run("cli", "receipt", "verify", bundle, "--pack", pack));
      const cite = JSON.parse(run("cli", "receipt", "cite", bundle, "--pack", pack));
      assert(verify.ok && verify.decision === "allow" && verify.redactedCaller);
      assert.equal(verify.byteSha256, pin.sha256);
      assert.equal(verify.stateRoot, pin.stateRoot);
      assert.equal(cite.bundleSha256, "sha256-" + digest(readFileSync(bundle)));
      // Receipt verification alone does not say which case the user asked about.
      const saved = read(bundle).receipt;
      assert.equal(saved.query, tag);
      assert.deepEqual(
        saved.returned,
        hits.map(({ objectId, start, end }) => ({ objectId, start, end })),
      );
      if (building) put(file(tag + ".checks.json"), { verify, cite });
      else assert.deepEqual(read(file(tag + ".checks.json")), { verify, cite });
      console.log(tag, rows[i].file, rows[i].verdict, rows[i].codes.join(","), "verified");
    }
  } finally {
    await client.close();
  }
  console.log("Four false transfers rejected. Pack:", pin.sha256, pin.stateRoot);
}
const building = process.argv[2] === "build";
if (process.argv.length !== (building ? 3 : 2)) throw Error("Expected build or no arguments");
const output = resolve("new-evidence");
function requireFreshOutput() {
  if (existsSync(output)) throw Error("new-evidence already exists");
}
let staging;
const scratch = mkdtempSync(join(tmpdir(), "location-check-"));
try {
  if (building) {
    requireFreshOutput();
    staging = mkdtempSync(resolve(".evidence-"));
  }
  await replay(scratch, building, staging ?? resolve("evidence"));
  if (staging) {
    requireFreshOutput();
    renameSync(staging, output);
    staging = undefined;
  }
} catch (error) {
  if (error.stderr) console.error(error.stderr.toString().slice(0, 300));
  throw error;
} finally {
  if (staging) rmSync(staging, { recursive: true, force: true });
  rmSync(scratch, { recursive: true, force: true });
}
