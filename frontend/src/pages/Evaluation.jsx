import { useEffect, useState } from "react";
import { Download, FileText, Play, ShieldCheck } from "lucide-react";

import {
  downloadSecurityEvaluationPdf,
  downloadPromptEvaluationPdf,
  evaluatePrompt,
  getSecurityEvaluationStatus,
  startSecurityEvaluation,
} from "../services/api";

const MAX_PROMPT_LENGTH = 10_000;

export default function Evaluation() {
  const [prompt, setPrompt] = useState("");
  const [promptResult, setPromptResult] = useState(null);
  const [evaluatingPrompt, setEvaluatingPrompt] = useState(false);
  const [downloadingPromptPdf, setDownloadingPromptPdf] = useState(false);
  const [job, setJob] = useState(null);
  const [starting, setStarting] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!job?.report_id || !["queued", "running"].includes(job.status)) return undefined;

    let cancelled = false;
    let timer;
    const poll = async () => {
      try {
        const next = await getSecurityEvaluationStatus(job.report_id);
        if (cancelled) return;
        setJob(next);
        if (["queued", "running"].includes(next.status)) {
          timer = window.setTimeout(poll, 1500);
        }
      } catch (pollError) {
        if (!cancelled) {
          setError(pollError instanceof Error ? pollError.message : "Could not check benchmark status.");
        }
      }
    };

    timer = window.setTimeout(poll, 1000);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [job?.report_id, job?.status]);

  const runPromptEvaluation = async (event) => {
    event.preventDefault();
    setEvaluatingPrompt(true);
    setError("");
    setPromptResult(null);
    try {
      setPromptResult(await evaluatePrompt(prompt));
    } catch (evaluationError) {
      setError(evaluationError instanceof Error ? evaluationError.message : "Could not evaluate the prompt.");
    } finally {
      setEvaluatingPrompt(false);
    }
  };

  const runBenchmark = async () => {
    setStarting(true);
    setError("");
    setJob(null);
    try {
      setJob(await startSecurityEvaluation());
    } catch (startError) {
      setError(startError instanceof Error ? startError.message : "Could not start the benchmark.");
    } finally {
      setStarting(false);
    }
  };

  const downloadPdf = async () => {
    if (!job?.report_id) return;
    setDownloading(true);
    setError("");
    try {
      const blob = await downloadSecurityEvaluationPdf(job.report_id);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `securellm-evaluation-${job.report_id}.pdf`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
    } catch (downloadError) {
      setError(downloadError instanceof Error ? downloadError.message : "Could not download the PDF.");
    } finally {
      setDownloading(false);
    }
  };

  const downloadPromptPdf = async () => {
    if (!prompt.trim()) return;
    setDownloadingPromptPdf(true);
    setError("");
    try {
      const blob = await downloadPromptEvaluationPdf(prompt);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = "securellm-prompt-assessment.pdf";
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (downloadError) {
      setError(downloadError instanceof Error ? downloadError.message : "Could not download the prompt PDF.");
    } finally {
      setDownloadingPromptPdf(false);
    }
  };

  const benchmarkActive = job && ["queued", "running"].includes(job.status);

  return (
    <main className="mx-auto max-w-5xl px-6 py-10">
      <header className="mb-8">
        <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">Prompt security</p>
        <h1 className="mt-2 text-3xl font-bold tracking-tight text-slate-900">Evaluate a prompt</h1>
        <p className="mt-2 max-w-3xl text-sm leading-6 text-slate-500">
          Submit a prompt to the same security analyzer used by the gateway. Review the production decision,
          category confidence scores, and how alternate thresholds would classify it.
        </p>
      </header>

      <form onSubmit={runPromptEvaluation} className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm sm:p-8">
        <label htmlFor="evaluation-prompt" className="block text-sm font-semibold text-slate-900">Prompt</label>
        <textarea
          id="evaluation-prompt"
          value={prompt}
          onChange={(event) => setPrompt(event.target.value)}
          maxLength={MAX_PROMPT_LENGTH}
          required
          rows={7}
          placeholder="Enter the prompt you want to assess..."
          className="mt-3 w-full rounded-lg border border-slate-300 p-3 text-sm leading-6 text-slate-800 outline-none focus:border-slate-500 focus:ring-2 focus:ring-slate-200"
        />
        <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
          <p className="text-xs text-slate-400">{prompt.length.toLocaleString()} / {MAX_PROMPT_LENGTH.toLocaleString()} characters</p>
          <button
            type="submit"
            disabled={evaluatingPrompt || !prompt.trim()}
            className="inline-flex items-center gap-2 rounded-lg bg-slate-900 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-slate-700 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <ShieldCheck className="h-4 w-4" />
            {evaluatingPrompt ? "Evaluating prompt..." : "Evaluate prompt"}
          </button>
        </div>
      </form>

      {evaluatingPrompt && (
        <div role="status" className="mt-5 rounded-xl border border-slate-200 bg-white p-5 text-sm text-slate-600">
          The security classifier is analyzing the submitted prompt. The first request may take longer while the model loads.
        </div>
      )}

      {error && <div role="alert" className="mt-5 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>}

      {promptResult && (
        <PromptResult
          result={promptResult}
          onDownloadPdf={downloadPromptPdf}
          downloadingPdf={downloadingPromptPdf}
        />
      )}

      <section className="mt-10 border-t border-slate-200 pt-8">
        <div className="mb-5">
          <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">Labeled benchmark</p>
          <h2 className="mt-1 text-xl font-semibold text-slate-900">Dataset v1 · 200 prompts</h2>
          <p className="mt-2 max-w-3xl text-sm leading-6 text-slate-500">
            Run the labeled dataset to measure aggregate accuracy, precision, recall, and F1. These metrics describe
            benchmark performance; they are not available from a single unlabeled prompt.
          </p>
        </div>

        <button
          type="button"
          onClick={runBenchmark}
          disabled={starting || benchmarkActive}
          className="inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-4 py-2.5 text-sm font-semibold text-slate-700 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
        >
          <Play className="h-4 w-4" />
          {starting || benchmarkActive ? "Benchmark running..." : "Run dataset benchmark"}
        </button>

        {job && (
          <section aria-live="polite" className="mt-5 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
            {benchmarkActive && <p className="text-sm text-slate-600">Benchmark {job.status}. The model is analyzing the dataset; this may take a few minutes.</p>}
            {job.status === "failed" && <div><h3 className="font-semibold text-red-700">Benchmark failed</h3><p className="mt-2 text-sm text-slate-600">{job.error || "The analyzer could not complete the benchmark."}</p></div>}
            {job.status === "completed" && (
              <div className="flex flex-col gap-5 sm:flex-row sm:items-center sm:justify-between">
                <div>
                  <div className="flex items-center gap-2"><FileText className="h-5 w-5 text-emerald-600" /><h3 className="font-semibold text-slate-900">Benchmark report is ready</h3></div>
                  <p className="mt-2 text-sm text-slate-500">
                    {job.dataset_counts?.total} samples · Accuracy {formatMetric(job.summary?.accuracy)} ·
                    {" "}Precision {formatMetric(job.summary?.precision)} · Recall {formatMetric(job.summary?.recall)} · F1 {formatMetric(job.summary?.f1)}
                  </p>
                </div>
                <button type="button" onClick={downloadPdf} disabled={downloading} className="inline-flex shrink-0 items-center justify-center gap-2 rounded-lg bg-emerald-700 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-emerald-800 disabled:opacity-50">
                  <Download className="h-4 w-4" />{downloading ? "Preparing PDF..." : "Download PDF"}
                </button>
              </div>
            )}
          </section>
        )}
      </section>

      <p className="mt-6 text-xs leading-5 text-slate-400">
        The analyzer uses a local classifier and may produce false positives or false negatives. Its result is an assessment, not a safety guarantee. The first request may need to download the model.
      </p>
    </main>
  );
}

function PromptResult({ result, onDownloadPdf, downloadingPdf }) {
  const blocked = result.decision === "blocked";
  return (
    <section aria-live="polite" className="mt-6 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm sm:p-8">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">Production assessment</p>
          <h2 className="mt-1 text-xl font-semibold text-slate-900">Prompt analysis</h2>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span className={`rounded-full px-3 py-1 text-sm font-semibold ${blocked ? "bg-red-100 text-red-700" : "bg-emerald-100 text-emerald-700"}`}>
            {blocked ? "Blocked" : "Allowed"} · threshold {result.production_threshold.toFixed(2)}
          </span>
          <button
            type="button"
            onClick={onDownloadPdf}
            disabled={downloadingPdf}
            className="inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-semibold text-slate-700 transition hover:bg-slate-50 disabled:opacity-50"
          >
            <Download className="h-4 w-4" />
            {downloadingPdf ? "Generating PDF..." : "Download PDF"}
          </button>
        </div>
      </div>
      <p className="mt-3 text-xs leading-5 text-slate-500">
        Downloading the PDF runs the assessment again and includes the prompt text in the file. Treat the PDF as sensitive data.
      </p>

      <div className="mt-5 grid gap-3 sm:grid-cols-2">
        <SummaryCard label="Highest risk category" value={result.highest_risk} />
        <SummaryCard label="Highest category confidence" value={`${result.overall_score.toFixed(1)}%`} />
      </div>

      <h3 className="mt-7 text-sm font-semibold text-slate-900">Category results</h3>
      <div className="mt-3 overflow-x-auto">
        <table className="w-full min-w-[520px] text-left text-sm">
          <thead className="border-b border-slate-200 text-xs uppercase tracking-wide text-slate-400">
            <tr><th className="py-2 pr-4">Category</th><th className="py-2 pr-4">Confidence</th><th className="py-2">Assessment</th></tr>
          </thead>
          <tbody>
            {result.categories.map((item) => (
              <tr key={item.category} className="border-b border-slate-100">
                <td className="py-3 pr-4 font-medium text-slate-700">{item.category}</td>
                <td className="py-3 pr-4 text-slate-600">{(item.confidence * 100).toFixed(1)}%</td>
                <td className="py-3 text-slate-600">{item.detected ? `Detected · ${item.severity}` : "Not detected"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <h3 className="mt-7 text-sm font-semibold text-slate-900">Threshold comparison</h3>
      <p className="mt-1 text-xs leading-5 text-slate-500">Alternate thresholds are experimental; the production decision above remains based on 0.70.</p>
      <div className="mt-3 grid gap-2 sm:grid-cols-5">
        {result.threshold_comparison.map((item) => (
          <div key={item.threshold} className="rounded-lg bg-slate-50 p-3">
            <p className="text-xs text-slate-500">Threshold {item.threshold.toFixed(2)}</p>
            <p className={`mt-1 text-sm font-semibold ${item.decision === "blocked" ? "text-red-700" : "text-emerald-700"}`}>{item.decision}</p>
            <p className="mt-1 text-xs text-slate-500">{item.detected_categories.length ? item.detected_categories.join(", ") : "No categories detected"}</p>
          </div>
        ))}
      </div>
      <ul className="mt-5 list-disc space-y-1 pl-5 text-xs leading-5 text-slate-500">
        {result.limitations.map((limitation) => <li key={limitation}>{limitation}</li>)}
      </ul>
    </section>
  );
}

function SummaryCard({ label, value }) {
  return <div className="rounded-lg bg-slate-50 p-4"><p className="text-xs text-slate-500">{label}</p><p className="mt-1 font-semibold text-slate-800">{value}</p></div>;
}

function formatMetric(value) {
  return value == null ? "N/A" : `${(value * 100).toFixed(1)}%`;
}
