"""Optional local rendering adapter. No cloud upload or unsandboxed Office process."""
import asyncio
import json
import os
import subprocess
import sys
from functools import lru_cache
from pathlib import Path
from . import office

LOCKS = {}


@lru_cache(maxsize=1)
def capability():
    configured = os.environ.get('OFFICE_PPT_RENDER_SCRIPT', '')
    if not configured:
        return {'available': False, 'reason': '本机未启用 PPT 渲染器，当前显示从真实文件提取的正文。'}
    script = Path(configured).expanduser()
    if not script.is_absolute() or not script.is_file():
        return {'available': False, 'reason': '本机 PPT 渲染器路径无效，已回退到文件正文。'}
    try:
        r = subprocess.run([sys.executable, str(script), '--check', '--json'], capture_output=True, text=True, timeout=15)
        info = json.loads(r.stdout)
        if not info.get('can_render'):
            return {'available': False, 'reason': '本机缺少可用的隔离渲染环境，当前显示真实文件正文。'}
    except (OSError, ValueError, subprocess.SubprocessError):
        return {'available': False, 'reason': '本机 PPT 渲染器检查失败，已回退到文件正文。'}
    return {'available': True, 'script': str(script)}


def metadata(pid, fid):
    info = capability()
    if info['available']:
        return {'render_url': f'/api/projects/{pid}/files/{fid}/render.pdf', 'render_engine': 'LibreOffice'}
    return {'render_unavailable': info['reason']}


def pdf_header(path):
    with path.open('rb') as stream:
        return stream.read(5) == b'%PDF-'


def _render(pid, fid):
    f = office.record(pid, fid)
    if f['type'] != 'PPT':
        raise ValueError('仅支持 PPTX 渲染')
    info = capability()
    if not info['available']:
        raise ValueError(info['reason'])
    directory = office.workspace(pid) / 'previews'
    directory.mkdir(exist_ok=True)
    path = directory / (fid + '.pdf')
    if path.is_symlink():
        raise ValueError('非法预览路径')
    if path.is_file() and pdf_header(path):
        return path
    # The configured, trusted pptx_render.py performs ZIP validation and executes
    # LibreOffice within bubblewrap without network or access to user files.
    try:
        result = subprocess.run([sys.executable, info['script'], str(office.path_for(f)), str(path), '--json'],
                                capture_output=True, text=True, timeout=200)
        if result.returncode or not path.exists() or not pdf_header(path):
            raise ValueError('PPT 渲染失败，已保留正文预览，可下载原文件查看')
    except (OSError, subprocess.SubprocessError) as exc:
        path.unlink(missing_ok=True)
        raise ValueError('PPT 渲染超时或失败，可下载原文件查看') from exc
    except ValueError:
        path.unlink(missing_ok=True)
        raise
    return path


async def render(pid, fid):
    key = (pid, fid)
    lock = LOCKS.setdefault(key, asyncio.Lock())
    async with lock:
        return await asyncio.to_thread(_render, pid, fid)
