# ARARE Testing and Reproducibility Guide

This document is the reviewer-facing inventory of ARARE's automated tests,
end-to-end checks, and controlled disruption-repair experiments. It covers what
is verified, how to run each layer, and what the checks do and do not prove.

All commands are run from the repository root unless stated otherwise.

---

## 1. Test layers at a glance

| Layer | Command | What it verifies | Latest recorded result |
|---|---|---|---|
| Backend unit/integration (JUnit 5 + Spring Boot Test, H2 + Flyway) | `mvn test` | Domain rules, services, constraint scoring, solver setup/persistence, exports, imports, disruption graph/BFS, solve-job lifecycle | **241 tests, 35 test classes, 0 failures, 0 errors, 0 skipped** |
| Frontend type-check + production build | `cd frontend && npm ci && npm run build` | TypeScript compilation, imports, bundle generation | **Build succeeded, 2,285 modules transformed** |
| Full end-to-end regression (running backend + PostgreSQL) | `python scripts/e2e-university-test.py --scale small --metrics-out target/e2e-final-metrics-current.json` | Seeded dataset, feasibility gate, generation job, assignments, score explanation, exports, governance, disruption/cancel/retry workflow | **68 passed, 0 failed** on a fresh evaluation database |
| Controlled disruption-repair benchmark | `python scripts/disruption-benchmark.py ...` | Preview latency, impact set, containment, repair time, before/after assignment diff, post-repair feasibility, score-explanation consistency | **50 trials across 2 independent baselines** (44 solver-backed + 6 direct cancellations) |

The backend suite uses the H2 test profile in
`src/test/resources/application.properties` with the committed Flyway
migrations, so `mvn test` does not require PostgreSQL. The end-to-end harness
and the disruption benchmark run against the real Spring Boot application and
PostgreSQL database.

---

## 2. Backend unit and integration tests

### Run

```bash
mvn test
```

Surefire writes per-class XML reports to `target/surefire-reports/TEST-*.xml`.
A machine-readable summary can be produced with:

```bash
python - <<'PY'
import glob, xml.etree.ElementTree as ET
rows = []
for path in glob.glob("target/surefire-reports/TEST-*.xml"):
    root = ET.parse(path).getroot()
    rows.append((root.attrib["name"], int(root.attrib["tests"]),
                 int(root.attrib["failures"]), int(root.attrib["errors"]),
                 int(root.attrib["skipped"])))
print("classes", len(rows), "tests", sum(r[1] for r in rows),
      "failures", sum(r[2] for r in rows), "errors", sum(r[3] for r in rows),
      "skipped", sum(r[4] for r in rows))
PY
```

### Verified baseline

Recorded on the current source tree:

- 35 test classes
- 241 tests
- 0 failures, 0 errors, 0 skipped
- All sources live under `src/test/java/com/arare/`

### Test inventory

