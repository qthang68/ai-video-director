"""Scene-aware speech timing. Writes new files only; never overwrites existing outputs."""
# Đây là module độc lập, không thay thế align_subtitles.py.
# ✅ 2. Chức năng chính
# Đọc danh sách 10 scene theo thứ tự.
# Xác định ranh giới scene từ thời lượng video đã chuẩn hóa.
# Trích xuất âm thanh từng scene bằng FFmpeg.
# Nhận dạng giọng đọc bằng faster-whisper.
# Sử dụng nội dung chuẩn từ narration.txt.
# Tạo phụ đề theo thời gian nhận dạng trong từng scene.
# Ngăn phụ đề vượt sang scene kế tiếp.
# Ghi báo cáo để kiểm tra nội dung Whisper nhận dạng.
# Lưu ý: Đây là căn chỉnh theo scene, chưa phải forced alignment chính xác đến từng từ.

import json, re, sys, wave, subprocess
from pathlib import Path
from datetime import datetime
import numpy as np
from faster_whisper import WhisperModel
from merge_videos import probe

ROOT = Path(__file__).resolve().parent

def stamp(t):
    n=round(t*1000); h,n=divmod(n,3600000); m,n=divmod(n,60000); s,ms=divmod(n,1000)
    return f'{h:02}:{m:02}:{s:02},{ms:03}'

def run(project_name='future_earth_2050', model_name='small'):
    project=ROOT/'projects'/project_name; out=project/'output'; movie=out/'final_video.mp4'
    target=out/'movie_scene_aligned.srt'; report=out/'scene_alignment_report.json'
    if target.exists() or report.exists():
        raise RuntimeError('Output already exists; no files overwritten')
    if not movie.is_file(): raise RuntimeError('Missing final_video.mp4')
    jobs=json.loads((project/'jobs'/'video_jobs.json').read_text(encoding='utf-8'))
    jobs=sorted(jobs,key=lambda j:j['scene_number'])
    if len(jobs)!=10 or [j['scene_number'] for j in jobs]!=list(range(1,11)):
        raise RuntimeError('Expected exactly 10 ordered scenes')
    # Merge normalizes each segment to 30 fps; scene boundaries use normalized frame counts.
    durations=[]
    from video_version_manager import selected
    for job in jobs:
        sid=job['job_id']; src=project/'scenes'/sid/selected(project,sid)
        info=probe(src)
        durations.append(round(info['duration']*30)/30)
    movie_duration=probe(movie)['duration']
    if abs(sum(durations)-movie_duration)>1.0:
        raise RuntimeError('Scene durations differ from merged movie; inspect merge report')
    model=WhisperModel(model_name,device='cpu',compute_type='int8')
    offset=0.0; cues=[]; details=[]
    for job,duration in zip(jobs,durations):
        sid=job['job_id']; narration=(project/'scenes'/sid/'narration.txt').read_text(encoding='utf-8').strip()
        wav=out/f'.{sid}_alignment_temp.wav'
        try:
            command=['ffmpeg','-v','error','-y','-ss',str(offset),'-i',str(movie),'-t',str(duration),'-vn','-ac','1','-ar','16000','-c:a','pcm_s16le',str(wav)]
            subprocess.run(command,check=True)
            with wave.open(str(wav),'rb') as r:
                audio=np.frombuffer(r.readframes(r.getnframes()),dtype='<i2').astype(np.float32)/32768
            segments,_=model.transcribe(audio,language='en',beam_size=5,vad_filter=True,condition_on_previous_text=False)
            detected=list(segments)
        finally:
            wav.unlink(missing_ok=True)
        if detected:
            start=max(offset,offset+min(x.start for x in detected))
            end=min(movie_duration,offset+duration,offset+max(x.end for x in detected))
            transcript=' '.join(x.text.strip() for x in detected)
            if end>start: cues.append((start,end,narration))
        else: transcript=''
        details.append({'scene':sid,'start':round(offset,3),'end':round(offset+duration,3),'recognized':transcript,'expected':narration,'speech_found':bool(detected)})
        offset+=duration
    if len(cues)!=len(jobs):
        raise RuntimeError('Missing speech in one or more scenes; outputs not written')
    body='\n\n'.join(f'{i}\n{stamp(a)} --> {stamp(b)}\n{text}' for i,(a,b,text) in enumerate(cues,1))+'\n'
    target.write_text(body,encoding='utf-8-sig')
    report.write_text(json.dumps({'project':project_name,'created_at':datetime.now().isoformat(),'model':model_name,'ready_for_review':True,'scene_details':details},indent=2,ensure_ascii=False),encoding='utf-8')
    print('SCENE ALIGNMENT COMPLETE',target,report,sep='\n')

if __name__=='__main__':
    try:run(sys.argv[1] if len(sys.argv)>1 else 'future_earth_2050')
    except Exception as exc:print('ERROR:',exc);sys.exit(1)
