# Production Gate Evidence Collection

Baseline reported: 569 passed, 1 skipped (Windows). This is not a production approval.

## Eight gates

1. worker_fencing: worker lease/token and write-path review
2. cost_guard: settlement/release bypass review
3. provider_billing: independently authenticated provider billing
4. retry_safety: unresolved remote attempt and retry review
5. audit_integrity: chain verification and protected anchor
6. checkpoint_recovery: crash and reconciliation evidence
7. monitoring: tested alerts for stalled jobs and budget anomalies
8. kill_switch: tested prevention of new paid submissions

## Use

Place `render_gate_evidence_collector.py` under `orchestration/` and the test under `tests/`.
Collect file hashes with `EvidenceCollector(project_root).collect({gate: [relative_paths]})`.
Persist via `write_evidence(report, output_path)`; existing reports are not overwritten.

## Security decision

All collected files remain UNVERIFIED. File presence and SHA-256 hashes are provenance snapshots, not security attestations. Decision is NO-GO until independently reviewed operational evidence is obtained and signed or protected outside the project database. No paid provider integration is enabled by this collector.
