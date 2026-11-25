"""Synthetic SQLite CAS ledger. Local tests only; not production transaction proof."""
import hashlib, json, os, sqlite3
from pathlib import Path
from .models import Outcome, decide

class AtomicReservationStore:
    def __init__(self,db_path,checkpoint_path=None):
        self.path=Path(db_path)
        self.path.parent.mkdir(parents=True,exist_ok=True)
        self.checkpoint_path=Path(checkpoint_path) if checkpoint_path else self.path.with_suffix(self.path.suffix+".checkpoint.json")
        self._initialize()

    def _connect(self):
        conn=sqlite3.connect(str(self.path),timeout=10,isolation_level=None)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=FULL")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def _initialize(self):
        with self._connect() as c:
            c.executescript("""
              CREATE TABLE IF NOT EXISTS state(account_id TEXT NOT NULL,server_id TEXT NOT NULL,version INTEGER NOT NULL,highwater INTEGER NOT NULL,PRIMARY KEY(account_id,server_id));
              CREATE TABLE IF NOT EXISTS captures(account_id TEXT NOT NULL,server_id TEXT NOT NULL,capture_id TEXT NOT NULL,payload_hash TEXT NOT NULL,reservation_id TEXT NOT NULL,intent_id TEXT NOT NULL,sequence INTEGER NOT NULL,state_version INTEGER NOT NULL,consumed INTEGER NOT NULL CHECK(consumed=1),PRIMARY KEY(account_id,server_id,capture_id),UNIQUE(account_id,server_id,payload_hash));
              CREATE TABLE IF NOT EXISTS reservations(account_id TEXT NOT NULL,server_id TEXT NOT NULL,reservation_id TEXT NOT NULL,intent_id TEXT NOT NULL,capture_id TEXT NOT NULL,PRIMARY KEY(account_id,server_id,reservation_id));
              CREATE TABLE IF NOT EXISTS consumed_ids(account_id TEXT NOT NULL,server_id TEXT NOT NULL,kind TEXT NOT NULL,record_id TEXT NOT NULL,reservation_id TEXT NOT NULL,capture_id TEXT NOT NULL,PRIMARY KEY(account_id,server_id,kind,record_id));
            """)

    @staticmethod
    def _key(account,server): return account+"\0"+server

    def _state_digest(self,c,account,server,version,highwater):
        records=c.execute("SELECT capture_id,payload_hash,reservation_id,intent_id,sequence,state_version,consumed FROM captures WHERE account_id=? AND server_id=? ORDER BY capture_id",(account,server)).fetchall()
        ids=c.execute("SELECT kind,record_id,reservation_id,capture_id FROM consumed_ids WHERE account_id=? AND server_id=? ORDER BY kind,record_id",(account,server)).fetchall()
        body=json.dumps([account,server,version,highwater,records,ids],separators=(",",":"),ensure_ascii=True)
        return hashlib.sha256(body.encode("ascii")).hexdigest()

    def _anchors(self):
        if not self.checkpoint_path.exists(): return {}
        data=json.loads(self.checkpoint_path.read_text(encoding="utf-8"))
        if not isinstance(data,dict): raise ValueError("checkpoint shape invalid")
        return data

    def _write_anchor(self,anchors):
        self.checkpoint_path.parent.mkdir(parents=True,exist_ok=True)
        temp=self.checkpoint_path.with_suffix(self.checkpoint_path.suffix+".pending")
        with temp.open("w",encoding="utf-8") as f:
            json.dump(anchors,f,sort_keys=True,separators=(",",":")); f.flush(); os.fsync(f.fileno())
        os.replace(temp,self.checkpoint_path)

    def current_version(self,account,server):
        with self._connect() as c:
            row=c.execute("SELECT version FROM state WHERE account_id=? AND server_id=?",(account,server)).fetchone()
            return 0 if row is None else row[0]

    def consume(self,reservation,capture,*,expected_state_version):
        from .models import ReconciliationCapture, Reservation
        from .evidence import validate_content_hash
        if not isinstance(reservation,Reservation) or not isinstance(capture,ReconciliationCapture):
            return decide(Outcome.REJECT_MALFORMED_EVIDENCE)
        if not all(isinstance(x,str) and x.strip() for x in (reservation.account_id,reservation.server_id,reservation.reservation_id,reservation.intent_id,capture.capture_id,capture.payload_hash)):
            return decide(Outcome.REJECT_MISSING_FIELD)
        if type(expected_state_version) is not int or type(capture.sequence) is not int or capture.sequence<1:
            return decide(Outcome.REJECT_INVALID_SEQUENCE)
        if (reservation.account_id,reservation.server_id)!=(capture.account_id,capture.server_id):
            return decide(Outcome.REJECT_ACCOUNT_MISMATCH if reservation.account_id!=capture.account_id else Outcome.REJECT_SERVER_MISMATCH)
        content=validate_content_hash(capture)
        if not content.accepted: return content
        if not all(isinstance(getattr(capture,k,None),(tuple,list)) for k in ("orders","deals","positions")):
            return decide(Outcome.REJECT_MALFORMED_EVIDENCE)
        account,server=reservation.account_id,reservation.server_id
        conn=self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            row=conn.execute("SELECT version,highwater FROM state WHERE account_id=? AND server_id=?",(account,server)).fetchone()
            version,highwater=(0,0) if row is None else row
            if row is None: conn.execute("INSERT INTO state VALUES(?,?,0,0)",(account,server))
            anchor_key=self._key(account,server)
            try: anchors=self._anchors()
            except (json.JSONDecodeError,ValueError,UnicodeDecodeError):
                conn.rollback(); return decide(Outcome.REJECT_AUDIT_FAILURE)
            anchor=anchors.get(anchor_key)
            digest=self._state_digest(conn,account,server,version,highwater)
            if anchor is None:
                existing=conn.execute("SELECT COUNT(*) FROM captures WHERE account_id=? AND server_id=?",(account,server)).fetchone()[0]
                if version!=0 or existing:
                    conn.rollback(); return decide(Outcome.REJECT_STATE_ROLLBACK)
                anchors[anchor_key]={"version":0,"digest":digest}
                self._write_anchor(anchors)
            elif anchor!={"version":version,"digest":digest}:
                conn.rollback(); return decide(Outcome.REJECT_STATE_ROLLBACK)
            existing=conn.execute("SELECT payload_hash,reservation_id FROM captures WHERE account_id=? AND server_id=? AND capture_id=?",(account,server,capture.capture_id)).fetchone()
            if existing:
                conn.rollback(); return decide(Outcome.REJECT_REPLAY if existing[0]==capture.payload_hash else Outcome.REJECT_TAMPERED_EVIDENCE)
            if conn.execute("SELECT 1 FROM captures WHERE account_id=? AND server_id=? AND payload_hash=?",(account,server,capture.payload_hash)).fetchone():
                conn.rollback(); return decide(Outcome.REJECT_REPLAY)
            if type(expected_state_version) is not int or expected_state_version!=version:
                conn.rollback(); return decide(Outcome.REJECT_REPLAY)
            if type(capture.sequence) is not int or capture.sequence<=highwater:
                conn.rollback(); return decide(Outcome.REJECT_REPLAY)
            if capture.sequence!=highwater+1:
                conn.rollback(); return decide(Outcome.REJECT_SEQUENCE_GAP)
            used=conn.execute("SELECT intent_id FROM reservations WHERE account_id=? AND server_id=? AND reservation_id=?",(account,server,reservation.reservation_id)).fetchone()
            if used:
                conn.rollback(); return decide(Outcome.REJECT_REPLAY if used[0]==reservation.intent_id else Outcome.REJECT_CONFLICT)
            next_version=version+1
            conn.execute("INSERT INTO captures VALUES(?,?,?,?,?,?,?,?,1)",(account,server,capture.capture_id,capture.payload_hash,reservation.reservation_id,reservation.intent_id,capture.sequence,next_version))
            conn.execute("INSERT INTO reservations VALUES(?,?,?,?,?)",(account,server,reservation.reservation_id,reservation.intent_id,capture.capture_id))
            records=[]
            records.extend(("order",x.order_id) for x in capture.orders)
            records.extend(("deal",x.deal_id) for x in capture.deals)
            records.extend(("position",x.position_id) for x in capture.positions)
            for kind,record_id in records:
                prior=conn.execute("SELECT reservation_id FROM consumed_ids WHERE account_id=? AND server_id=? AND kind=? AND record_id=?",(account,server,kind,record_id)).fetchone()
                if prior:
                    conn.rollback(); return decide(Outcome.REJECT_REPLAY if prior[0]==reservation.reservation_id else Outcome.REJECT_CONFLICT)
                conn.execute("INSERT INTO consumed_ids VALUES(?,?,?,?,?,?)",(account,server,kind,record_id,reservation.reservation_id,capture.capture_id))
            conn.execute("UPDATE state SET version=?,highwater=? WHERE account_id=? AND server_id=?",(next_version,capture.sequence,account,server))
            new_digest=self._state_digest(conn,account,server,next_version,capture.sequence)
            anchors[anchor_key]={"version":next_version,"digest":new_digest}
            try: self._write_anchor(anchors)
            except OSError:
                conn.rollback(); return decide(Outcome.REJECT_AUDIT_FAILURE)
            conn.commit()
            return decide()
        except sqlite3.IntegrityError:
            if conn.in_transaction: conn.rollback()
            return decide(Outcome.REJECT_CONFLICT)
        finally:
            conn.close()

    def close(self): pass
