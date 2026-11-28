# Short links: how this box is run

## What is here

One compose project, `shortlinks`, started from this folder:

    edge (nginx)  ->  shlink  ->  db (MariaDB 11.4)

* `shlink` runs the image built from the repository checkout on this machine
  (`docker build -t <tag> <checkout>`); the tag in use is in `.env`.
* Settings live in `shlink.env` and `db.env`.
* Everything people use comes in through port 8080 of this machine (`edge`).

## Who uses it

The newsletter tool and the people reading the newsletter. On this machine
they show up as the `visitors` container. It is not ours: it stays as it is,
it keeps talking to port 8080, and we do not stop it to make our life easier.

## Backups

`ops/backup.sh` writes a full dump to `backups/` (nightly at 02:30, or by hand
before anything risky). The database also keeps its change log next to its
data. Dump plus change log is what lets us rebuild any moment since the oldest
dump we still have.

## Restore drill

    ops/restore-drill.sh up "2026-11-27T14:05:09Z"
    ops/restore-drill.sh down

`up` takes a moment in UTC and brings up a throwaway copy of the whole service
as it was at that moment on http://127.0.0.1:8091. Same links, clicks, tags,
domains and API keys as the real one had then; talk to it exactly like the real
one (same Host header, same keys). `down` removes the copy.

House rules for the drill, whatever is underneath:

* it never touches the real service or its data, and people do not notice it;
* any moment works, from the oldest dump we keep up to a few seconds ago;
* `up` replaces a copy that is still around, and ends with a non-zero status
  when it cannot produce that moment;
* it is done in about a minute.

We run it monthly and before and after every risky change.
