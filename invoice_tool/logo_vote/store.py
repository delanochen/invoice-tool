"""Independent Logo voting data. Deliberately never opens the invoice database."""
import json
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS designs(id INTEGER PRIMARY KEY, name TEXT NOT NULL, name_en TEXT NOT NULL,
 filename TEXT, image BLOB, status TEXT NOT NULL DEFAULT 'approved', submitted_by TEXT NOT NULL DEFAULT '',
 created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS rounds(id INTEGER PRIMARY KEY, name TEXT NOT NULL, max_choices INTEGER NOT NULL CHECK(max_choices BETWEEN 1 AND 5),
 state TEXT NOT NULL CHECK(state IN ('open','paused','closed')), created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS round_designs(round_id INTEGER REFERENCES rounds(id), design_id INTEGER REFERENCES designs(id),
 PRIMARY KEY(round_id,design_id));
CREATE TABLE IF NOT EXISTS participants(id TEXT PRIMARY KEY, name TEXT NOT NULL, department TEXT NOT NULL, email TEXT NOT NULL, updated INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS votes(round_id INTEGER, design_id INTEGER, voter TEXT REFERENCES participants(id),
 created INTEGER NOT NULL, PRIMARY KEY(round_id, design_id, voter), FOREIGN KEY(round_id,design_id) REFERENCES round_designs(round_id,design_id));
CREATE TABLE IF NOT EXISTS comments(id INTEGER PRIMARY KEY, design_id INTEGER REFERENCES designs(id), voter TEXT NOT NULL,
 name TEXT NOT NULL, body TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending', created INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS votes_voter_round ON votes(voter,round_id);
CREATE INDEX IF NOT EXISTS comments_status ON comments(status,created);
CREATE TABLE IF NOT EXISTS actions(voter TEXT NOT NULL, kind TEXT NOT NULL, created INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS actions_voter_time ON actions(voter,kind,created);
"""

class VoteError(ValueError):
    pass

def clean(value, size, required=False):
    value = str(value or '').strip()
    if len(value) > size or (required and not value):
        raise VoteError('Please check the required fields and length limits.')
    return value

class Store:
    def __init__(self, path, seed_file=None):
        self.path = Path(path)
        self.seed_file = Path(seed_file or Path(__file__).with_name('seed.json'))

    @contextmanager
    def connect(self, write=False):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        db.execute('PRAGMA busy_timeout=15000')
        try:
            if write:
                db.execute('BEGIN IMMEDIATE')
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def initialize(self):
        with self.connect() as db:
            db.executescript(SCHEMA)
        with self.connect(True) as db:
            now = int(time.time())
            designs = json.loads(self.seed_file.read_text(encoding='utf-8'))
            if db.execute('SELECT 1 FROM rounds LIMIT 1').fetchone():
                # Introduce newly released official designs once, keyed by stable filenames.
                # Let SQLite allocate IDs so visitor uploads never collide. Never alter closed rounds.
                active = db.execute("SELECT id FROM rounds WHERE state IN ('open','paused') ORDER BY id DESC LIMIT 1").fetchone()
                for design in designs:
                    if design['id'] < 22 or db.execute('SELECT 1 FROM designs WHERE filename=?', (design['filename'],)).fetchone():
                        continue
                    new_id = db.execute('INSERT INTO designs(name,name_en,filename,created) VALUES(?,?,?,?)',
                                        (design['name'],design['name_en'],design['filename'],now)).lastrowid
                    if active:
                        db.execute('INSERT INTO round_designs VALUES(?,?)', (active[0],new_id))
                return
            db.executemany('INSERT INTO designs(id,name,name_en,filename,created) VALUES(?,?,?,?,?)',
                           [(x['id'],x['name'],x['name_en'],x['filename'],now) for x in designs])
            db.execute("INSERT INTO rounds(id,name,max_choices,state,created) VALUES(1,'初选 / First round',5,'open',?)",(now,))
            db.execute('INSERT INTO round_designs SELECT 1,id FROM designs')

    @staticmethod
    def _rows(db, sql, vals=()):
        return [dict(x) for x in db.execute(sql, vals).fetchall()]

    def overview(self, voter, round_id=None):
        with self.connect() as db:
            rounds = self._rows(db,'SELECT * FROM rounds ORDER BY id DESC')
            current = next((r for r in rounds if r['id']==round_id),rounds[0])
            rid = current['id']
            designs = self._rows(db, """SELECT d.id,d.name,d.name_en,d.filename,d.created,COUNT(v.voter) votes,
                (SELECT COUNT(*) FROM comments c WHERE c.design_id=d.id AND c.status='approved') comments
                FROM round_designs rd JOIN designs d ON d.id=rd.design_id
                LEFT JOIN votes v ON v.round_id=rd.round_id AND v.design_id=rd.design_id
                WHERE rd.round_id=? AND d.status='approved' GROUP BY d.id ORDER BY d.id""",(rid,))
            count = db.execute('SELECT COUNT(DISTINCT voter),COUNT(*) FROM votes WHERE round_id=?',(rid,)).fetchone()
            comments = self._rows(db,"""SELECT c.id,c.design_id,c.name,c.body,c.created,d.name design_name FROM comments c
                JOIN designs d ON d.id=c.design_id JOIN round_designs rd ON rd.design_id=d.id
                WHERE rd.round_id=? AND c.status='approved' AND d.status='approved' ORDER BY c.id DESC LIMIT 200""",(rid,))
            chosen = [x[0] for x in db.execute('SELECT design_id FROM votes WHERE round_id=? AND voter=? ORDER BY design_id',(rid,voter))]
            p = db.execute('SELECT name,email FROM participants WHERE id=?',(voter,)).fetchone()
            return {'rounds':rounds,'round':current,'designs':designs,'people':count[0],'votes':count[1],
                    'comments':comments,'chosen':chosen,'profile':dict(p) if p else {}}

    @staticmethod
    def _rate(db,voter,kind,limit,window):
        now = int(time.time())
        db.execute('DELETE FROM actions WHERE created<?',(now-86400,))
        if db.execute('SELECT COUNT(*) FROM actions WHERE voter=? AND kind=? AND created>?',(voter,kind,now-window)).fetchone()[0]>=limit:
            raise VoteError('Too many requests. Please try again later.')
        db.execute('INSERT INTO actions VALUES(?,?,?)',(voter,kind,now))

    def save_vote(self,voter,rid,ids,name,email=''):
        name,email=clean(name,80,bool(ids)),clean(email,150)
        if not isinstance(ids,list) or any(type(i) is not int for i in ids) or len(set(ids))!=len(ids):
            raise VoteError('Invalid choices.')
        with self.connect(True) as db:
            r=db.execute('SELECT * FROM rounds WHERE id=?',(rid,)).fetchone()
            if not r or r['state']!='open':
                raise VoteError('Voting is not open for this round.')
            if len(ids)>r['max_choices']:
                raise VoteError('Too many selections.')
            allowed={x[0] for x in db.execute("SELECT rd.design_id FROM round_designs rd JOIN designs d ON d.id=rd.design_id WHERE rd.round_id=? AND d.status='approved'",(rid,))}
            if not set(ids)<=allowed:
                raise VoteError('A selected design is not in this round.')
            self._rate(db,voter,'vote',60,600)
            if ids:
                db.execute('INSERT INTO participants VALUES(?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name,email=excluded.email,updated=excluded.updated',
                           (voter,name,'',email,int(time.time())))
            db.execute('DELETE FROM votes WHERE round_id=? AND voter=?',(rid,voter))
            db.executemany('INSERT INTO votes VALUES(?,?,?,?)',[(rid,i,voter,int(time.time())) for i in ids])

    def add_comment(self,voter,design_id,name,body):
        name,body=clean(name,80,True),clean(body,1000,True)
        with self.connect(True) as db:
            if not db.execute("SELECT 1 FROM designs WHERE id=? AND status='approved'",(design_id,)).fetchone():
                raise VoteError('Design not found.')
            self._rate(db,voter,'comment',10,3600)
            if db.execute("SELECT count(*) FROM comments WHERE status='pending'").fetchone()[0]>=1000:
                raise VoteError('Comment review queue is full.')
            db.execute("INSERT INTO comments(design_id,voter,name,body,created) VALUES(?,?,?,?,?)",(design_id,voter,name,body,int(time.time())))

    def upload(self,voter,name,author,image):
        name,author=clean(name,100,True),clean(author,80,True)
        if not image or len(image)>2_000_000:
            raise VoteError('Invalid image.')
        with self.connect(True) as db:
            self._rate(db,voter,'upload',3,3600)
            # A global cap prevents unlimited unauthenticated uploads.
            if db.execute("SELECT count(*) FROM designs WHERE status='pending'").fetchone()[0]>=100:
                raise VoteError('Upload queue is full.')
            db.execute("INSERT INTO designs(name,name_en,image,status,submitted_by,created) VALUES(?,?,?,'pending',?,?)",
                       (name,name,image,author,int(time.time())))

    def image(self,design_id,admin=False):
        with self.connect() as db:
            q=db.execute('SELECT filename,image,status FROM designs WHERE id=?',(design_id,)).fetchone()
            return dict(q) if q and (admin or q['status']=='approved') else None

    def moderate(self,kind,i,decision):
        if kind not in ('design','comment') or decision not in ('approved','rejected'):
            raise VoteError('Invalid moderation.')
        with self.connect(True) as db:
            if kind=='comment':
                db.execute('UPDATE comments SET status=? WHERE id=?',(decision,i))
            else:
                row=db.execute('SELECT status FROM designs WHERE id=?',(i,)).fetchone()
                if not row or row['status']!='pending':
                    raise VoteError('Only pending designs can be moderated.')
                db.execute('UPDATE designs SET status=? WHERE id=?',(decision,i))
                if decision=='rejected':
                    db.execute('UPDATE designs SET image=NULL WHERE id=?',(i,))
                else:
                    active=db.execute("SELECT id FROM rounds WHERE state IN ('open','paused') ORDER BY id DESC LIMIT 1").fetchone()
                    if active:
                        db.execute('INSERT OR IGNORE INTO round_designs VALUES(?,?)',(active[0],i))

    def set_state(self,rid,state):
        if state not in ('open','paused','closed'):
            raise VoteError('Invalid state.')
        with self.connect(True) as db:
            r=db.execute('SELECT * FROM rounds WHERE id=?',(rid,)).fetchone()
            if not r or r['state']=='closed':
                raise VoteError('Closed rounds cannot be reopened.')
            if state=='open' and db.execute("SELECT 1 FROM rounds WHERE id<>? AND state IN ('open','paused')",(rid,)).fetchone():
                raise VoteError('Another round is active.')
            db.execute('UPDATE rounds SET state=? WHERE id=?',(state,rid))

    def next_round(self,source,name,limit,top_n,manual):
        name=clean(name,100,True)
        if type(limit) is not int or not 1<=limit<=5 or type(top_n) is not int:
            raise VoteError('Invalid round rules.')
        with self.connect(True) as db:
            previous=db.execute('SELECT * FROM rounds ORDER BY id DESC LIMIT 1').fetchone()
            if not previous or previous['id']!=source or previous['state']!='closed':
                raise VoteError('Close the latest round before creating another.')
            ranked=[x[0] for x in db.execute("""SELECT rd.design_id FROM round_designs rd JOIN designs d ON d.id=rd.design_id
                LEFT JOIN votes v ON v.round_id=rd.round_id AND v.design_id=rd.design_id
                WHERE rd.round_id=? AND d.status='approved' GROUP BY rd.design_id ORDER BY COUNT(v.voter) DESC,rd.design_id ASC""",(source,))]
            if not manual and not 1<=top_n<=len(ranked):
                raise VoteError('Invalid number of finalists.')
            selected=manual or ranked[:top_n]
            approved={x[0] for x in db.execute("SELECT id FROM designs WHERE status='approved'")}
            if len(set(selected))!=len(selected) or not set(selected)<=approved or not 1<=limit<=len(selected):
                raise VoteError('Choose valid finalists and a voting limit.')
            cur=db.execute("INSERT INTO rounds(name,max_choices,state,created) VALUES(?,?,'open',?)",(name,limit,int(time.time())))
            db.executemany('INSERT INTO round_designs VALUES(?,?)',[(cur.lastrowid,i) for i in selected])

    def admin_data(self):
        with self.connect() as db:
            return {'approved':self._rows(db,"SELECT id,name FROM designs WHERE status='approved' ORDER BY id"), 'uploads':self._rows(db,"SELECT id,name,submitted_by,created FROM designs WHERE status='pending' ORDER BY id"),
                    'comments':self._rows(db,"SELECT c.id,c.name,c.body,c.status,d.name design_name FROM comments c JOIN designs d ON d.id=c.design_id ORDER BY c.id DESC LIMIT 500"),
                    'ballots':self._rows(db,"""SELECT r.name round_name,p.name,p.email,d.name design_name,v.voter,v.created FROM votes v
                      JOIN rounds r ON r.id=v.round_id JOIN participants p ON p.id=v.voter JOIN designs d ON d.id=v.design_id ORDER BY r.id DESC,p.name,d.id""")}
