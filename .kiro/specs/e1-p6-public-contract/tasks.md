# E1-P6 Tasks

- [x] T1 Spec committed.
- [x] T2 Failing unit tests and integration tests; red N1 recorded.
- [x] T3 `build_reply` and the single reply shape across tools and `hap.decide`.
- [x] T4 Closed input validation with shared schemas.
- [x] T5 BOM through `hap.bom` in the real transport.
- [ ] T6 N1 green; tag `e1-p6-close`; N1 files, report and final bundle verified.

## Amendment P8: the published contract declares the catalog

Commit order: spec, RED (tag `e1-p8-red`), change, task marks (tag `e1-p8-close`).

- [x] T7 Catalog in the published `request_operation` contract (R13)
  - [x] T7.1 RED: `tests/unit/test_catalog_contract.py` and `tests/integration/test_catalog_contract.py`
  - [x] T7.2 Derive `REQUEST_OPERATION_SCHEMA` from `CATALOG` in `tools.py` and the tool description in `main.py`
