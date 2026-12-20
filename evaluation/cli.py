"""Command-line entry point for SecureLLM prompt evaluation."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
API_GATEWAY = REPOSITORY_ROOT / "api-gateway"
if str(API_GATEWAY) not in sys.path:
    sys.path.insert(0, str(API_GATEWAY))

from evaluation.config import DEFAULT_DATASET_VERSION, REGISTERED_DATASETS
from evaluation.dataset_loader import DatasetError
from evaluation.reports import write_reports
from evaluation.runner import evaluate_dataset


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate SecureLLM prompt security detectors.")
    parser.add_argument("--version", choices=sorted(REGISTERED_DATASETS),
                        default=DEFAULT_DATASET_VERSION)
    parser.add_argument("--output-dir", type=Path,
                        default=REPOSITORY_ROOT / "reports" / "evaluation")
    parser.add_argument("--include-prompts", action="store_true",
                        help="Include prompt text in error analysis (default: redact).")
    args = parser.parse_args(argv)
    try:
        print(f"Validating dataset {args.version}...", flush=True)
        report = evaluate_dataset(args.version, include_prompts=args.include_prompts)
        print(f"Evaluated {report['dataset_counts']['total']} samples using {report['model_identifier']}.")
        print(f"Production threshold {report['production_threshold']:.2f}: "
              f"accuracy={report['production']['overall']['accuracy']} "
              f"precision={report['production']['overall']['precision']} "
              f"recall={report['production']['overall']['recall']} "
              f"F1={report['production']['overall']['f1']}")
        paths = write_reports(report, args.output_dir)
    except ImportError as error:
        parser.exit(
            1,
            "Evaluation requires the gateway ML dependencies. Install them with "
            f"`python -m pip install -r api-gateway/requirements.txt`. Details: {error}\n",
        )
    except (DatasetError, ValueError, OSError) as error:
        parser.exit(1, f"Evaluation failed: {error}\n")
    print("Reports generated:")
    print(f"  JSON:     {paths['json']}")
    print(f"  Markdown: {paths['markdown']}")
    print(f"  PDF:      {paths['pdf']}")
    print(f"Open the PDF with: Start-Process '{paths['pdf']}'")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
