"""Sequential, capped Gemini Omni batch orchestration; no interactive input.

preview_batch is free. render_batch requires explicit paid authorization.
No automatic retry and no parallel API requests.
"""
# 2. Chức năng đã tích hợp
# Chức năng	Trạng thái
# Preview Batch	✅
# Dry Run không gọi Gemini API	✅
# Render Pending Jobs	✅
# Retry Failed Jobs	✅
# Giới hạn tối đa 3 scene	✅
# Bảo vệ MP4 hợp lệ	✅
# Backup MP4 không hợp lệ	✅
# Xác nhận chi phí	✅
# Dừng khi gặp lỗi	✅
# Progress Callback	✅
# Quan trọng: Không tự động retry request thất bại, tránh phát sinh thêm chi phí.

"""Sequential capped batch renderer with persistent per-project lock."""
# Module này sử dụng persistent_batch_lock.py đã tạo trước đó.
# 2. Chức năng đã tích hợp
# Atomic Lock: Chỉ một tiến trình được lấy khóa cho mỗi project.
# Batch ID: Ghi nhận danh sách scene đang xử lý.
# Duplicate Protection: Chặn batch mới nếu project đang có khóa.
# Batch Selection Safety: So sánh danh sách Preview với danh sách hiện tại.
# Automatic Release: Giải phóng khóa khi hàm kết thúc bình thường.
# Crash Protection: Nếu tiến trình bị dừng đột ngột, khóa vẫn tồn tại để ngăn gửi request mới.

"""Sequential capped batch renderer with persistent per-project lock."""
import json
from render_service import get_project, inspect_scene, render_one_scene
from persistent_batch_lock import acquire, release, read_lock
from persistent_batch_state import read as read_state, write as write_state

MAX_BATCH = 3


def preview_batch(project_name, mode='pending', limit=1):
    if mode not in ('pending', 'failed'):
        raise ValueError('Invalid mode')
    if type(limit) is not int or not 1 <= limit <= MAX_BATCH:
        raise ValueError('limit must be between 1 and 3')
    project = get_project(project_name)
    jobs = json.loads((project / 'jobs' / 'video_jobs.json').read_text(encoding='utf-8'))
    if not isinstance(jobs, list):
        raise ValueError('Invalid jobs list')
    selected = []
    for job in jobs:
        if not isinstance(job, dict) or job.get('status') != mode:
            continue
        ident = job.get('job_id')
        if not isinstance(ident, str):
            continue
        try:
            info = inspect_scene(project_name, ident)
            if info['existing_video'] == 'VALID':
                continue
            if mode == 'failed' and int(job.get('retry_count') or 0) >= 3:
                continue
            selected.append(info)
        except (OSError, ValueError, RuntimeError, KeyError) as exc:
            selected.append({'job_id': ident, 'status': mode, 'preflight_error': str(exc)})
        if len(selected) >= limit:
            break
    return {'project': project_name, 'mode': mode, 'limit': limit,
            'model': 'gemini-omni-1.2-flash', 'selected': selected,
            'request_count_max': sum('preflight_error' not in x for x in selected),
            'dry_run': True, 'lock': read_lock(project)}


def render_batch(project_name, mode='pending', limit=1, *,
                 authorize_paid_requests=False, backup_invalid=False,
                 stop_on_error=True, expected_job_ids=None, on_progress=None):
    if authorize_paid_requests is not True:
        raise PermissionError('Explicit paid batch authorization required')
    project = get_project(project_name)
    previous = read_state(project)
    if previous is not None:
        raise RuntimeError('Persistent batch state exists. Review and acknowledge before a new batch.')
    if read_lock(project) is not None:
        raise RuntimeError('Batch lock exists. Inspect previous batch before retrying.')
    preview = preview_batch(project_name, mode, limit)
    ids = [item['job_id'] for item in preview['selected']]
    if expected_job_ids is None or ids != list(expected_job_ids):
        raise RuntimeError(f'Batch selection changed. Previewed: {expected_job_ids}; Current: {ids}. Preview again.')
    if not ids:
        raise ValueError('No eligible scenes')
    if any('preflight_error' in item for item in preview['selected']):
        raise ValueError('Preflight errors must be resolved')
    if any(item['existing_video'] == 'INVALID' for item in preview['selected']) and not backup_invalid:
        raise FileExistsError('Explicit invalid-video backup consent required')
    token = acquire(project, ids)
    write_state(project, 'RUNNING', job_ids=ids, batch_id=token, results=[])
    results = []
    try:
        for index, item in enumerate(preview['selected'], 1):
            ident = item['job_id']
            try:
                outcome = render_one_scene(project_name, ident, authorize_paid_request=True,
                                           backup_invalid=backup_invalid)
                result = {'job_id': ident, 'success': True, 'result': outcome}
            except Exception as exc:
                result = {'job_id': ident, 'success': False,
                          'error': f'{type(exc).__name__}: {exc}'}
            results.append(result)
            write_state(project, 'RUNNING', job_ids=ids, batch_id=token, results=results)
            if on_progress:
                on_progress(index, len(ids), result)
            if not result['success'] and stop_on_error:
                break
        write_state(project, 'FAILED' if any(not x['success'] for x in results) else 'COMPLETED', results=results)
        return {'project': project_name, 'requested': len(ids), 'processed': len(results),
                'completed': sum(x['success'] for x in results),
                'failed': sum(not x['success'] for x in results), 'results': results}
    except BaseException as exc:
        write_state(project, 'REVIEW_REQUIRED', error=str(exc), results=results)
        raise
    finally:
        release(project, token)
