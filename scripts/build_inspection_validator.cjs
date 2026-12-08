/**
 * Compile the inspection schema into a standalone browser module.
 * Install @exodus/schemasafe@1.3.0 and run `node scripts/build_inspection_validator.cjs` after schema changes.
 */

const { createHash } = require("node:crypto");
const { readFileSync, writeFileSync } = require("node:fs");
const { dirname, join } = require("node:path");
const { validator } = require("@exodus/schemasafe");
const compiler = require.resolve("@exodus/schemasafe/package.json");

const dashboard = join(__dirname, "..", "docs", "prediction-dashboard");
const schema = JSON.parse(readFileSync(join(dashboard, "inspection.schema.json"), "utf8"));
const digest = createHash("sha256").update(JSON.stringify(schema)).digest("hex");
const license = readFileSync(join(dirname(compiler), "LICENSE"), "utf8").trim();
const validatorSource = validator(schema, { includeErrors: true }).toModule();

writeFileSync(join(dashboard, "validate-inspection-schema.mjs"),
  `// Generated from inspection.schema.json by scripts/build_inspection_validator.cjs.
// Schema SHA-256: ${digest}

/*
${license}
*/

export const inspectionVersion = ${schema.properties.version.const};
export default ${validatorSource}
`);
