# Audit before release

Date: 27-Dec-2026. Done by the author of the code with tricky input, so it is **not an
independent review**.

## Defects found and fixed
| Level | Defect | Fix |
|---|---|---|
| High | A run after with no queries counted as an improvement and passed CI | `incomplete`, exit 2 |
| High | Skipped or unreadable queries after could hide a regression | `incomplete`, exit 2 |
| High | Odoo's default profile name put a full local path in reports | removed when loading |
| High | URL parameters in profile names (tokens) went into reports | removed when loading |
| Medium | A new workload with N+1 passed `compare` | checked and reported |
| Medium | Runs without a record count were silently not judged | judged apart |
| Medium | Byte strings that are not UTF-8 all got one fingerprint | reported as unreadable |
| Medium | A 5 MB string in SQL used about 900 MB of memory | token rules rewritten |
| Low | A very long number in a file name crashed | ignored |

Each has a test in `tests/unit/test_audit.py`.

## Known and not fixed
- Two identical loops in one function give one finding; removing one is not listed as resolved.
  The query count still changes.
- A lookup per record with repeating values is reported only as a repeated query.
- Profiles do not record versions or data set, so `compare` cannot check they match.
- 1,00,000 queries need about 700 MB.

## Install
Wheel built from the repository files, installed in a new environment, run outside the project:
`--version`, `analyze` and `compare` worked. No run-time dependency. In a clean copy 184 tests
passed and 3 were skipped (they need local profiler samples).

## Not done
CI passed on GitHub (Linux, Python 3.12) on 27-Dec-2026, run 1, commit `ff2eab1`. Not tested
on Windows, on other Python versions, by another developer, or on a large real application.

## Release view
| Use | Ready? |
|---|---|
| Your own development | yes, check findings by hand |
| Public experimental release | not yet: review the planning notes in `docs/`, get another developer to try it |
| Production diagnosis | no |