| Test class | Tests | Primary coverage |
|---|---:|---|
| `com.arare.exception.GlobalExceptionHandlerTest` | 7 | API error mapping, validation failures, HTTP status/body consistency |
| `com.arare.features.academicterm.AcademicTermTest` | 3 | Academic term domain rules and relationships |
| `com.arare.features.cascadedeletion.CascadeDeletionServiceTest` | 4 | Cascade-delete ordering and dependent-entity cleanup |
| `com.arare.features.classsession.ClassSessionServiceImplTest` | 23 | Session CRUD, teacher/room/timeslot assignment, validation, locking, filtering |
| `com.arare.features.dataimport.CsvEntityTypeTest` | 5 | CSV entity registry, headers, and import ordering metadata |
| `com.arare.features.dataimport.CsvEntityUpserterTest` | 9 | CSV upsert semantics and key matching |
| `com.arare.features.dataimport.CsvImportServiceTest` | 7 | CSV import orchestration and error handling |
| `com.arare.features.dataimport.CsvUtilsTest` | 11 | CSV tokenisation, escaping, and parsing helpers |
| `com.arare.features.dataimport.RelationalCsvExportServiceTest` | 2 | Relational CSV export layout and data integrity |
| `com.arare.features.dataimport.RelationalCsvImportServiceTest` | 5 | Relational CSV import and referential ordering |
| `com.arare.features.department.DepartmentServiceImplTest` | 7 | Department CRUD, uniqueness, and validation |
| `com.arare.features.impact.DependencyGraphBuilderTest` | 1 | Same-day teacher/room/batch dependency graph construction |
| `com.arare.features.impact.DisruptionServiceImplTest` | 8 | Disruption request validation, preview/apply, cancellation path, impacted summaries |
| `com.arare.features.impact.ImpactAnalyzerTest` | 4 | BFS impact closure, seeding rules, locked-node handling |
| `com.arare.features.room.RoomAvailabilityPersistenceTest` | 1 | Room availability persistence and retrieval |
| `com.arare.features.schedule.ExcelExportServiceTest` | 5 | Excel workbook generation and timetable cell content |
| `com.arare.features.schedule.PdfExportServiceTest` | 4 | PDF generation and structural validity |
| `com.arare.features.schedule.ScheduleServiceImplTest` | 23 | Schedule lifecycle, feasibility wiring, validation, governance, partial-resolve orchestration |
| `com.arare.features.schedule.TimetableExportServiceTest` | 4 | Export facade and format selection |
| `com.arare.features.solvejob.SolveJobRecoverySweeperTest` | 2 | Recovery of orphaned queued/running solve jobs |
| `com.arare.features.solvejob.SolveJobServiceTest` | 14 | Job enqueue, state transitions, retries, cancellation, active-job guards |
| `com.arare.features.solver.JpaProblemDataGatewayTest` | 5 | Planning-problem data loading and scope resolution |
| `com.arare.features.solver.OverlapDetectionTest` | 3 | Teacher/room/batch overlap detection helpers |
| `com.arare.features.solver.PreAllocationApplierTest` | 7 | Pre-allocation pinning and room/teacher preservation |
| `com.arare.features.solver.SameDayDensityTest` | 3 | Daily spread/density rules |
| `com.arare.features.solver.ScheduleGenerationIntegrationTest` | 1 | Spring/H2/Flyway/Timefold integration generation path |
| `com.arare.features.solver.SolutionPersisterTest` | 4 | Persistence of feasible and infeasible solutions, score fields |
| `com.arare.features.solver.StandardSessionGeneratorTest` | 4 | Session generation from subjects, offerings, and batch structure |
| `com.arare.features.solver.TimetableConstraintProviderTest` | 31 | Hard/medium/soft constraint scoring, one or more tests per rule group |
| `com.arare.features.solver.UniversityConfigConstraintTest` | 1 | Configuration-dependent constraint behaviour |
| `com.arare.features.subject.SubjectServiceImplUniquenessTest` | 7 | Subject code/name uniqueness and service validation |
| `com.arare.features.subject.SubjectTest` | 2 | Subject domain calculations (weekly hours/chunking) |
| `com.arare.features.subjectoffering.SubjectOfferingServiceImplTest` | 9 | Subject-offering lifecycle and linkage |
| `com.arare.features.teacher.TeacherServiceImplTest` | 8 | Teacher CRUD, qualifications, and validation |
| `com.arare.features.teacherassignment.TeacherAssignmentServiceImplTest` | 7 | Teacher-assignment lifecycle and constraints |

The exact test names and assertions are in the corresponding source files under
`src/test/java/`. The published run had **241 tests**; adding a test should update
this table and the recorded count.

### What unit/integration tests do not cover

- H2/Flyway tests do not reproduce PostgreSQL concurrency, locking, or planner
  behaviour at production scale.
- The Maven suite does not execute the full HTTP/React lifecycle; that is the
  role of the end-to-end harness.
- The solver is time-limited and non-deterministic, so unit tests validate
  scoring and persistence invariants rather than fixed final scores.

---

## 3. Frontend build verification

There is no frontend unit-test runner configured in this repository; the
frontend check is TypeScript type-checking plus a production Vite build:

```bash
cd frontend
npm ci
npm run build        # tsc && vite build
```

Latest recorded result: build succeeded, **2,285 modules transformed**. For a
type-check without bundling:

```bash
cd frontend
npx tsc --noEmit
```

---

## 4. End-to-end university regression harness

Script: `scripts/e2e-university-test.py`

### What it does

Against a running backend on `http://localhost:8080`:

1. Saves the university calendar/configuration (6 days, 8 slots/day with one
   break), creates/finds an institute, and resets derived schedule state.
2. Seeds a complete university through the real import APIs using canonical
   entity order. The `small` profile has **8 departments, 56 subjects, 200
   teachers, 64 batches, 72 rooms, 8 buildings, and 4,000 students**.
