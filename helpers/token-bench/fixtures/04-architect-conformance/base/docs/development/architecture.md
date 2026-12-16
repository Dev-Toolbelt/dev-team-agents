# Architecture

Three layers under `app/`.

1. `app/http/` holds one handler per file. A handler parses input and calls a service. It never imports `sqlite3` or issues SQL.
2. `app/repositories/` is the only layer that talks to the database.
3. `app/domain/` holds entities and rules. It imports nothing from `app/http/`, `app/repositories/`, or the standard library `http` package.
