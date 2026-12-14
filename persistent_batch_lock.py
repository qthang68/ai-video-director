"""Persistent per-project batch lock. Fail closed on stale locks."""

# Module hỗ trợ:
# Tạo khóa riêng cho từng project.
# Ghi batch_id, danh sách scene và thời điểm bắt đầu.
# Ngăn hai tiến trình cùng lấy khóa trên cùng project.
# Giữ khóa nếu tiến trình bị dừng đột ngột.
# Chỉ cho phép tiến trình sở hữu khóa giải phóng khóa.
# 2. Cấu trúc khóa
# Khi bắt đầu render, file khóa sẽ được tạo tại: ~/jobs/.batch_render.lock

# 3. Cơ chế bảo vệ
# ✅ Không xóa trạng thái khi batch đang RUNNING.
# ✅ Không Acknowledge khi còn Persistent Lock.
# ✅ Tránh ghi trùng Batch ID.
# ✅ Không tự động retry.
# ✅ Không gọi Gemini API.

import json
import os
import uuid
from datetime import UTC, datetime
from pathlib import Path


def lock_path(project):
    return Path(project) / "jobs" / ".batch_render.lock"


def read_lock(project):
    path = lock_path(project)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {
            "status": "UNKNOWN",
            "error": "Unreadable lock; manual investigation required",
        }


def acquire(project, job_ids):
    path = lock_path(project)
    path.parent.mkdir(parents=True, exist_ok=True)
    token = uuid.uuid4().hex
    record = {
        "batch_id": token,
        "job_ids": list(job_ids),
        "status": "RUNNING",
        "started_at": datetime.now(UTC).isoformat(),
        "pid": os.getpid(),
    }
    # O_EXCL is atomic on local filesystems: only one process can acquire.
    fd = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        json.dump(record, stream, indent=2)
    return token


def release(project, token):
    path = lock_path(project)
    record = read_lock(project)
    if not record or record.get("batch_id") != token:
        raise RuntimeError(
            "Batch lock ownership mismatch; manual investigation required"
        )
    path.unlink()
