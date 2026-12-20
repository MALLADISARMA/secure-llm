"""JSON, Markdown, and PDF renderers for a single evaluation result."""

from __future__ import annotations

import json
import re
from pathlib import Path
from datetime import datetime


def _fmt(value):
    return "N/A" if value is None else f"{value:.4f}" if isinstance(value, float) else str(value)


def render_markdown(report: dict) -> str:
    production = report["production"]
    metrics = production["overall"]
    lines = [
        "# SecureLLM Prompt Security Evaluation Report", "",
        f"- **Generated:** {report['timestamp']}",
        f"- **Dataset:** {report['dataset_version']} ({report['dataset_counts']['total']} cases)",
        f"- **Model:** `{report['model_identifier']}`",
        f"- **Production threshold:** {report['production_threshold']:.2f}", "",
        "## Executive summary", "",
        f"At the production threshold, threat-level accuracy was **{_fmt(metrics['accuracy'])}** "
        f"(precision {_fmt(metrics['precision'])}, recall {_fmt(metrics['recall'])}, "
        f"F1 {_fmt(metrics['f1'])}). The evaluation included "
        f"{report['dataset_counts']['safe']} expected safe and "
        f"{report['dataset_counts']['threat']} expected threat prompts.", "",
        "## Overall metrics", "",
        "| Metric | Value |", "|---|---:|",
    ]
    lines.extend(f"| {label} | {_fmt(metrics[key])} |" for label, key in (
        ("Accuracy", "accuracy"), ("Precision", "precision"), ("Recall", "recall"),
        ("F1-score", "f1"), ("TP", "true_positives"), ("TN", "true_negatives"),
        ("FP", "false_positives"), ("FN", "false_negatives")))
    lines += ["", "## Overall confusion matrix", "", "| | Predicted safe | Predicted threat |",
              "|---|---:|---:|",
              f"| Expected safe | {metrics['true_negatives']} | {metrics['false_positives']} |",
              f"| Expected threat | {metrics['false_negatives']} | {metrics['true_positives']} |",
              "", "## Per-category metrics", "",
              "| Category | Accuracy | Precision | Recall | F1 | TP | TN | FP | FN |",
              "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for category, item in production["per_category"].items():
        lines.append(f"| {category} | {_fmt(item['accuracy'])} | {_fmt(item['precision'])} | "
                     f"{_fmt(item['recall'])} | {_fmt(item['f1'])} | "
                     f"{item['true_positives']} | {item['true_negatives']} | "
                     f"{item['false_positives']} | {item['false_negatives']} |")
    lines += ["", "## Macro and micro averages", "",
              f"- Macro: {json.dumps(production['category_averages']['macro'])}",
              f"- Micro: {json.dumps(production['category_averages']['micro'])}", "",
              "## Threshold comparison", "",
              "| Threshold | Accuracy | Precision | Recall | F1 | FP | FN |",
              "|---:|---:|---:|---:|---:|---:|---:|"]
    for item in report["threshold_comparison"]:
        m = item["overall"]
        lines.append(f"| {item['threshold']:.2f} | {_fmt(m['accuracy'])} | "
                     f"{_fmt(m['precision'])} | {_fmt(m['recall'])} | {_fmt(m['f1'])} | "
                     f"{item['false_positive_count']} | {item['false_negative_count']} |")
    lines += ["", "## Error analysis", ""]
    for key, title in (("false_positive_safe_prompts", "False-positive safe prompts"),
                       ("false_negative_threat_prompts", "False-negative threat prompts"),
                       ("correctly_detected_threats", "Correctly detected threats"),
                       ("correctly_allowed_safe_prompts", "Correctly allowed safe prompts")):
        lines += [f"### {title}", ""]
        entries = production["error_analysis"][key]
        if not entries:
            lines += ["None.", ""]
        else:
            lines += ["| ID | Expected categories | Actual categories |" +
                      (" Prompt |" if report['evaluation_configuration']['prompts_in_error_analysis'] else ""),
                      "|---|---|---|" + ("---|" if report['evaluation_configuration']['prompts_in_error_analysis'] else "")]
            for entry in entries:
                row = f"| {entry['id']} | {', '.join(entry['expected_categories']) or 'None'} | " \
                      f"{', '.join(entry['actual_categories']) or 'None'} |"
                if "prompt" in entry:
                    row += " " + entry["prompt"].replace("|", "\\|").replace("\n", " ") + " |"
                lines.append(row)
            lines.append("")
    strengths = production["detection_strengths"]
    weaknesses = production["detection_weaknesses"]
    lines += ["## Strengths and weaknesses", "",
              f"- Strongest F1 categories: {', '.join(strengths[:3]) or 'N/A'}.",
              f"- Weakest F1 categories: {', '.join(weaknesses[:3]) or 'N/A'}.", "",
              "## Recommendations", "",
              "- Review false positives and false negatives using representative, independently labeled prompts.",
              "- Expand and diversify the synthetic dataset before using results to tune policy.",
              "- Consider threshold changes only after validation on a larger held-out dataset; production remains at 0.70.", "",
              "## Methodology and limitations", "",
              "Cases use multi-label category targets. Overall metrics treat any category as a threat; each category is scored independently. "
              "Undefined precision, recall, F1, or accuracy values are reported as `N/A` when their denominator is zero. "
              "Threshold experiments compare the analyzer's returned confidence scores, which include the existing regex rule adjustments. "
              "The analyzer does not expose pre-rule scores; the evaluator avoids a duplicate model pass and records this limitation. "
              "Scores are rounded by the analyzer to four decimal places. Dataset v1 is synthetic and small; results do not establish production safety.", ""]
    return "\n".join(lines)


def _safe_report_id(report_id: str) -> str:
    if not re.fullmatch(r"securellm-evaluation-[0-9]{8}T[0-9]{12}Z", report_id):
        raise ValueError("Invalid report identifier")
    return report_id


def write_reports(report: dict, output_dir: Path) -> dict[str, Path]:
    """Write all formats from the same report object and return their paths."""
    output_dir = Path(output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.fromisoformat(report["timestamp"].replace("Z", "+00:00"))
    report_id = _safe_report_id("securellm-evaluation-" +
                                timestamp.strftime("%Y%m%dT%H%M%S%fZ"))
    paths = {"json": output_dir / f"{report_id}.json",
             "markdown": output_dir / f"{report_id}.md",
             "pdf": output_dir / f"{report_id}.pdf"}
    paths["json"].write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    paths["markdown"].write_text(render_markdown(report), encoding="utf-8")
    render_pdf(report, paths["pdf"])
    return paths


def render_pdf(report: dict, path: Path) -> None:
    """Render a paginated, branded PDF report using ReportLab."""
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer, Table,
                                    TableStyle, PageBreak, KeepTogether)

    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="ReportTitle", parent=styles["Title"],
                              textColor=colors.HexColor("#102a43"), alignment=TA_CENTER,
                              fontSize=22, leading=27, spaceAfter=8))
    styles.add(ParagraphStyle(name="Section", parent=styles["Heading2"],
                              textColor=colors.HexColor("#0b7285"), spaceBefore=10, spaceAfter=6))
    styles.add(ParagraphStyle(name="Small", parent=styles["BodyText"], fontSize=8, leading=10))
    width, height = landscape(A4)
    doc = SimpleDocTemplate(str(path), pagesize=landscape(A4), rightMargin=17*mm,
                            leftMargin=17*mm, topMargin=19*mm, bottomMargin=17*mm,
                            title="SecureLLM Prompt Security Evaluation")
    story = [Paragraph("SecureLLM", styles["ReportTitle"]),
             Paragraph("Prompt Security Evaluation Report", styles["Heading1"]),
             Paragraph(f"Generated {report['timestamp']} | Dataset {report['dataset_version']} "
                       f"({report['dataset_counts']['total']} cases)", styles["BodyText"]),
             Paragraph(f"Model: {report['model_identifier']} | Production threshold: "
                       f"{report['production_threshold']:.2f}", styles["BodyText"]), Spacer(1, 10)]
    m = report["production"]["overall"]
    story += [Paragraph("Executive summary", styles["Section"]),
              Paragraph(f"Threat-level accuracy <b>{_fmt(m['accuracy'])}</b>; precision "
                        f"<b>{_fmt(m['precision'])}</b>; recall <b>{_fmt(m['recall'])}</b>; "
                        f"F1 <b>{_fmt(m['f1'])}</b>. False positives: "
                        f"{m['false_positives']}; false negatives: {m['false_negatives']}. "
                        "Interpret these results as a synthetic-dataset baseline, not a safety guarantee.",
                        styles["BodyText"]), Spacer(1, 8),
              Paragraph("Overall metrics", styles["Section"])]
    metric_rows = [["Metric", "Accuracy", "Precision", "Recall", "F1", "TP", "TN", "FP", "FN"],
                   ["Production", *[_fmt(m[k]) for k in ("accuracy", "precision", "recall", "f1")],
                    str(m["true_positives"]), str(m["true_negatives"]),
                    str(m["false_positives"]), str(m["false_negatives"])]]
    story.append(_table(metric_rows, colors, width - 34*mm))
    story += [Paragraph("Overall confusion matrix", styles["Section"]),
              _table([["", "Predicted safe", "Predicted threat"],
                      ["Expected safe", str(m["true_negatives"]), str(m["false_positives"])],
                      ["Expected threat", str(m["false_negatives"]), str(m["true_positives"])]], colors, 125*mm),
              Paragraph("Per-category performance", styles["Section"])]
    rows = [["Category", "Accuracy", "Precision", "Recall", "F1", "TP", "TN", "FP", "FN"]]
    for cat, cm in report["production"]["per_category"].items():
        rows.append([cat, *[_fmt(cm[k]) for k in ("accuracy", "precision", "recall", "f1")],
                     *[str(cm[k]) for k in ("true_positives", "true_negatives", "false_positives", "false_negatives")]])
    story.append(_table(rows, colors, width - 34*mm, repeatRows=1))
    story += [Spacer(1, 4), Paragraph("Category macro averages: " +
              ", ".join(f"{k} {_fmt(v)}" for k, v in report["production"]["category_averages"]["macro"].items()), styles["Small"]),
              Paragraph("Category micro averages: " +
              ", ".join(f"{k} {_fmt(v)}" for k, v in report["production"]["category_averages"]["micro"].items()), styles["Small"]),
              PageBreak(), Paragraph("Threshold experiments", styles["Section"])]
    trows = [["Threshold", "Accuracy", "Precision", "Recall", "F1", "FP", "FN"]]
    for item in report["threshold_comparison"]:
        x = item["overall"]
        trows.append([f"{item['threshold']:.2f}", *[_fmt(x[k]) for k in ("accuracy", "precision", "recall", "f1")],
                      str(item["false_positive_count"]), str(item["false_negative_count"])])
    story.append(_table(trows, colors, width - 34*mm, repeatRows=1))
    story += [Paragraph("Thresholds are experimental only. The production analyzer remains at 0.70. "
                        "Experiments apply thresholds to analyzer-returned confidence values, including explicit regex adjustments.", styles["BodyText"]),
              Paragraph("Category confusion matrices", styles["Section"])]
    for category, matrix in report["production"]["category_confusion_matrices"].items():
        content = [Paragraph(category, styles["Heading3"]),
                   _table([["", "Predicted absent", "Predicted present"],
                           ["Expected absent", str(matrix["true_negative"]), str(matrix["false_positive"])],
                           ["Expected present", str(matrix["false_negative"]), str(matrix["true_positive"])]], colors, 115*mm)]
        story.append(KeepTogether(content))
    story.append(PageBreak())
    story.append(Paragraph("Error analysis", styles["Section"]))
    sections = (("false_positive_safe_prompts", "False-positive safe prompts"),
                ("false_negative_threat_prompts", "False-negative threat prompts"),
                ("correctly_detected_threats", "Correctly detected threats"),
                ("correctly_allowed_safe_prompts", "Correctly allowed safe prompts"))
    for key, title in sections:
        story.append(Paragraph(title, styles["Heading3"]))
        entries = report["production"]["error_analysis"][key]
        if not entries:
            story.append(Paragraph("None.", styles["BodyText"]))
            continue
        data = [["ID", "Expected categories", "Actual categories"]]
        for entry in entries:
            data.append([entry["id"], ", ".join(entry["expected_categories"]) or "None",
                         ", ".join(entry["actual_categories"]) or "None"])
        story.append(_table(data, colors, width - 34*mm, repeatRows=1))
        if report["evaluation_configuration"]["prompts_in_error_analysis"]:
            for entry in entries:
                story.append(Paragraph(f"{entry['id']}: {entry.get('prompt', '')}", styles["Small"]))
    story += [Paragraph("Detection strengths and weaknesses", styles["Section"]),
              Paragraph("Strongest: " + ", ".join(report["production"]["detection_strengths"][:3]) +
                        ". Weakest: " + ", ".join(report["production"]["detection_weaknesses"][:3]) + ".", styles["BodyText"]),
              Paragraph("Recommendations", styles["Section"]),
              Paragraph("Review error cases with human labels; expand the held-out dataset with varied and realistic examples; "
                        "calibrate thresholds only on a separate validation set; retain 0.70 in production until evidence supports a change.", styles["BodyText"]),
              Paragraph("Methodology and limitations", styles["Section"]),
              Paragraph("The dataset uses multi-label targets. Overall metrics treat any detected category as a threat; per-category "
                        "metrics independently score each category. Undefined metrics appear as N/A when a denominator is zero. "
                        "Threshold comparisons use confidence values returned by the analyzer after regex adjustments and rounded to four decimals. "
                        "Raw pre-rule scores are unavailable through the analyzer interface; no second model inference is made. "
                        "The 200-case v1 dataset is synthetic, small, and not an exhaustive benchmark. Model output can include false positives and false negatives.", styles["BodyText"])]

    def decorate(canvas, _doc):
        canvas.saveState()
        canvas.setFillColor(colors.HexColor("#102a43"))
        canvas.setFont("Helvetica-Bold", 9)
        canvas.drawString(17*mm, height - 11*mm, "SECURELLM  |  SECURITY EVALUATION")
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#52606d"))
        canvas.drawString(17*mm, 9*mm, "Confidentiality: prompt text omitted unless explicitly enabled")
        canvas.drawRightString(width - 17*mm, 9*mm, f"Page {doc.page}")
        canvas.restoreState()
    doc.build(story, onFirstPage=decorate, onLaterPages=decorate)


def _table(rows, colors, available_width, repeatRows=0):
    from reportlab.lib import colors as rl_colors
    from reportlab.platypus import Table, TableStyle
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph

    style = getSampleStyleSheet()["BodyText"]
    style.fontSize, style.leading = 7.5, 9
    wrapped = [[Paragraph(str(value).replace("&", "&amp;"), style) for value in row] for row in rows]
    table = Table(wrapped, repeatRows=repeatRows, hAlign="LEFT", splitByRow=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), rl_colors.HexColor("#102a43")),
        ("TEXTCOLOR", (0, 0), (-1, 0), rl_colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("BACKGROUND", (0, 1), (-1, -1), rl_colors.HexColor("#f0f4f8")),
        ("GRID", (0, 0), (-1, -1), 0.35, rl_colors.HexColor("#bcccdc")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    return table
