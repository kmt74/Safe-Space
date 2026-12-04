SAFE-SPACE / REPORT PACKAGE
Prepared: 2026-12-01 (Asia/Bangkok). Language: Vietnamese.

DELIVERABLES
- report.tex: main report, maximum 10 pages INCLUDING references. No separate cover.
- paper-style.sty: continuous single-column research-paper typography and float layout.
- experiments.tex: separate working plan E0-E8. Do not append to submitted report.
- figures/: vector PDF and PNG charts; overview and safety-boundary diagrams in TikZ.
- fonts/: Charis SIL regular/bold/italic/bold-italic and the SIL Open Font License.
- generated/: table fragments generated from the sanitized snapshot.
- data/evidence.json: selected aggregate evidence, original paths and SHA-256.
- templates/: empty collection schemas; they contain no experimental observations.
- prepare_evidence.py: refresh snapshot from this workspace's historical local evidence.
- create_figures.py: recreate figures/tables entirely offline from the snapshot.
- validate_pdf.py: page count/text/geometry checks and rendered previews.
- package_report.py: package editable sources, fonts/license, snapshot and PDFs.

STATUS AND IMPORTANT EDITORIAL CHOICES
This is a reviewable draft with real historical evidence and explicitly missing gates.
It does NOT claim a new model evaluation, provider benchmark, deployment or CI rerun.
The baseline manifest uses a 15,953-row old test, while the clean protocol has 14,566.
MiniLM contains validation metrics, not final test metrics or full training provenance.
The report deliberately avoids an invalid cross-split model ranking.
The MiniLM build script downloads an external fine-tuned model. Do not describe it as
the group's own fine-tune without training/provenance evidence for that exact bundle.
The model's Jigsaw training overlap also needs to be checked before claiming an
independent Jigsaw test. A checksum alone cannot establish independence.
Do not change frozen thresholds after seeing test performance to improve the table.
The historical LLM pilot has 6 HTTP attempts (4 READY, 1 adapter error, 1 HTTP 503),
plus 1 input blocked before HTTP. This is not a suitability benchmark.
The load result is 100 HTTP sessions / 10 minutes, not a capacity maximum or 100
independent browsers, and did not exercise LLM brief load or concurrent login.

BUILD (PowerShell, FROM REPOSITORY ROOT)
Use XeLaTeX on Overleaf or a local Tectonic installation. The main paper uses bundled
Charis SIL fonts for Charter-like typography with Vietnamese glyph coverage. The
separate experiment plan uses TeX Gyre fonts. No Windows-only fonts are required.

  tectonic -X compile docs/report/report.tex --outdir output/pdf
  tectonic -X compile docs/report/experiments.tex --outdir output/pdf

An equivalent tested build script is:

  .\docs\report\Build-Report.ps1

It discovers the isolated tools under .cache/report-tools and .cache/report-venv
on this workspace, or uses tectonic/python from PATH. It compiles both documents,
creates safespace-report.pdf and safespace-experiments.pdf, and validates page count.
The .cache tool installations are not part of the source package.
After verifying the PDFs, run python docs/report/package_report.py to create
output/pdf/safespace-paper.pdf and output/pdf/safespace-paper-source.zip.

To recreate plots/tables (does NOT call ML/LLM, Docker or an external service):

  python -m pip install -r docs/report/requirements-report.txt
  python docs/report/create_figures.py

The checked-in figures/generated files allow LaTeX-only compilation without Python.
Run prepare_evidence.py only when the original local files exist and you intend to
rebuild the historical snapshot. It never reads .env, admin.txt, raw user posts or
raw request logs; its allowlist contains aggregate metrics and source hashes.

OVERLEAF
Upload the contents of docs/report together, preserving figures/, generated/ and fonts/.
Set compiler to XeLaTeX. Choose report.tex as main document (experiments.tex separately).
The downloadable ZIP has a latex/ folder with those sources and pdf/ with previews.

