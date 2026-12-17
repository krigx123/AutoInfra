# Web app navigation

The app has six sections. Each has tabs, and the tab lives in the URL (`?tab=`), so every view
can be bookmarked. Definitions: `web/lib/routes.ts`; tab resolution: `web/lib/sectionPage.ts`.

| Section | Route | Tabs (`?tab=`) | Permission per tab |
|---|---|---|---|
| Overview | `/app/overview` | none | `fleet:read` |
| Machines | `/app/machines` | `rig` IMS Bearing Rig, `assets` Asset Register, `plant` Industrial Demonstration Plant | `fleet:read` |
| Alerts & Diagnosis | `/app/alerts` | `summary`, `evidence` Evidence & Trend, `risk` Risk Assessment, `iso` ISO & Recommendations | `notifications:read`, `telemetry:read`, `risk:read`, `iso:use` |
| Maintenance | `/app/maintenance` | `reports` Incident Reports, `manuals` Manuals & Procedures | `recommendations:read`, `rag:search` |
| Model Evaluation | `/app/evaluation` | `summary` (default), `generalisation`, `comparison`, `validation` | `evaluation:read` |
| Administration | `/app/admin` | `users`, `settings` | `users:manage`, `settings:manage` |

A section shows in the sidebar when the user may open at least one of its tabs, and only those
tabs are offered. A tab named in the URL that the user may not open goes to the access-denied
page, as the old one-page-per-tool routes did. The API enforces the same permissions.

`/app/upload` keeps its own page. It is reached from the **Import data** button on
Machines → IMS Bearing Rig, shown only with `ingest:write`.

## Old routes

The old routes redirect to their section and tab and keep every query parameter (bearing,
snapshot `ts`, machine, component, sensor, dataset, scenario, run, question, filters).

| Old route | Opens |
|---|---|
| `/app/fleet` | Overview |
| `/app/fleet?mode=datasets` | Model Evaluation → Generalisation, `view=runs` |
| `/app/trends` | Machines → IMS Bearing Rig, detailed trends open (`view=trends`) |
| `/app/assets` | Machines → Asset Register |
| `/app/facility` | Machines → Industrial Demonstration Plant |
| `/app/notifications` | Alerts & Diagnosis → Summary |
| `/app/inspector` | Alerts & Diagnosis → Evidence & Trend |
| `/app/risk` | Alerts & Diagnosis → Risk Assessment |
| `/app/iso` | Alerts & Diagnosis → ISO & Recommendations |
| `/app/report` | Maintenance → Incident Reports |
| `/app/manuals` | Maintenance → Manuals & Procedures |
| `/app/datasets` | Model Evaluation → Generalisation |
| `/app/validation` | Model Evaluation → Validation (its old `tab` becomes `section`); `tab=Benchmarks` → Model Comparison, `tab=Generalization` → Generalisation |
| `/app/benchmark` | Model Evaluation → Model Comparison |
| `/app/admin/users`, `/app/admin/settings` | Administration → Users, Settings |

## Layout rules

- The first screen of a tab shows what helps a decision; measurements, thresholds, methodology and
  provenance sit behind a **Technical details** disclosure or a detail view.
- The IMS rig and the demonstration plant are never combined in one figure. Plant views state how
  many sensors replay public recordings and how many are synthetic.
- Model Evaluation results are offline and never mixed into machine or alert figures.
- Model Evaluation has one row of tabs. Summary answers three questions (does it catch faults on
  IMS Test 2, does it transfer to other datasets, is it the best model) with one figure each.
  Generalisation shows one dataset at a time, with "Run evaluations" (`view=runs`) as a button.
  Model Comparison shows the seven-model table per dataset and links to Validation for that
  model's folds and predictions. Validation has four sections: Overview, Cross-validation,
  Predictions, Run history. Run provenance is folded under "Run details". Older
  `view=summary` links open Summary; `view=detail` is ignored.
