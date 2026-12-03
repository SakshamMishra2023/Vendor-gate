# IFSC Dataset MICR Coverage Report

- **File:** `data/reference/ifsc/IFSC.csv`
- **Measured on:** 2026-11-30
- **Total IFSC branch records:** 183,214
- **Records with non-empty MICR:** 153,344 (**83.70%**)
- **Records with empty MICR:** 29,870 (16.30%)

## Implication for `R-IN-009`
Because 83.70% of branches carry a 9-digit MICR code, `R-IN-009` (cheque MICR vs branch MICR) is active for most Indian branches. When a branch's MICR column is empty in `IFSC.csv`, `R-IN-009` degrades cleanly to verifying that any high-confidence extracted MICR is structurally valid (9 digits), and never treats missing reference MICR as a FAIL.
