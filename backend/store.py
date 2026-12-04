import json
import os
import sqlite3
import uuid
from pathlib import Path
from cryptography.fernet import Fernet

ROOT = Path(os.environ.get('OFFICE_DATA_DIR', Path(__file__).resolve().parents[1] / 'data'))
ROOT.mkdir(parents=True, exist_ok=True)
os.chmod(ROOT, 0o700)
key_path = ROOT / '.secret'
if not key_path.exists():
    fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'wb') as f:
        f.write(Fernet.generate_key())
CIPHER = Fernet(key_path.read_bytes())

def db():
    conn = sqlite3.connect(ROOT / 'office.db')
    conn.execute('CREATE TABLE IF NOT EXISTS records (kind TEXT, id TEXT, data TEXT, PRIMARY KEY(kind,id))')
    return conn

def put(kind, item):
    with db() as c:
        c.execute('INSERT OR REPLACE INTO records VALUES (?,?,?)', (kind, item['id'], json.dumps(item, ensure_ascii=False)))
    return item

def get(kind, id):
    with db() as c:
        r = c.execute('SELECT data FROM records WHERE kind=? AND id=?', (kind, id)).fetchone()
    return json.loads(r[0]) if r else None

def all_items(kind):
    with db() as c:
        return [json.loads(r[0]) for r in c.execute('SELECT data FROM records WHERE kind=? ORDER BY rowid', (kind,))]

def delete(kind, id):
    with db() as c:
        c.execute('DELETE FROM records WHERE kind=? AND id=?', (kind, id))

def uid():
    return uuid.uuid4().hex

def public_model(m):
    return {**{k: v for k, v in m.items() if k != 'secret'}, 'hasKey': bool(m.get('secret'))}

if not all_items('projects'):
    put('projects', {'id': uid(), 'name': '日常办公'})
if not get('settings', 'global'):
    put('settings', {'id': 'global', 'rounds': 10, 'logs': True})