PAPER DESIGN REFERENCE
The revised report uses a single column, 11-point serif body, bold opening abstract,
compact black headings, thin running rules, natural float placement, booktabs tables
and restrained technical figures. It follows the visual direction of the reference
https://arxiv.org/pdf/2509.21825 (design reference only, not a technical source for
Safe-Space). It does not copy the paper's text, figures, Google logo or author identity.
XCharter in the reference lacks required Vietnamese glyphs in the available bundle;
Charis SIL is bundled as a compatible serif alternative. OFL.txt is included.
There are no forced per-section page breaks. The revised report currently has 9
pages including references; the limit remains 10 after future evidence updates.

AFTER THE GROUP RUNS EXPERIMENTS
1. Follow experiments.pdf; pre-register datasets, rubric, quotas, stop rules, versions.
2. Keep each run in a NEW directory. Never overwrite historical output to hide FAIL.
3. Fill the collection schemas below; store raw case content and participant data
   outside Git with appropriate access. Only anonymized aggregates belong in report.
4. Update evidence.json with sources and hashes, then recreate plots/tables.
5. Replace the corresponding draft table rather than appending pages beyond 10.
6. Recompile and inspect every page. Change title/footnote from draft to final only
   after the group reviews the evidence and the outstanding acceptance statements.

COLLECTION SCHEMAS
templates/llm_cases.csv
  One logical case per row, frozen before final run. comment_ref/policy_ref point to
  access-controlled case files; store hashes to prevent accidental edits.
templates/llm_attempts.csv
  One actual provider HTTP attempt per row. A pre-HTTP block has http_attempted=false,
  status blank and its own terminal outcome; do not count it in HTTP attempt rates.
  case_id + logical_request_id identify retries. Missing usage/cost stays blank (N/A).
templates/llm_ratings.csv
  One rater's independent score per brief; 0/1/2 dimensions; true/false critical error.
  Preserve original ratings and adjudication separately. Suitability definition is
  proposed in experiments.tex and must be agreed BEFORE the final evaluation.
templates/safety_cases.csv
  Paired attack/benign and on/off observations, with a synthetic canary and known
  PII spans stored only in the access-controlled case file. No real credentials.
templates/user_study.csv
  One participant/case/condition observation. Pseudonymous IDs only. Distinguish
  LLM wait and active review time; assignment group carries A/B order.
templates/operations_runs.csv
  One recovery drill. Define failure and verification timestamps, include off-site
  download, and record the size/topology represented by the observation.
templates/run_manifest.json
  Fill release identity and run parameters. Null means missing, never verified.

FIGURES TO ADD WHEN EVIDENCE EXISTS
- Paired test metrics and per-label recall/FN/support with confidence intervals.
- Recall-review operating curve from VALIDATION only, with chosen point marked.
- LLM delivery/validity/suitability/end-to-end outcomes and independent ratings.
- Safety on/off table including benign false block and PII span precision/recall.
- Routing-vs-load plot with repeated runs, if capacity/soak is tested.
- Participant-paired manual/assisted review time and decision-quality plot.
Do not fabricate a CDF from aggregate p50/p95/p99; it requires individual observations.
Do not add statistical error bars to the single historical load run as if replicated.

COURSE SOURCES READ
Six public PDFs from the user's Lectures Drive folder were read and matched:
Lec-1: From Models to AI-Enabled Systems (55 pages).
Lec-2: Requirements, Value, and Risk (47 pages).
Lec-3: Architecture / Quality Attributes (33 pages).
Lec-4v2: Data Quality Engineering (25 pages).
Lec-5v3: Model Quality and Behavioral Testing (9 pages).
Lec-6: Testing and Experimenting at System Level (8 pages).
Lecture PDFs are not redistributed in this package. Source links are in report.tex.
The book is cited as Christian Kaestner, Machine Learning in Production: From Models
to Products, MIT Press 2025, https://mlip-cmu.github.io/book/index.html.

SCOPE OF THIS WORK
Only report sources/artifacts were created. No application code, model thresholds,
user database, credentials, containers, deployment or production configuration changed.
