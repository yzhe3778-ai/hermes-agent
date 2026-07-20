import { readFileSync } from "node:fs";
import { resolve } from "node:path";

const root = process.cwd();
const mapPath = resolve(root, "docs/capabilities/ai-store-brain-logic-map.md");
const planPath = resolve(
  root,
  "docs/superpowers/plans/2026-07-20-ai-store-brain-implementation-plan.md",
);

const mapText = readFileSync(mapPath, "utf8");
const planText = readFileSync(planPath, "utf8");
const lines = mapText.split(/\r?\n/);

const idSource = "(?:CAP|PAGE|BTN|ACT|FLOW|DATA|API|RULE|TEST)-SB-\\d{3}";
const referencePattern = new RegExp(`\\b${idSource}\\b`, "g");
const tableDefinitionPattern = new RegExp(`^\\| \\x60(${idSource})\\x60 \\|`);
const flowDefinitionPattern = new RegExp("^### \\x60(FLOW-SB-\\d{3})\\x60");

function references(text) {
  return new Set(text.match(referencePattern) ?? []);
}

const definitions = new Map();

for (const [index, line] of lines.entries()) {
  const match =
    line.match(tableDefinitionPattern) ?? line.match(flowDefinitionPattern);

  if (!match) continue;

  const id = match[1];
  const locations = definitions.get(id) ?? [];
  locations.push(index + 1);
  definitions.set(id, locations);
}

const errors = [];

for (const id of references(mapText)) {
  if (!definitions.has(id)) errors.push(`地图引用未定义编号: ${id}`);
}

for (const [id, locations] of definitions) {
  if (locations.length > 1)
    errors.push(`编号重复定义: ${id} at lines ${locations.join(", ")}`);
}

for (const id of references(planText)) {
  if (!definitions.has(id)) errors.push(`实施计划引用未定义编号: ${id}`);
}

for (const [index, line] of lines.entries()) {
  if (/^\| `CAP-SB-\d{3}`/.test(line)) {
    if (!/FLOW-SB-\d{3}/.test(line))
      errors.push(`能力缺少流程: line ${index + 1}`);
    if (!/TEST-SB-\d{3}/.test(line))
      errors.push(`能力缺少测试: line ${index + 1}`);
  }

  if (/^\| `BTN-SB-\d{3}`/.test(line) && !/ACT-SB-\d{3}/.test(line)) {
    errors.push(`按钮缺少动作: line ${index + 1}`);
  }

  if (/^\| `RULE-SB-\d{3}`/.test(line) && !/TEST-SB-\d{3}/.test(line)) {
    errors.push(`规则缺少测试: line ${index + 1}`);
  }
}

const counts = {};

for (const kind of [
  "CAP",
  "PAGE",
  "BTN",
  "ACT",
  "FLOW",
  "DATA",
  "API",
  "RULE",
  "TEST",
]) {
  counts[kind] = [...definitions].filter(([id]) =>
    id.startsWith(`${kind}-SB-`),
  ).length;
}

if (errors.length > 0) {
  console.error("AI Store Brain logic map audit: FAIL");
  for (const error of errors) console.error(`- ${error}`);
  process.exitCode = 1;
} else {
  console.log("AI Store Brain logic map audit: PASS");
  console.log(counts);
}
