"""Read workers and merge clip descriptors in global key order."""

from ..contracts import Clip


def worker_digest(db, cycle, worker):
    row = db.execute('SELECT digest FROM parts WHERE cycle=? AND worker=?', (cycle, worker)).fetchone()
    return None if row is None else row['digest']


def persist(db, part, digest):
    db.execute('INSERT INTO parts VALUES (?,?,?)', (part.cycle, part.worker, digest))
    db.executemany('INSERT INTO clips VALUES (?,?,?,?,?,?,?)',
                   ((part.cycle, part.worker, clip.key, clip.store, clip.offset, clip.frames,
                     clip.weight) for clip in part.clips))


def clips_for(db, cycle, worker=None):
    rows = db.execute('''
        SELECT key,store,offset,frames,weight,worker AS source FROM clips
        WHERE cycle=? AND (? IS NULL OR worker=?) ORDER BY key COLLATE BINARY
    ''', (cycle, worker, worker))
    return [Clip(**dict(row)) for row in rows]


def partitions(db, cycle):
    rows = db.execute('''
        SELECT p.worker,p.digest,count(c.key) AS items
        FROM parts p JOIN clips c ON p.cycle=c.cycle AND p.worker=c.worker
        WHERE p.cycle=? GROUP BY p.worker,p.digest ORDER BY p.worker
    ''', (cycle,))
    return [dict(row) for row in rows]


def worker_summary(db, cycle, worker):
    row = db.execute('''
        SELECT p.worker,p.digest,count(c.key) AS items,sum(c.frames) AS frames
        FROM parts p LEFT JOIN clips c USING(cycle,worker)
        WHERE p.cycle=? AND p.worker=? GROUP BY p.worker,p.digest
    ''', (cycle, worker)).fetchone()
    return None if row is None else dict(row)


def store_owners(db, cycle, store):
    rows = db.execute('''
        SELECT worker,count(*) AS items,min(offset) AS start,max(offset+frames) AS stop
        FROM clips WHERE cycle=? AND store=? GROUP BY worker ORDER BY start,worker
    ''', (cycle, store))
    return [dict(row) for row in rows]
