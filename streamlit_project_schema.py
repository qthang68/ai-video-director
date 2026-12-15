"""V3.0-A5 Project Schema Manager panel for AI Video Director.

Standalone component: import show_project_schema_manager and call it with a
trusted project Path from the existing project selector. No automatic writes.
"""
from __future__ import annotations

from pathlib import Path

import streamlit as st

from core.project_schema import ProjectRepository, ProjectSchemaError
from core.safe_migration import SafeMigrationService


def show_project_schema_manager(project: str | Path, *, allow_writes: bool = False) -> None:
    """Render schema status, validation, preview and journal history.

    Destructive controls are disabled unless allow_writes=True; even then,
    users must type a project-specific confirmation and press an action button.
    Never calls migrate(..., dry_run=False) or rollback(..., dry_run=False)
    without both gates. Intended for a trusted project path, not user input.
    """
    project = Path(project)
    repo = ProjectRepository()
    service = SafeMigrationService()
    st.subheader("Project Schema Manager V3")
    st.caption(f"Project: {project.name}")

    try:
        has_v3 = (project / "project_v3.json").is_file()
        st.write("Schema:", "V3 (project_v3.json)" if has_v3 else "Legacy V2 (compatibility mode)")
        report = repo.validate(project)
        if report.valid:
            st.success("Project schema validation passed")
        else:
            for error in report.errors:
                st.error(f"Schema validation: {error}")
        for warning in report.warnings:
            st.warning(warning)
    except (ProjectSchemaError, OSError, ValueError) as exc:
        st.error(f"Project schema unavailable: {exc}")
        return

    st.markdown("#### Migration dry run")
    if st.button("Preview V3 migration", key=f"schema_preview_{project.name}"):
        try:
            if has_v3:
                st.info("Project V3 already exists; migration is unnecessary.")
            else:
                preview = service.migrate(project, dry_run=True)
                st.json(preview.document if hasattr(preview, "document") else repo.load(project))
                for warning in preview.warnings:
                    st.warning(warning)
                st.success("Dry run complete. No files were written.")
        except (ProjectSchemaError, OSError, ValueError) as exc:
            st.error(f"Dry run failed: {exc}")

    st.markdown("#### Migration history")
    try:
        records = service.inspect(project)
    except (ProjectSchemaError, OSError, ValueError) as exc:
        st.error(f"Cannot read migration history: {exc}")
        records = []
    if records:
        st.dataframe(records, hide_index=True)
    else:
        st.info("No migration history found")

    if not allow_writes:
        st.info("Read-only mode. Migration and rollback actions are disabled.")
        return

    st.markdown("#### Controlled changes")
    st.warning("Write operations affect only V3 metadata, but always back up your project first.")
    if not has_v3 and report.valid:
        expected = f"MIGRATE {project.name}"
        with st.form(key=f"schema_migrate_form_{project.name}"):
            confirmation = st.text_input(f"Type {expected} to create project_v3.json")
            submitted = st.form_submit_button("Execute V3 migration")
        if submitted:
            if confirmation != expected:
                st.error("Migration confirmation does not match")
            else:
                try:
                    outcome = service.migrate(project, dry_run=False)
                    st.success(f"Migration committed: {outcome.migration_id}")
                except (ProjectSchemaError, OSError, ValueError) as exc:
                    st.error(f"Migration failed: {exc}")

    committed = [r for r in records if r.get("state") == "COMMITTED"]
    if committed:
        ids = [r["migration_id"] for r in committed]
        chosen = st.selectbox("Migration to roll back", ids, key=f"schema_rollback_id_{project.name}")
        expected = f"ROLLBACK {chosen}"
        with st.form(key=f"schema_rollback_form_{project.name}"):
            confirmation = st.text_input(f"Type {expected} to remove its unchanged V3 file")
            submitted = st.form_submit_button("Execute V3 rollback")
        if submitted:
            if confirmation != expected:
                st.error("Rollback confirmation does not match")
            else:
                try:
                    service.rollback(project, chosen, dry_run=False)
                    st.success(f"Rollback completed: {chosen}")
                except (ProjectSchemaError, OSError, ValueError) as exc:
                    st.error(f"Rollback refused: {exc}")
