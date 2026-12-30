"use strict";

const resultTable = document.querySelector("#validation-results");
const runMeta = document.querySelector("#run-meta");
const displayNumber = (value, digits = 0) => Number.isFinite(value) ? value.toFixed(digits) : "—";

function cell(row, value, className) {
  const td = row.insertCell();
  td.textContent = value;
  if (className) td.className = className;
}

fetch("data/native-validation.json")
  .then(response => {
    if (!response.ok) throw new Error("Evidence file unavailable");
    return response.json();
  })
  .then(evidence => {
    const passed = evidence.results.filter(row => row.status === "verified").length;
    runMeta.textContent = `${passed}/${evidence.results.length} checks verified · ${evidence.hardware.device} · ${evidence.timestamp_utc.slice(0, 10)} · implementation ${evidence.revision.slice(0, 12)}`;
    for (const result of evidence.results) {
      const row = resultTable.insertRow();
      cell(row, result.name);
      cell(row, result.status, result.status === "verified" ? "ok" : result.status === "failed" ? "bad" : "pending");
      cell(row, displayNumber(result.nodes));
      cell(row, displayNumber(result.cohort_rows));
      cell(row, result.attractors === undefined ? "—" : `${result.attractors} / ${result.unresolved}`);
      cell(row, displayNumber(result.transition_rows_replayed));
      cell(row, result.reused_identical_gpu_run ? "shared run" : displayNumber(result.end_to_end_seconds, 2));
      cell(row, displayNumber(result.native_pool_mib, 1));
      if (result.scope) row.title = result.scope;
    }
  })
  .catch(() => {
    runMeta.textContent = "The validation table could not load. Open the raw evidence file below.";
  });
