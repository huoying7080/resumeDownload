---
name: hire66-resume-summary
description: Download, extract, summarize, and score candidate resumes from Hire66/易招聘 share URLs. Use when a user provides a h.hire66.com shareList or notice URL and asks to fetch all resumes, batch-download candidate PDFs, create an Excel/JSON candidate summary, rank candidates, or evaluate fit for product operations, AI product operations, GTM, ToB commercialization, growth operations, or similar hiring workflows.
metadata: {"openclaw":{"requires":{"bins":["python3"]},"homepage":"https://github.com/your-org/hire66-resume-summary-skill"}}
---

# Hire66 Resume Summary

Use this skill to turn an 易招聘/Hire66 share URL into a structured candidate package: downloaded PDFs, extracted/OCR text, JSON, and an Excel workbook with scoring.

## Quick Start

Run the bundled script from this skill directory:

```bash
python3 scripts/hire66_resume_tool.py --url "<Hire66 share URL>" --out "<output-directory>"
```

Default outputs:

- `hire66_candidates.xlsx`: workbook with overview, candidate details, score breakdown, resume excerpts, and run log.
- `hire66_candidates.json`: structured data for reuse.
- `resumes/`: downloaded PDFs and extracted `.txt` files.
- `run_log.txt`: API calls, download status, extraction status, warnings, and failures.

## Workflow

1. Parse the Hire66 URL and validate required query fields: `enterprise_id`, `operator_id`, `ding_share_id`, `mark`, and `status`.
2. Call Hire66 APIs in order:
   - `/apiweb/shareResume/getShareIds`
   - `/apiweb/shareResume/batchIndex`
   - `/apiweb/shareResume/detail`
3. Download each `resume_url` from the detail response.
4. Extract text with `pdfplumber`; when text is too short, OCR with `PyMuPDF` + `tesseract` if available.
5. Score candidates with the default or provided scoring config.
6. Export JSON and/or Excel.

## Options

```bash
python3 scripts/hire66_resume_tool.py \
  --url "<Hire66 URL>" \
  --out "./hire66_output" \
  --config references/scoring_config.example.json \
  --ocr auto \
  --format both \
  --keep-pdf
```

- `--config`: JSON scoring config. Use `references/scoring_config.example.json` as a template.
- `--ocr auto|always|never`: `auto` runs OCR only when PDF text extraction is weak.
- `--format xlsx|json|both`: output format. Default is `both`.
- `--keep-pdf` / `--no-keep-pdf`: keep or delete downloaded PDFs. Default keeps PDFs.
- `--min-text-chars`: minimum extracted characters before OCR fallback. Default is `300`.

## Notes

- The script uses Python standard library HTTP clients, so it does not require `requests`.
- Excel output requires `openpyxl`; if unavailable, use `--format json` or install `openpyxl`.
- OCR is optional. If `tesseract`, `pdfplumber`, or `fitz` is missing, the script logs a warning and continues with available data.
- Candidate names and contact fields are only as complete as the Hire66 API response permits.