3. Resolves department `D01` (8 batches, 500 students, 7 subjects, 20 teachers,
   12 rooms) and runs the feasibility check. The harness adopts the
   backend-recommended solve budget unless `--gen-seconds` is supplied.
4. Submits an asynchronous generation job, polls it to a terminal state, and
   validates the resulting timetable: status/score, session assignment counts,
   independent double-booking checks, batch slot coverage, preferred-free-day
   rules, daily class caps, teacher load limits, and score explanation.
5. Validates CSV/PDF/Excel exports are non-empty and structurally valid;
   exercises governance (activate/archive/unarchive/revalidate), lock/unlock,
   manual assignment suggestions, partial-resolve cancellation/retry, and
   direct cancellation.
6. Optionally writes a metrics JSON for the research evaluation.

The harness drives only public HTTP endpoints and does not patch the
application.

### Run

The database below is an isolated evaluation database. Start the backend
against it first (see `docs/DEVELOPMENT.md` for environment variables):

```bash
createdb arare_eval
export ARARE_DB_URL=jdbc:postgresql://localhost:5432/arare_eval
export ARARE_DB_USERNAME=postgres
export ARARE_DB_PASSWORD=your-password
mvn spring-boot:run
```

In a second terminal:

```bash
python -m pip install requests
python scripts/e2e-university-test.py \
  --scale small \
  --metrics-out target/e2e-final-metrics-current.json
```

Latest recorded run on the `small` profile: **68 passed, 0 failed**,
208 generated sessions, score `0hard/-713medium/-658soft`, feasibility check
210 ms, generation job 596.575 s against a 656 s budget.

### Notes

- The script uses the committed default solve budget recommendation. A solve
  can take several minutes; the `small` profile is not a fast unit test.
- It expects a clean/reproducible evaluation database; run it against
  `arare_eval`, not a production database.
- The script intentionally mutates the generated schedule during governance
  checks. For a clean baseline to use in repair experiments, generate a
  separate pristine schedule (see Section 5).

---

## 5. Controlled disruption-repair benchmark

Script: `scripts/disruption-benchmark.py`

### Purpose

The benchmark measures what happens when the existing partial-repair workflow
receives a disruption on a feasible baseline. It is an experiment harness, not
application code, and it restores the baseline between trials.

### Inputs

- A feasible DRAFT schedule in the running application (for example schedule 2
  from the evaluation database).
- A baseline session snapshot: JSON keyed by session ID containing
  `teacherId`, `roomId`, `timeslotId`, `day`, `subjectId`, `batchId`,
  `sectionId`, `duration`, and `isLocked`. Create it with
  `python scripts/snapshot-baseline.py --schedule 2 --out target/clean-baseline-sessions.json`.
- Optional scenario JSON list (`--scenarios`), each entry
  `{ "name": "...", "request": { ... } }` using the disruption API request
  shape (`type`, optional `affectedEntityId`, optional `date`,
  `description`). Build the paper matrix deterministically from a baseline with
  `python scripts/build-disruption-scenarios.py --schedule 2 --out target/disruption-matrix-scenarios.json`.
- PostgreSQL `psql` access for baseline restoration. The script uses `PSQL`,
  `psql` on `PATH`, or the standard Windows install path
  `C:\Program Files\PostgreSQL\18\bin\psql.exe`; override with `--psql`.
  The database password is read from `ARARE_DB_PASSWORD` (or pass
  `--dbpassword`).

### Controlled procedure per trial

1. Restore every baseline session's teacher/room/timeslot, set
   `is_locked=false`, and reset the schedule to baseline DRAFT status and
   stored score with `score_explanation=NULL`.
2. Clear session locks through the API, then snapshot the before state.
3. Call `POST /schedules/{id}/disruption/preview` and time it.
4. Call `POST /schedules/{id}/disruption/apply` and poll the solve job for
   solver-backed events, or take the direct update path for
   `SESSION_CANCELLED`.
5. Snapshot the after state and compute direct assignment changes, impacted vs
   non-impacted changes, conflicts, schedule status/score, and the structured
   score explanation.
6. Restore the baseline again before the next trial and once at the end.

### Example

