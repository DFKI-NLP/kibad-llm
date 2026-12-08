/** Summarize the errors and backend usage saved with a document's requests. */

import { formatPath, isRecord } from "./inspection.mjs";

/**
 * Read the current error list or the legacy single-error field.
 * @param {Object | undefined} metadata Saved request metadata.
 * @returns {Array<string | null> | undefined} Reported entries if error reporting was available.
 */
function reportedErrors(metadata) {
  if (Array.isArray(metadata?.errors)) return metadata.errors;
  const legacy = metadata?.error;
  return legacy === null || typeof legacy === "string" ? [legacy] : undefined;
}

/**
 * Walk backend-native usage without assuming any counter names.
 * @param {*} value Counter or container at the current path.
 * @param {Array<string | number>} [path] Path from the usage root.
 * @yields {[Array<string | number>, number]} Counter path and its finite numeric value.
 */
function* numericCounters(value, path = []) {
  if (Number.isFinite(value)) {
    yield [path, value];
  } else if (isRecord(value) || Array.isArray(value)) {
    for (const [field, child] of Object.entries(value)) {
      yield* numericCounters(child, [...path, Array.isArray(value) ? Number(field) : field]);
    }
  }
}

/**
 * Use the backend total or a complete input/output pair from the same request.
 * @param {Object} usage Backend usage metadata for one request.
 * @returns {number | undefined} Total tokens when a total can be determined.
 */
function reportedTokens(usage) {
  if (Number.isFinite(usage.total_tokens)) return usage.total_tokens;
  for (const [input, output] of [
    [usage.input_tokens, usage.output_tokens],
    [usage.prompt_tokens, usage.completion_tokens],
  ]) {
    if (Number.isFinite(input) && Number.isFinite(output)) return input + output;
  }
  return undefined;
}

/**
 * Count error messages and sum numeric usage by path, retaining reporting coverage.
 * @param {Object[]} requests Saved extraction requests.
 * @returns {Object} Error and token totals, message counts, and per-counter usage totals.
 */
export function requestTotals(requests) {
  let errorCount = 0;
  let errorReports = 0;
  let tokenCount = 0;
  let tokenReports = 0;
  const errors = new Map();
  const usage = new Map();
  for (const { metadata } of requests) {
    const messages = reportedErrors(metadata);
    if (messages) {
      errorReports++;
      for (const message of messages) {
        if (typeof message !== "string" || !message.trim()) continue;
        errors.set(message, (errors.get(message) ?? 0) + 1);
        errorCount++;
      }
    }

    const counters = metadata?.backend_metadata?.usage;
    if (!isRecord(counters)) continue;
    const tokens = reportedTokens(counters);
    if (tokens !== undefined) {
      tokenCount += tokens;
      tokenReports++;
    }
    for (const [path, value] of numericCounters(counters)) {
      const key = JSON.stringify(path);
      if (!usage.has(key)) usage.set(key, { path, total: 0, reports: 0 });
      const counter = usage.get(key);
      counter.total += value;
      counter.reports++;
    }
  }
  return { errorCount, errorReports, errors, tokenCount, tokenReports, usage: [...usage.values()] };
}

const formatNumber = new Intl.NumberFormat("en-US", { maximumSignificantDigits: 16 });

/**
 * Render document totals when any requests report errors or numeric usage.
 * @param {HTMLDetailsElement} panel Request totals disclosure.
 * @param {Object[]} requests Saved extraction requests for the open document.
 */
export function renderRequestTotals(panel, requests) {
  const { errorCount, errorReports, errors, tokenCount, tokenReports, usage } = requestTotals(requests);
  const count = requests.length;
  const requestCount = formatNumber.format(count);
  const errorLabel = `${errorCount} ${errorCount === 1 ? "error" : "errors"}`;
  const summary = ["Request totals"];
  if (errorReports) summary.push(errorLabel);
  if (tokenReports) {
    const tokenLabel = `${formatNumber.format(tokenCount)} ${tokenCount === 1 ? "token" : "tokens"}`;
    const coverage = tokenReports < count
      ? ` (${formatNumber.format(tokenReports)} of ${requestCount} requests)`
      : "";
    summary.push(tokenLabel + coverage);
  }
  panel.hidden = !errorReports && !usage.length;
  panel.open = false;
  panel.querySelector("summary").textContent = summary.join(" · ");
  panel.querySelector("#request-error-status").textContent = errorReports
    ? `${errorLabel} · ${errorReports} of ${count} requests reported`
    : "No error data was saved.";
  panel.querySelector("ul").replaceChildren(...Array.from(errors, ([message, occurrences]) => {
    const item = document.createElement("li");
    item.textContent = `${occurrences} × ${message}`;
    return item;
  }));
  panel.querySelector("#request-usage-status").hidden = Boolean(usage.length);
  panel.querySelector("table").hidden = !usage.length;
  panel.querySelector("tbody").replaceChildren(...usage.map(({ path, total, reports }) => {
    const row = document.createElement("tr");
    const coverage = `${formatNumber.format(reports)} of ${requestCount}`;
    for (const label of [formatPath(path), formatNumber.format(total), coverage]) {
      row.insertCell().textContent = label;
    }
    return row;
  }));
}
