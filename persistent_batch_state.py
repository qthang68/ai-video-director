"""Persistent batch state with archive-before-acknowledge."""
# 2. Chức năng mới
# Khi nhấn Acknowledge inspected batch, hệ thống sẽ:
# Kiểm tra batch không còn khóa.
# Kiểm tra batch không ở trạng thái RUNNING.
# Lưu Batch ID và kết quả vào lịch sử.
# Ghi thời điểm lưu lịch sử.
# Chỉ xóa batch_state.json sau khi lưu thành công.

# Dữ liệu được lưu tại:
# projects/future_earth_2050/jobs/batch_history.jsonl
# Thông tin được lưu
# Batch ID.
# Danh sách scene.
# Trạng thái cuối cùng.
# Kết quả từng scene.
# Thời điểm cập nhật cuối.
# Thời điểm lưu lịch sử.
# Thông báo lỗi nếu có.
# Lưu ý: Thời điểm bắt đầu và thời lượng render chính xác chỉ có thể lưu nếu backend đã ghi nhận các trường tương ứng.

import json
import os
from datetime import UTC, datetime
from pathlib import Path

STATES = {"SUBMITTED", "RUNNING", "COMPLETED", "FAILED", "REVIEW_REQUIRED"}


def path(project):
    return Path(project) / "jobs" / "batch_state.json"


def read(project):
    p = path(project)
    if not p.exists():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("phase") not in STATES:
            raise ValueError("Invalid state")
        return data
    except (OSError, ValueError):
        return {"phase": "REVIEW_REQUIRED", "error": "Unreadable batch state"}


def write(project, phase, **fields):
    if phase not in STATES:
        raise ValueError("Invalid phase")
    p = path(project)
    p.parent.mkdir(parents=True, exist_ok=True)
    data = dict(
        read(project) or {},
        **fields,
        phase=phase,
        updated_at=datetime.now(UTC).isoformat(),
    )
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
    os.replace(tmp, p)
    return data


def acknowledge(project):
    from batch_history import archive_state

    data = read(project)
    if data is None:
        return
    if data["phase"] in ("SUBMITTED", "RUNNING"):
        raise RuntimeError("Cannot acknowledge active batch")
    archive_state(project, data)
    path(project).unlink()