```bash
python scripts/snapshot-baseline.py --schedule 2 \
  --out target/clean-baseline-sessions.json
python scripts/build-disruption-scenarios.py --schedule 2 \
  --out target/disruption-matrix-scenarios.json
python scripts/disruption-benchmark.py \
  --schedule 2 \
  --baseline target/clean-baseline-sessions.json \
  --scenarios target/disruption-matrix-scenarios.json \
  --dbname arare_eval \
  --out target/disruption-benchmark-matrix.json
```

The five-trial smoke set is the default when `--scenarios` is omitted. The
paper's full matrix uses 25 scenarios per baseline:
7 teacher unavailability cases, 6 room closures, 6 blocked timeslots, 3
special events, and 3 direct cancellations. The two independent baselines are
in `target/clean-baseline-sessions.json` (Baseline A) and
`target/clean-baseline-B-sessions.json` (Baseline B); the scenario lists are
`target/disruption-matrix-scenarios.json` and
`target/disruption-matrix-B-scenarios.json` from the recorded run.

### Recorded outputs

Local evidence files from the paper run (regenerate with the commands above):

- `target/e2e-final-metrics-current.json` — E2E Run A metrics
- `target/clean-schedule-metrics.json` — Baseline A generation metrics
- `target/clean-schedule-B-metrics.json` — Baseline B generation metrics
- `target/disruption-benchmark-independent.json` — original 5-trial smoke benchmark
- `target/disruption-benchmark-matrix.json` — 25-trial matrix on Baseline A
- `target/disruption-benchmark-matrix-B.json` — 25-trial matrix on Baseline B

Headline numbers from the 50-trial study (44 solver-backed + 6 direct
cancellations):

- **Containment:** 0 non-impacted session changes in all 50 trials.
- **Saturation:** the impacted set equaled all sessions on the affected day in
  all 44 solver-backed trials.
- **Recovery:** 29/44 solver-backed trials returned a hard-feasible DRAFT
  schedule within the 30 s budget; 6/6 direct cancellations completed without a
  solver job.
- **Explanation audit:** hard and medium explanation components matched the
  persisted job score in 44/44 solver-backed trials; recomputed soft scores
  were 33–45 points higher (less negative) than persisted scores, mean 38.3.
- **Churn-term audit:** the moved-session constraint reported 656–672 matches
  per trial on a 208-session timetable (32–40 sessions actually changed),
  because its pairing key is not unique.
- **Baseline B score lifecycle:** generation recorded
  `0hard/-685medium/-643soft`, while the idle schedule later read
  `0hard/-696medium/-1384soft`; after assignments were restored, an explanation
  call returned `-33hard/-685medium/-1315soft` from a prior partial job. Treat
  the assignment snapshot, not the idle schedule score, as the reset object.

### Important caveats

- The benchmark restores state with direct SQL through `psql`; this is a test
  harness convenience, not an application endpoint. It does not clear prior
  solve-job history or all explanation-related side effects, which is why
  cancellation-after-prior-partial-job explanation state must be interpreted
  carefully.
- Solver runs are time-limited and non-deterministic. Identical scenarios can
  produce different residual hard scores or finish in different phases; the
  paper reports single controlled outcomes per scenario plus the observed
  variance rather than treating one run as deterministic.
- The recorded matrix is a single small synthetic department instance across
  two independent baselines, not a multi-institution benchmark. It does not
  establish statistical significance or production-scale performance.
- The direct cancellation path keeps the session row with a cleared timeslot
  and does not rerun the solver; stored schedule score/status are not
  automatically recomputed. This is an observed workflow limitation.

---

## 6. Reproducibility checklist for reviewers

1. Run `mvn test` and inspect `target/surefire-reports/`.
2. Run `cd frontend && npm ci && npm run build`.
3. Create an empty `arare_eval` PostgreSQL database, start the backend, and run
   `python scripts/e2e-university-test.py --scale small --metrics-out target/e2e-final-metrics-current.json`.
4. Generate a clean baseline schedule and snapshot it; keep it untouched for
   repair trials.
5. (Optional, full experiment) Run the 25-scenario matrix on both baselines
   using `scripts/disruption-benchmark.py` and compare the resulting JSONs
   against the headline numbers above.

For setup, API, and domain details see `README.md`, `docs/DEVELOPMENT.md`,
`docs/ARCHITECTURE.md`, `docs/algorithms/IMPACT_ANALYSIS.md`, and
`docs/algorithms/SCHEDULING_SOLVER.md`.
