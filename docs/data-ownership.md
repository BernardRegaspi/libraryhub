# Data ownership

Which records stay in Koha and which ULMS stores in PostgreSQL. See plan/plan.md.

## Koha (system of record)

Bibliographic records, items, patrons, circulation, and patron account balances live in Koha. ULMS reads and updates patrons through the Koha staff REST API only.

## ULMS PostgreSQL (`libraryhub` schema)

ULMS owns staff sessions, permissions, audit and operational data, and patron academic extensions:

- **Academic catalog**: colleges, departments, programs, strands, and academic years used for patron filters and import validation.
- **Patron academic overlays**: per-patron college, program, strand, year level, and related fields keyed by Koha `patron_id` (not a copy of Koha patron identity).
- **Import and export jobs**: uploaded files, preview and confirm results, export requests, and job history for the `/import-export` UI.
