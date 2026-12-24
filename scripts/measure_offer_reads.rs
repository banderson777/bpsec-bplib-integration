//! Reproduce the peer-filtered custody lookup with a small SQLite page cache.
use rusqlite::{params, Connection};
use std::{fs, time::Instant};

const OLD: &str = "SELECT id,digest,frame FROM records JOIN custody_offer_peers USING(id)
    WHERE frame IS NOT NULL AND peer=? ORDER BY sequence";
const NEW: &str = "SELECT id,digest,frame FROM records WHERE sequence IN
    (SELECT sequence FROM custody_offer_peers JOIN records USING(id) WHERE peer=?)
    AND frame IS NOT NULL ORDER BY sequence";

/// The observation itself contributes one procfs read to both arms.
fn reads() -> u64 {
    fs::read_to_string("/proc/self/io")
        .unwrap()
        .lines()
        .find_map(|s| s.strip_prefix("syscr: "))
        .unwrap()
        .parse()
        .unwrap()
}

/// Check ordered results and count only query execution after preparation.
fn main() -> rusqlite::Result<()> {
    println!("offers,limit,round,query,reads,elapsed_ns");
    for total in [8, 128, 1024] {
        let mut db = Connection::open("")?;
        db.execute_batch("PRAGMA page_size=2048; PRAGMA cache_size=64;
          CREATE TABLE records(sequence INTEGER PRIMARY KEY,id BLOB NOT NULL UNIQUE,digest BLOB NOT NULL,frame BLOB);
          CREATE INDEX pending ON records(sequence) WHERE frame IS NOT NULL;
          CREATE TABLE custody_offer_peers(id BLOB NOT NULL,peer TEXT NOT NULL,PRIMARY KEY(peer,id)) WITHOUT ROWID;
          CREATE INDEX custody_offer_id ON custody_offer_peers(id);")?;
        let tx = db.transaction()?;
        for n in 1..=total {
            let id = ((total - n) as u128).to_be_bytes();
            tx.execute(
                "INSERT INTO records VALUES(?,?,zeroblob(32),zeroblob(4300))",
                params![n, id],
            )?;
            tx.execute("INSERT INTO custody_offer_peers VALUES(?,'ipn:20.0')", [id])?;
        }
        tx.commit()?;
        for limit in [1, 32] {
            for round in 1..=6 {
                let mut cases = [("old", OLD), ("new", NEW)];
                if round % 2 == 0 {
                    cases.reverse();
                }
                for (name, sql) in cases {
                    let mut stmt = db.prepare_cached(sql)?;
                    db.execute_batch("PRAGMA shrink_memory;")?;
                    let start = reads();
                    let begin = Instant::now();
                    let mut rows = stmt.query(["ipn:20.0"])?;
                    for i in 1..=total.min(limit) {
                        let row = rows.next()?.unwrap();
                        assert_eq!(
                            row.get::<_, [u8; 16]>(0)?,
                            ((total - i) as u128).to_be_bytes()
                        );
                        assert_eq!(row.get_ref(2)?.as_blob().unwrap().len(), 4300);
                    }
                    drop(rows);
                    let elapsed = begin.elapsed().as_nanos();
                    let calls = reads() - start;
                    println!("{total},{limit},{round},{name},{calls},{elapsed}");
                }
            }
        }
    }
    Ok(())
}
