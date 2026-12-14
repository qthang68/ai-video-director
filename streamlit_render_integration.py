"""Streamlit Render One Scene panel for existing streamlit_app.py.

Integration:
  from streamlit_render_integration import render_one_scene_panel
  # Inside the Render Manager page:
  render_one_scene_panel(project)
"""
import json
from pathlib import Path

import streamlit as st
from render_service import inspect_scene, render_one_scene


def render_one_scene_panel(project: Path):
    st.subheader('Render One Scene')
    jobs_path = project / 'jobs' / 'video_jobs.json'
    try:
        jobs = json.loads(jobs_path.read_text(encoding='utf-8'))
        if not isinstance(jobs, list):
            raise ValueError('Expected a list of jobs')
    except (OSError, ValueError) as exc:
        st.error(f'Cannot load jobs: {exc}')
        return

    completed = [job for job in jobs if isinstance(job, dict)
                 and job.get('status') == 'completed'
                 and isinstance(job.get('job_id'), str)]
    st.markdown('### Completed Video Preview')
    if completed:
        selected_done = st.selectbox('Completed scene', completed,
            format_func=lambda j: j['job_id'], key='completed_preview_' + project.name)
        completed_video = project / 'scenes' / selected_done['job_id'] / 'video.mp4'
        if completed_video.is_file():
            try:
                from render_service import probe
                st.json(probe(completed_video))
                st.video(completed_video.read_bytes(), format='video/mp4')
            except (OSError, ValueError, RuntimeError) as exc:
                st.warning(f'Video validation/preview failed: {exc}')
        else:
            st.warning('Completed job has no video.mp4 file.')
    else:
        st.info('No completed scenes yet.')

    eligible = [job for job in jobs if isinstance(job, dict)
                and job.get('status') in ('pending', 'failed')
                and isinstance(job.get('job_id'), str)]
    if not eligible:
        st.success('No pending or failed scenes to render.')
        return

    selected = st.selectbox('Scene', eligible,
                            format_func=lambda j: f"{j['job_id']} ({j['status']})",
                            key='render_scene_' + project.name)
    job_id = selected['job_id']
    try:
        detail = inspect_scene(project.name, job_id)
    except (OSError, ValueError, RuntimeError, KeyError) as exc:
        st.error(f'Preflight failed: {exc}')
        return

    st.write('Model:', detail['model'])
    st.write('Duration:', detail['duration'])
    st.write('Resolution:', detail['resolution'])
    st.write('Existing video:', detail['existing_video'])
    if detail['existing_video'] == 'VALID':
        st.error('Valid MP4 already exists. Rendering blocked.')
        return

    backup = False
    if detail['existing_video'] == 'INVALID':
        st.warning('Invalid MP4 exists. It must be backed up before rendering.')
        backup = st.checkbox('Back up invalid MP4 before rendering',
                             key='render_backup_' + project.name + job_id)
    st.warning('This submits exactly one paid Gemini Omni video generation request.')
    consent = st.checkbox('I understand that this request may incur charges',
                          key='render_consent_' + project.name + job_id)
    phrase = st.text_input('Type RENDER to confirm',
                           key='render_phrase_' + project.name + job_id)
    allowed = consent and phrase == 'RENDER' and (detail['existing_video'] != 'INVALID' or backup)
    if st.button('Render One Scene', type='primary', disabled=not allowed,
                 key='render_go_' + project.name + job_id):
        try:
            with st.spinner('Generating and validating MP4...'):
                result = render_one_scene(project.name, job_id,
                                          authorize_paid_request=True,
                                          backup_invalid=backup)
            st.success(f"Completed {job_id}")
            st.json(result)
            st.video(result['video'])
            st.info('Refresh the dashboard to update project status.')
        except Exception as exc:
            st.error(f'Render failed: {type(exc).__name__}: {exc}')
            st.info('Check video_jobs.json for the recorded failure and retry count.')
