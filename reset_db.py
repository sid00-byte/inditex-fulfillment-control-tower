"""Offline local reset: backup database, retain API request counters, clear demo results."""
import os, sqlite3
from pathlib import Path
from datetime import datetime,timezone

def reset(path):
    if not path.exists():
        print('No local database exists; application will initialize a clean one.');return
    stamp=datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f')
    backup=path.with_name(f'inditex-backup-{stamp}.db')
    with sqlite3.connect(path,timeout=5) as conn, sqlite3.connect(backup) as dst:
        conn.backup(dst)
        conn.execute('BEGIN IMMEDIATE')
        names={r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for table in ('transactions','results','stock','reviews','audit','runs','experiments','study_cases','reflection_v018'):
            if table in names:conn.execute(f'DELETE FROM {table}')
        if 'control' in names:conn.execute("UPDATE control SET state='ACTIVE' WHERE id=1")
        conn.commit()
    print('Archived previous data:',backup.name)
    print('Local demo reset. API request counters preserved; state ACTIVE.')
    return backup

if __name__=='__main__':
    if os.getenv('DATABASE_URL') not in (None,'','sqlite:///./inditex.db') or os.getenv('RENDER'):
        raise SystemExit('Refusing reset: only the default local sandbox database is supported.')
    reset(Path(__file__).resolve().parent/'inditex.db')
