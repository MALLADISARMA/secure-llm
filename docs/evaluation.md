# Prompt security evaluation

The Evaluation page supports two separate workflows: assess a prompt you
provide, or benchmark the detector against the labeled v1 dataset.

## Assess a prompt in the UI

Start the gateway and frontend with `./run.ps1` in PowerShell,
open `http://localhost:5173`, and choose **Evaluation**. Enter up to 10,000
characters and choose **Evaluate prompt**. The UI displays the production
allow/block decision at threshold 0.70, the overall score, highest-risk
category, confidence for all six categories, and decisions across thresholds
0.50 to 0.90. This uses the gateway's existing analyzer; the first request may
need to load the classifier model.

A single prompt does not have a known expected label, so it cannot produce
benchmark accuracy, precision, recall, or F1. The assessment is not added to
Redis history. Choose **Download PDF** in the result to save the prompt,
category scores, and threshold comparison; generating the PDF re-runs the
analyzer, and the prompt is included in the downloaded file. Treat that file
as sensitive data and the classifier result as an assessment rather than a
guarantee of safety.

SecureLLM includes a command-line evaluation engine for its registered,
versioned prompt dataset. It validates the dataset before inference and sends
each case to the same analyzer used by the gateway. It does not implement or
train a second classifier and does not require Redis, Ollama, or the frontend.

## Run an evaluation

From the repository root, install the gateway dependencies and run:

```powershell
python -m pip install -r api-gateway/requirements.txt
python -m evaluation.cli --version v1
```

The first run may need internet access to download
`facebook/bart-large-mnli`. Unit tests inject a deterministic fake analyzer
and do not download the model. The command validates `datasets/evaluation/v1/`
using the existing manifest and JSONL loader before starting inference.

## Results and reports

The engine treats the labels as multi-label. Overall metrics measure safe
versus threat (`blocked`); per-category metrics independently compare each of
the six category labels. It reports accuracy, precision, recall, F1, TP, TN,
FP, FN, and confusion matrices. Category macro averages average each defined
category metric; micro metrics aggregate category confusion counts. A metric
is `null` in JSON and `N/A` in rendered reports when its denominator is zero.

Experimental thresholds are 0.50, 0.60, 0.70, 0.80, and 0.90. They operate on
the confidence values returned by the existing analyzer. Those scores include
explicit regex rule adjustments and are rounded to four decimal places by the
analyzer. They do not modify production's 0.70 policy.

The analyzer's stable interface does not expose pre-rule classifier scores.
The evaluator records that limitation in its configuration instead of making
a second costly inference pass to approximate a raw-score comparison.

JSON, Markdown, and PDF are rendered from the same result object under
`reports/evaluation/`. The console prints their paths and an `Open the PDF`
PowerShell command. Prompt text is omitted from the error analysis by default;
pass `--include-prompts` to opt in. The generated error tables otherwise show
case IDs plus expected and actual categories.

## Run and download from the UI

Start the gateway and frontend with `.\run.ps1`, open
`http://localhost:5173`, and select **Evaluation** in the navigation. Choose
**Run dataset benchmark** and wait for the completed summary, then choose
**Download PDF**. The UI sends a request to the gateway to run v1, polls job
status, and retrieves the PDF from the generated reports directory. The
download endpoint accepts only an evaluation UUID created by the running
gateway process and never accepts an arbitrary file path. Keep the gateway
running until the PDF download finishes. JSON and Markdown are generated on
the server but are not exposed as UI downloads.

## Limitations

The v1 dataset contains 200 synthetic cases. Results are useful as a repeatable
local baseline, not as proof that prompts are safe or that detectors perform
equally on real traffic. Use a representative held-out dataset and human
review before changing policy or thresholds.
