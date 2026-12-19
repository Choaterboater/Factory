"""Independent pure-Python reference of the jukebox state machine (SPEC Part C, E3/E8).

Given the DB and the event list, predicts `state`, `track` and `track_samples` for every output line of
`nesjb_render jukebox-sim`. The only thing it learns from the sim is each dump's result (n, crc32, pulled).
It predicts that `open` fails iff the entry's init or play is below $8000, and that `start` fails iff the
song is 255 (the only failing song the test DBs use).
"""
RATE = 44100
CHUNK = 256


def open_ok(entry):
    return entry["init"] >= 0x8000 and entry["play"] >= 0x8000


def start_ok(song):
    return song != 255


class Model:
    def __init__(self, db):
        self.db = db
        self.state = "INSERT"
        self.cart = None
        self.track = -1
        self.track_samples = 0

    def snapshot(self):
        return {"state": self.state, "track": self.track, "track_samples": self.track_samples}

    def _error(self):
        self.state, self.track, self.track_samples = "ERROR", -1, 0

    def _start_from(self, t, d):
        n = len(self.cart["tracks"])
        for _ in range(n):
            if start_ok(self.cart["tracks"][t]):
                self.state, self.track, self.track_samples = "PLAYING", t, 0
                return
            t = (t + d) % n
        self._error()

    def cart_in(self, n, crc):
        """Returns True if the box handled the insert (it was waiting for a cart)."""
        if self.state != "INSERT":
            return False
        hit = None
        if n > 0:
            hit = next((e for e in self.db if e["crc32"] == crc and e["prg_size"] == n), None)
        if hit is None:
            self.state = "UNKNOWN"
            return True
        self.cart = hit
        if not hit["tracks"] or not open_ok(hit):
            self._error()
            return True
        self._start_from(0, +1)
        return True

    def cart_out(self):
        self.state, self.cart, self.track, self.track_samples = "INSERT", None, -1, 0

    def button(self, name):
        if self.state not in ("PLAYING", "PAUSED"):
            return
        n = len(self.cart["tracks"])
        if name == "PLAY":
            self.state = "PAUSED" if self.state == "PLAYING" else "PLAYING"
        elif name == "NEXT":
            self._start_from((self.track + 1) % n, +1)
        elif name == "PREV":
            self._start_from((self.track - 1) % n, -1)

    def render(self, chunks):
        """Silence never reaches the 5 s guard here (test DBs use max_seconds <= 2), so only the time limit
        can advance a track."""
        for _ in range(chunks):
            if self.state != "PLAYING":
                return
            self.track_samples += CHUNK
            if self.track_samples > self.cart["max_seconds"] * RATE:
                self._start_from((self.track + 1) % len(self.cart["tracks"]), +1)


def predict(db, events, lines):
    """Predictions for every sim output line, aligned with `lines`. The sim's IN lines supply the dump result,
    and an auto OUT line is expected right after every IN whose dump was pulled."""
    m = Model(db)
    out = []
    i = 0
    for ev in events:
        kind = ev[0]
        if kind == "IN":
            dump = lines[i].get("dump") if i < len(lines) else None
            pulled = False
            if m.state == "INSERT":
                if dump is None:
                    raise AssertionError(f"line {i}: IN in INSERT but the sim reports no dump")
                m.cart_in(dump["n"], int(dump["crc32"], 16))
                pulled = dump["pulled"]
            out.append(m.snapshot())
            i += 1
            if pulled:
                m.cart_out()
                out.append(m.snapshot())
                i += 1
            continue
        if kind == "OUT":
            m.cart_out()
        elif kind == "RENDER":
            m.render(ev[1])
        else:
            m.button(kind)
        out.append(m.snapshot())
        i += 1
    return out
