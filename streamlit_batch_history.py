"""Read-only Batch History Viewer for Streamlit Render Manager."""
from pathlib import Path
import streamlit as st
from batch_history import list_history


def show_batch_history(project):
    st.subheader('Batch History')
    st.caption('Archived batches for the active project. Read-only; no Gemini requests.')
    if st.button('Refresh Batch History', key=f'history_refresh_{Path(project).name}'):
        st.rerun()
    try:
        entries = list_history(project)
    except (OSError, ValueError) as exc:
        st.error(f'Cannot read batch history: {exc}')
        return
    if not entries:
        st.info('No archived batches yet. History is recorded when a completed/reviewed batch is acknowledged.')
        return
    rows = []
    for entry in reversed(entries):
        results = entry.get('results') or []
        rows.append({
            'Batch ID': entry.get('batch_id', ''),
            'Phase': entry.get('phase', ''),
            'Scenes': ', '.join(entry.get('job_ids') or []),
            'Success': sum(bool(x.get('success')) for x in results if isinstance(x, dict)),
            'Failed': sum(not bool(x.get('success')) for x in results if isinstance(x, dict)),
            'Last update': entry.get('updated_at', ''),
            'Archived': entry.get('archived_at', ''),
        })
    st.metric('Archived batches', len(entries))
    st.dataframe(rows, use_container_width=True, hide_index=True)
    index = st.selectbox('Inspect archived batch', range(len(entries)),
                         format_func=lambda i: f"{entries[i].get('batch_id', 'Unknown')} | {entries[i].get('phase', '')}",
                         key=f'history_select_{Path(project).name}')
    st.json(entries[index])
