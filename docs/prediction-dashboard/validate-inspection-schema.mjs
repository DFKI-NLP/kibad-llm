// Generated from inspection.schema.json by scripts/build_inspection_validator.cjs.
// Schema SHA-256: 4b9211fe39fd1e25a5c56235c794f77fb75d650cf0f974ba59bc3f196844a66b

/*
The MIT License (MIT)

Copyright (c) 2014 Mathias Buus
Copyright (c) 2020 Exodus Movement

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
THE SOFTWARE.
*/

export const inspectionVersion = 1;
export default (function() {
'use strict'
const hasOwn = Function.prototype.call.bind(Object.prototype.hasOwnProperty);
const ref3 = function validate(data) {
  validate.errors = null
  if (!Number.isInteger(data)) {
    validate.errors = [{ keywordLocation: "#/type", instanceLocation: "#" }]
    return false
  }
  if (!(0 <= data)) {
    validate.errors = [{ keywordLocation: "#/minimum", instanceLocation: "#" }]
    return false
  }
  return true
};
const errorMerge = ({ keywordLocation, instanceLocation }, schemaBase, dataBase) => ({
  keywordLocation: `${schemaBase}${keywordLocation.slice(1)}`,
  instanceLocation: `${dataBase}${instanceLocation.slice(1)}`,
});
const ref5 = function validate(data) {
  validate.errors = null
  if (!Array.isArray(data)) {
    validate.errors = [{ keywordLocation: "#/type", instanceLocation: "#" }]
    return false
  }
  for (let m = 0; m < data.length; m++) {
    if (m in data && hasOwn(data, m)) {
      if (!(typeof data[m] === "string" || Number.isInteger(data[m]))) {
        validate.errors = [{ keywordLocation: "#/items/type", instanceLocation: "#/"+m }]
        return false
      }
      if (typeof data[m] === "number") {
        if (!(0 <= data[m])) {
          validate.errors = [{ keywordLocation: "#/items/minimum", instanceLocation: "#/"+m }]
          return false
        }
      }
    }
  }
  return true
};
const pointerPart = (s) => (/~\//.test(s) ? `${s}`.replace(/~/g, '~0').replace(/\//g, '~1') : s);
const ref4 = function validate(data) {
  validate.errors = null
  if (!(typeof data === "object" && data && !Array.isArray(data))) {
    validate.errors = [{ keywordLocation: "#/type", instanceLocation: "#" }]
    return false
  }
  if (!("extraction_path" in data && hasOwn(data, "extraction_path"))) {
    validate.errors = [{ keywordLocation: "#/required", instanceLocation: "#/extraction_path" }]
    return false
  }
  if (!("prediction_path" in data && hasOwn(data, "prediction_path"))) {
    validate.errors = [{ keywordLocation: "#/required", instanceLocation: "#/prediction_path" }]
    return false
  }
  if (!("anchor" in data && hasOwn(data, "anchor"))) {
    validate.errors = [{ keywordLocation: "#/required", instanceLocation: "#/anchor" }]
    return false
  }
  if (!("spans" in data && hasOwn(data, "spans"))) {
    validate.errors = [{ keywordLocation: "#/required", instanceLocation: "#/spans" }]
    return false
  }
  const err2 = validate.errors
  const res2 = ref5(data.extraction_path)
  const suberr2 = ref5.errors
  validate.errors = err2
  if (!res2) {
    validate.errors = [errorMerge(suberr2[0], "#/properties/extraction_path/$ref", "#/extraction_path")]
    return false
  }
  const sub0 = (() => {
    const err3 = validate.errors
    const res3 = ref5(data.prediction_path)
    const suberr3 = ref5.errors
    validate.errors = err3
    if (!res3) return false
    return true
  })()
  const sub1 = (() => {
    if (!(data.prediction_path === null)) return false
    return true
  })()
  if (!(sub0 || sub1)) {
    validate.errors = [{ keywordLocation: "#/properties/prediction_path/anyOf", instanceLocation: "#/prediction_path" }]
    return false
  }
  if (!(typeof data.anchor === "string")) {
    validate.errors = [{ keywordLocation: "#/properties/anchor/type", instanceLocation: "#/anchor" }]
    return false
  }
  if (!Array.isArray(data.spans)) {
    validate.errors = [{ keywordLocation: "#/properties/spans/type", instanceLocation: "#/spans" }]
    return false
  }
  for (let n = 0; n < data.spans.length; n++) {
    if (n in data.spans && hasOwn(data.spans, n)) {
      if (!(Array.isArray(data.spans[n]))) {
        validate.errors = [{ keywordLocation: "#/properties/spans/items/type", instanceLocation: "#/spans/"+n }]
        return false
      }
      if (data.spans[n].length > 2) {
        validate.errors = [{ keywordLocation: "#/properties/spans/items/maxItems", instanceLocation: "#/spans/"+n }]
        return false
      }
      if (data.spans[n].length < 2) {
        validate.errors = [{ keywordLocation: "#/properties/spans/items/minItems", instanceLocation: "#/spans/"+n }]
        return false
      }
      for (let o = 0; o < data.spans[n].length; o++) {
        if (o in data.spans[n] && hasOwn(data.spans[n], o)) {
          const err4 = validate.errors
          const res4 = ref3(data.spans[n][o])
          const suberr4 = ref3.errors
          validate.errors = err4
          if (!res4) {
            validate.errors = [errorMerge(suberr4[0], "#/properties/spans/items/items/$ref", "#/spans/"+n+"/"+o)]
            return false
          }
        }
      }
    }
  }
  if ("confidence" in data && hasOwn(data, "confidence")) {
    if (!(typeof data.confidence === "number")) {
      validate.errors = [{ keywordLocation: "#/properties/confidence/type", instanceLocation: "#/confidence" }]
      return false
    }
  }
  for (const key0 of Object.keys(data)) {
    if (key0 !== "extraction_path" && key0 !== "prediction_path" && key0 !== "anchor" && key0 !== "spans" && key0 !== "confidence") {
      validate.errors = [{ keywordLocation: "#/additionalProperties", instanceLocation: "#/"+pointerPart(key0) }]
      return false
    }
  }
  return true
};
const ref2 = function validate(data) {
  validate.errors = null
  if (!(typeof data === "object" && data && !Array.isArray(data))) {
    validate.errors = [{ keywordLocation: "#/type", instanceLocation: "#" }]
    return false
  }
  if (!("start" in data && hasOwn(data, "start"))) {
    validate.errors = [{ keywordLocation: "#/required", instanceLocation: "#/start" }]
    return false
  }
  if (!("end" in data && hasOwn(data, "end"))) {
    validate.errors = [{ keywordLocation: "#/required", instanceLocation: "#/end" }]
    return false
  }
  if (!("extraction" in data && hasOwn(data, "extraction"))) {
    validate.errors = [{ keywordLocation: "#/required", instanceLocation: "#/extraction" }]
    return false
  }
  if (!("evidence" in data && hasOwn(data, "evidence"))) {
    validate.errors = [{ keywordLocation: "#/required", instanceLocation: "#/evidence" }]
    return false
  }
  const err0 = validate.errors
  const res0 = ref3(data.start)
  const suberr0 = ref3.errors
  validate.errors = err0
  if (!res0) {
    validate.errors = [errorMerge(suberr0[0], "#/properties/start/$ref", "#/start")]
    return false
  }
  const err1 = validate.errors
  const res1 = ref3(data.end)
  const suberr1 = ref3.errors
  validate.errors = err1
  if (!res1) {
    validate.errors = [errorMerge(suberr1[0], "#/properties/end/$ref", "#/end")]
    return false
  }
  if (!Array.isArray(data.evidence)) {
    validate.errors = [{ keywordLocation: "#/properties/evidence/type", instanceLocation: "#/evidence" }]
    return false
  }
  for (let l = 0; l < data.evidence.length; l++) {
    if (l in data.evidence && hasOwn(data.evidence, l)) {
      const err5 = validate.errors
      const res5 = ref4(data.evidence[l])
      const suberr5 = ref4.errors
      validate.errors = err5
      if (!res5) {
        validate.errors = [errorMerge(suberr5[0], "#/properties/evidence/items/$ref", "#/evidence/"+l)]
        return false
      }
    }
  }
  if ("reasoning" in data && hasOwn(data, "reasoning")) {
    if (!(typeof data.reasoning === "string")) {
      validate.errors = [{ keywordLocation: "#/properties/reasoning/type", instanceLocation: "#/reasoning" }]
      return false
    }
  }
  if ("metadata" in data && hasOwn(data, "metadata")) {
    if (!(typeof data.metadata === "object" && data.metadata && !Array.isArray(data.metadata))) {
      validate.errors = [{ keywordLocation: "#/properties/metadata/type", instanceLocation: "#/metadata" }]
      return false
    }
  }
  return true
};
const ref6 = function validate(data) {
  validate.errors = null
  if (!(typeof data === "object" && data && !Array.isArray(data))) {
    validate.errors = [{ keywordLocation: "#/type", instanceLocation: "#" }]
    return false
  }
  if (!("kind" in data && hasOwn(data, "kind"))) {
    validate.errors = [{ keywordLocation: "#/required", instanceLocation: "#/kind" }]
    return false
  }
  if ("prediction_path" in data && hasOwn(data, "prediction_path")) {
    const err7 = validate.errors
    const res7 = ref5(data.prediction_path)
    const suberr7 = ref5.errors
    validate.errors = err7
    if (!res7) {
      validate.errors = [errorMerge(suberr7[0], "#/properties/prediction_path/$ref", "#/prediction_path")]
      return false
    }
  }
  if ("reference_path" in data && hasOwn(data, "reference_path")) {
    const err8 = validate.errors
    const res8 = ref5(data.reference_path)
    const suberr8 = ref5.errors
    validate.errors = err8
    if (!res8) {
      validate.errors = [errorMerge(suberr8[0], "#/properties/reference_path/$ref", "#/reference_path")]
      return false
    }
  }
  let passes0 = 0
  const sub4 = (() => {
    if (!("fields" in data && hasOwn(data, "fields"))) return false
    if (!(data.kind === "object")) return false
    if (!(typeof data.fields === "object" && data.fields && !Array.isArray(data.fields))) return false
    for (const key4 of Object.keys(data.fields)) {
      if (data.fields[key4] !== undefined) {
        const err9 = validate.errors
        const res9 = validate(data.fields[key4])
        const suberr9 = validate.errors
        validate.errors = err9
        if (!res9) return false
      }
    }
    return true
  })()
  if (sub4) passes0++
  const sub5 = (() => {
    if (!("items" in data && hasOwn(data, "items"))) return false
    if (!(data.kind === "array")) return false
    if (!Array.isArray(data.items)) return false
    for (let p = 0; p < data.items.length; p++) {
      if (p in data.items && hasOwn(data.items, p)) {
        const err10 = validate.errors
        const res10 = validate(data.items[p])
        const suberr10 = validate.errors
        validate.errors = err10
        if (!res10) return false
      }
    }
    return true
  })()
  if (sub5) passes0++
  const sub6 = (() => {
    if (!("prediction" in data && hasOwn(data, "prediction"))) return false
    if (!("reference" in data && hasOwn(data, "reference"))) return false
    if (!(data.kind === "alternatives")) return false
    const err11 = validate.errors
    const res11 = validate(data.prediction)
    const suberr11 = validate.errors
    validate.errors = err11
    if (!res11) return false
    const err12 = validate.errors
    const res12 = validate(data.reference)
    const suberr12 = validate.errors
    validate.errors = err12
    if (!res12) return false
    return true
  })()
  if (sub6) passes0++
  const sub7 = (() => {
    if (!("value" in data && hasOwn(data, "value"))) return false
    if (!("status" in data && hasOwn(data, "status"))) return false
    if (!(data.kind === "leaf")) return false
    if (!(typeof data.value === "string" || typeof data.value === "number" || typeof data.value === "boolean" || data.value === null)) return false
    if (!(data.status === "correct" || data.status === "missing-prediction" || data.status === "missing-reference" || data.status === "ungraded")) return false
    return true
  })()
  if (sub7) passes0++
  if (passes0 !== 1) {
    validate.errors = [{ keywordLocation: "#/oneOf", instanceLocation: "#" }]
    return false
  }
  return true
};
const ref1 = function validate(data) {
  validate.errors = null
  if (!(typeof data === "object" && data && !Array.isArray(data))) {
    validate.errors = [{ keywordLocation: "#/type", instanceLocation: "#" }]
    return false
  }
  if (!("file_name" in data && hasOwn(data, "file_name"))) {
    validate.errors = [{ keywordLocation: "#/required", instanceLocation: "#/file_name" }]
    return false
  }
  if (!("text" in data && hasOwn(data, "text"))) {
    validate.errors = [{ keywordLocation: "#/required", instanceLocation: "#/text" }]
    return false
  }
  if (!("requests" in data && hasOwn(data, "requests"))) {
    validate.errors = [{ keywordLocation: "#/required", instanceLocation: "#/requests" }]
    return false
  }
  if (!("prediction" in data && hasOwn(data, "prediction"))) {
    validate.errors = [{ keywordLocation: "#/required", instanceLocation: "#/prediction" }]
    return false
  }
  if (!("reference" in data && hasOwn(data, "reference"))) {
    validate.errors = [{ keywordLocation: "#/required", instanceLocation: "#/reference" }]
    return false
  }
  if (!("comparison" in data && hasOwn(data, "comparison"))) {
    validate.errors = [{ keywordLocation: "#/required", instanceLocation: "#/comparison" }]
    return false
  }
  if (!(typeof data.file_name === "string")) {
    validate.errors = [{ keywordLocation: "#/properties/file_name/type", instanceLocation: "#/file_name" }]
    return false
  }
  if (!(typeof data.text === "string")) {
    validate.errors = [{ keywordLocation: "#/properties/text/type", instanceLocation: "#/text" }]
    return false
  }
  if ("text_hash_mismatch" in data && hasOwn(data, "text_hash_mismatch")) {
    if (!(typeof data.text_hash_mismatch === "boolean")) {
      validate.errors = [{ keywordLocation: "#/properties/text_hash_mismatch/type", instanceLocation: "#/text_hash_mismatch" }]
      return false
    }
  }
  if (!Array.isArray(data.requests)) {
    validate.errors = [{ keywordLocation: "#/properties/requests/type", instanceLocation: "#/requests" }]
    return false
  }
  for (let k = 0; k < data.requests.length; k++) {
    if (k in data.requests && hasOwn(data.requests, k)) {
      const err6 = validate.errors
      const res6 = ref2(data.requests[k])
      const suberr6 = ref2.errors
      validate.errors = err6
      if (!res6) {
        validate.errors = [errorMerge(suberr6[0], "#/properties/requests/items/$ref", "#/requests/"+k)]
        return false
      }
    }
  }
  if (!(typeof data.prediction === "object" && data.prediction && !Array.isArray(data.prediction) || data.prediction === null)) {
    validate.errors = [{ keywordLocation: "#/properties/prediction/type", instanceLocation: "#/prediction" }]
    return false
  }
  if (!(typeof data.reference === "object" && data.reference && !Array.isArray(data.reference) || data.reference === null)) {
    validate.errors = [{ keywordLocation: "#/properties/reference/type", instanceLocation: "#/reference" }]
    return false
  }
  const sub2 = (() => {
    if (!(data.comparison === null)) return false
    return true
  })()
  const sub3 = (() => {
    const err13 = validate.errors
    const res13 = ref6(data.comparison)
    const suberr13 = ref6.errors
    validate.errors = err13
    if (!res13) return false
    return true
  })()
  if (!(sub2 || sub3)) {
    validate.errors = [{ keywordLocation: "#/properties/comparison/anyOf", instanceLocation: "#/comparison" }]
    return false
  }
  const sub8 = (() => {
    if (!(data.comparison === null)) return false
    return true
  })()
  if (sub8) {
    if (!(data.prediction === null)) {
      validate.errors = [{ keywordLocation: "#/then/properties/prediction/type", instanceLocation: "#/prediction" }]
      return false
    }
    if (!(data.reference === null)) {
      validate.errors = [{ keywordLocation: "#/then/properties/reference/type", instanceLocation: "#/reference" }]
      return false
    }
  }
  return true
};
const ref0 = function validate(data) {
  validate.errors = null
  if (!(typeof data === "object" && data && !Array.isArray(data))) {
    validate.errors = [{ keywordLocation: "#/type", instanceLocation: "#" }]
    return false
  }
  if (!("version" in data && hasOwn(data, "version"))) {
    validate.errors = [{ keywordLocation: "#/required", instanceLocation: "#/version" }]
    return false
  }
  if (!("skipped" in data && hasOwn(data, "skipped"))) {
    validate.errors = [{ keywordLocation: "#/required", instanceLocation: "#/skipped" }]
    return false
  }
  if (!("documents" in data && hasOwn(data, "documents"))) {
    validate.errors = [{ keywordLocation: "#/required", instanceLocation: "#/documents" }]
    return false
  }
  if (!(data.version === 1)) {
    validate.errors = [{ keywordLocation: "#/properties/version/const", instanceLocation: "#/version" }]
    return false
  }
  if (!Array.isArray(data.skipped)) {
    validate.errors = [{ keywordLocation: "#/properties/skipped/type", instanceLocation: "#/skipped" }]
    return false
  }
  for (let i = 0; i < data.skipped.length; i++) {
    if (i in data.skipped && hasOwn(data.skipped, i)) {
      if (!(typeof data.skipped[i] === "string")) {
        validate.errors = [{ keywordLocation: "#/properties/skipped/items/type", instanceLocation: "#/skipped/"+i }]
        return false
      }
    }
  }
  if (!Array.isArray(data.documents)) {
    validate.errors = [{ keywordLocation: "#/properties/documents/type", instanceLocation: "#/documents" }]
    return false
  }
  for (let j = 0; j < data.documents.length; j++) {
    if (j in data.documents && hasOwn(data.documents, j)) {
      const err14 = validate.errors
      const res14 = ref1(data.documents[j])
      const suberr14 = ref1.errors
      validate.errors = err14
      if (!res14) {
        validate.errors = [errorMerge(suberr14[0], "#/properties/documents/items/$ref", "#/documents/"+j)]
        return false
      }
    }
  }
  return true
};
return ref0})();
