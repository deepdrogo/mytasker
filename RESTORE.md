# Restoring MyTasker from a backup

Database backups live in **DrogoVault**. Every day the agent on the production server dumps the PostgreSQL
database (`main` → `mytasker`), encrypts it on the server with `age` and uploads it to the hub. The hub cannot
read the backups: only the private age key (kept offline by the owner) can decrypt them.

The code itself is on GitHub: `main` is the working branch, and `drogovault/snapshots` holds a snapshot of the
full working tree from each backup.

## Restore

1. Download the backup (`.age` file) from the DrogoVault panel.
2. Put the private age key into a file, e.g. `key.txt` (never commit it).
3. On the server, run:

   ```bash
   bash scripts/drogovault-restore.sh <file.age or decrypted folder> --identity key.txt
   ```

   The restore targets default to the databases configured in `/etc/drogovault-agent` on that server.

Stop the app first (`systemctl stop mytasker-web mytasker-worker mytasker-beat`) if you restore over the live
database, and start it again afterwards.
