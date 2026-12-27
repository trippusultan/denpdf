```
            ┌──────────────┐
            │  ·  ·  ·  ·  │
         ┌──┤              │
         │  │   den PDF    │
         │  │              │
         │  └──────────────┘
         └──── a quiet den
```

# denPDF

A private print den for files you already own.

You drop a PDF on the desk. You rotate it, split it, shrink it, stamp it, combine it with another. The original stays where you left it — read-only, unedited, un-uploaded. Each job writes a new sheet beside it. Nothing in this house phones a vendor.

This is a personal replacement for the “upload it to someone else’s cloud” loop. It is for leases, receipts, drafts, and the other low-stakes paper that lives on *this* machine. It is not a notary, not a qualified electronic signature, and not Acrobat.

---

## Light the press

One command. First run included.

```bash
node scripts/denpdf.mjs
```

That wakes three quiet machines:

1. **PostgreSQL** on `127.0.0.1:54329` — a local PGlite speaking the Postgres wire. Point `DENPDF_DATABASE_URL` at any Postgres 14+ if you already keep a real one.
2. **The engine** on port `8765` — Python 3.12, FastAPI, pikepdf. LibreOffice and Tesseract if they are on `PATH`; recoverable errors if they are not.
3. **The studio** on port `8080` — drop, open, act.

The same desk in Next.js 15:

```bash
node scripts/denpdf.mjs --next
```

Copy `.env.example` to `.env` before you change ports, the store path, or the database URL. Never commit `.env`. There are no vendor keys to put in it. There is no cloud control plane.

---

## House rules

- No accounts. No billing. No telemetry. No analytics. Nobody to invite except the person sitting at this keyboard (`DENPDF_ACTOR`).
- Every original is written once and locked (`chmod 444`). Jobs never overwrite it.
- Every operation becomes a **versioned output** — a new file, hashed, timestamped, sitting next to the source.
- An append-only ledger records what happened, to which document, with which hash, and whether the file landed in the local store.
- Adding your name writes a name on a copy and can seal a SHA-256. That is a local acknowledgement, not identity proofing, not a regulated e-signature, not something a court would confuse with DocuSign.
- Files expire, download, delete, and backup from the studio. The warning is small and honest: this den is for ordinary paper.

---

## How the den is built

| Room        | Built from                                      | Keeps |
| ----------- | ----------------------------------------------- | ----- |
| Studio      | Next.js 15 + TypeScript (and the preview host)  | The desk: files, page previews, tools |
| Engine      | Python 3.12, FastAPI, pikepdf                   | Merge, split, reorder, rotate, compress, watermark, redact, OCR, convert |
| Catalog     | PostgreSQL                                      | Documents, versions, the ledger, signers, backups |
| Stacks      | A directory you own                             | Immutable originals + one output per job |

```
you  →  studio  →  /engine/*  →  FastAPI
                                  ↳ PostgreSQL   hashes, events, expiry
                                  ↳ originals/   locked, never rewritten
                                  ↳ versions/    one sheet per operation
```

LibreOffice headless turns Word, Excel, and PowerPoint into PDF when `soffice` is installed. Tesseract makes scans searchable when it is. Missing tools do not crash the den — the engine says so, and the desk lets you continue.

What you can do at the desk:

| You want to            | You tap            |
| ---------------------- | ------------------ |
| Join files             | **Combine**        |
| Keep some pages        | **Split**          |
| Turn the page          | **Rotate**         |
| Reverse the order      | **More**           |
| Make a smaller copy    | **Shrink**         |
| Stamp a mark           | **Watermark**      |
| Cover a region         | **More**           |
| Leave a note           | **Note**           |
| Office / image → PDF   | **Add** (auto)     |
| Make text searchable   | **More**           |
| Put a name on a copy   | **More**           |

The original is still in the drawer. Always.

---

## Where the paper lives

Default store — override with `DENPDF_STORE`:

```
data/denpdf/store/
  originals/<id>/original.pdf    # the sheet you brought in. locked.
  originals/<id>/source.*        # Word, image, whatever arrived. also locked.
  versions/<id>/<version>.pdf    # one output per job
  previews/<id>/page-N.png
  backups/<id>.zip
  trash/<id>/
data/denpdf/pg/                  # local PostgreSQL files
```

Export is a zip of that tree. Restore is unzipping it back and keeping the same `DENPDF_DATABASE_URL`. Your files never have to leave the machine to “be safe in the cloud.” They are safe because they never left.

---

## Taking a copy home

In the studio: **More → Download backup**.

Or, from the engine:

```bash
curl -X POST http://127.0.0.1:8765/backup
curl -O http://127.0.0.1:8765/export
```

Keep the zip somewhere you control. A thumb drive. Another disk. A drawer. Not a stranger’s bucket.

---

## Permissions, in one breath

You operate this computer. That is the whole permission model.

Originals cannot be edited in place. Signatures do not verify passports. The ledger is append-only so you can see what the den did, not so a company can. If you would not leave a document on this laptop, do not drop it here either.

---

## Questions at the desk

[Ask about a PDF job](https://github.com/trippusultan/denpdf/discussions/new?category=q-a). Include the tool, page count and the page range you chose. If you need to show the result, recreate it with blank pages numbered by hand. Keep the original on your computer.

## Proving the press

```bash
backend/.venv/bin/python -m pytest -q backend/tests
```

The transformation tests merge, split, rotate, reorder, compress, and watermark without mutating sources. The happy path uploads two PDFs, combines them, rotates a source, and checks that the original bytes and the ledger still agree.

---

## What this den is not

- Not a qualified or regulated electronic signature
- Not government identity verification
- Not full Acrobat-level editing
- Not enterprise document governance
- Not a place for secrets you would not store on this computer
- Not iLovePDF with a different coat of paint — those files go to someone else. These do not.

---

*Colophon.* Ivory paper, dusk ink, a serif on the door. The press is local. The originals do not travel.
