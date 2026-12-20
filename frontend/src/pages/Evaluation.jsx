import { useEffect, useState } from "react";
import { Download, FileText, Play, ShieldCheck } from "lucide-react";

import {
  downloadSecurityEvaluationPdf,
  getSecurityEvaluationStatus,
  startSecurityEvaluation,
} from "../services/api";

export default function Evaluation() {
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
          setError(pollError instanceof Error ? pollError.message : "Could not check evaluation status.");
        }
      }
    };

    timer = window.setTimeout(poll, 1000);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [job?.report_id, job?.status]);

  const runEvaluation = async () => {
    setStarting(true);
    setError("");
    setJob(null);
    try {
      setJob(await startSecurityEvaluation());
    } catch (startError) {
      setError(startError instanceof Error ? startError.message : "Could not start evaluation.");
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

  const isActive = job && ["queued", "running"].includes(job.status);

  return (
    <main className="mx-auto max-w-5xl px-6 py-10">
      <div className="mb-8">
        <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">
          Security Evaluation
        </p>
        <h1 className="mt-2 text-3xl font-bold tracking-tight text-slate-900">
          Prompt Security Evaluation
        </h1>
        <p className="mt-2 max-w-3xl text-sm leading-6 text-slate-500">
          Run all 200 validated v1 prompts through the SecureLLM analyzer, compare the experimental thresholds,
          and download the resulting evaluation report as a PDF.
        </p>
      </div>

      <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm sm:p-8">
        <div className="flex items-start gap-4">
          <div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-xl bg-slate-900">
            <ShieldCheck className="h-6 w-6 text-white" />
          </div>
          <div className="min-w-0 flex-1">
            <h2 className="text-lg font-semibold text-slate-900">Dataset v1 · 200 prompts</h2>
            <p className="mt-1 text-sm leading-6 text-slate-500">
              Measures safe-versus-threat performance and all six security categories at the production threshold
              of 0.70, then compares thresholds from 0.50 to 0.90. Prompt text is excluded from report error lists.
            </p>
            <button
              type="button"
              onClick={runEvaluation}
              disabled={starting || isActive}
              className="mt-5 inline-flex items-center gap-2 rounded-lg bg-slate-900 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-slate-700 disabled:cursor-not-allowed disabled:opacity-50"
            >
              <Play className="h-4 w-4" />
              {starting || isActive ? "Evaluation running…" : "Run evaluation"}
            </button>
          </div>
        </div>
      </section>

      {error && (
        <div role="alert" className="mt-5 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {error}
        </div>
      )}

      {job && (
        <section aria-live="polite" className="mt-6 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          {isActive && (
            <div className="flex items-center gap-3">
              <div className="h-5 w-5 animate-spin rounded-full border-2 border-slate-200 border-t-slate-900" />
              <div>
                <h2 className="font-semibold text-slate-900">Evaluation {job.status}</h2>
                <p className="mt-1 text-sm text-slate-500">The model is analyzing the dataset. This may take a few minutes.</p>
              </div>
            </div>
          )}

          {job.status === "failed" && (
            <div>
              <h2 className="font-semibold text-red-700">Evaluation failed</h2>
              <p className="mt-2 text-sm text-slate-600">{job.error || "The analyzer could not complete the evaluation."}</p>
            </div>
          )}

          {job.status === "completed" && (
            <div className="flex flex-col gap-5 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <div className="flex items-center gap-2">
                  <FileText className="h-5 w-5 text-emerald-600" />
                  <h2 className="font-semibold text-slate-900">Evaluation report is ready</h2>
                </div>
                <p className="mt-2 text-sm text-slate-500">
                  {job.dataset_counts?.total} samples · Accuracy {formatMetric(job.summary?.accuracy)} ·
                  {" "}Precision {formatMetric(job.summary?.precision)} · Recall {formatMetric(job.summary?.recall)} ·
                  {" "}F1 {formatMetric(job.summary?.f1)}
                </p>
              </div>
              <button
                type="button"
                onClick={downloadPdf}
                disabled={downloading}
                className="inline-flex shrink-0 items-center justify-center gap-2 rounded-lg bg-emerald-700 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-emerald-800 disabled:opacity-50"
              >
                <Download className="h-4 w-4" />
                {downloading ? "Preparing PDF…" : "Download PDF"}
              </button>
            </div>
          )}
        </section>
      )}

      <p className="mt-5 text-xs leading-5 text-slate-400">
        Evaluation uses the existing local classifier. The first run may need to download its model. Results from the
        synthetic dataset are a baseline and do not guarantee prompt safety.
      </p>
    </main>
  );
}

function formatMetric(value) {
  return value == null ? "N/A" : `${(value * 100).toFixed(1)}%`;
}
