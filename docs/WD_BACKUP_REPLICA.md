# HomeHub supplemental WD replica

The #97 source candidate adds a daily replica of completed Latitude SQLite
snapshots. The existing owner-reported encrypted fixture roundtrip and
independent offline recovery stand. This runbook is for the reviewed candidate
and the separately authorized owner-local rollout. [Approval](https://github.com/agatte/home-hub/issues/97#issuecomment-7666031374) · [Implementation and recovery handoff](https://github.com/agatte/home-hub/issues/97#issuecomment-7666310991)

## What gets replicated

The local 04:30 job keeps its existing seven-day snapshots and offsite
arrangement. The replica shares its `.backup.lock` only while copying the
newest regular `home_hub_YYYYMMDD_HHMMSS.db` from `~/home-hub/data/backups`.
It requires today's host-local filename time in the 04:30–04:49:59 start
window, an age of at most 12 hours, and no partial or journal sidecars for
that snapshot. A missed window stops the attempt, even if a later manual
snapshot is present. The window indicates the expected time of the file,
since the current backup leaves no trusted record identifying which run
created it or whether backend restoration and postflight succeeded. A manual
snapshot inside that window cannot establish that the scheduled job ran. It
checks a private read-only copy with
`PRAGMA quick_check(1)`. The existing job publishes a verified DB before
its optional backend restoration and health check. A replica receipt proves
the snapshot roundtrip. Use the existing backup job's reporting for the
outcome of backend restoration and the rest of that job.

The replica runs under an independent lock. It checks both `travel-mode` and
`returning-home` across a stable observation of their parent directory. It
checks again after child commands and before publication and success. A local
guardian holds the replica lock while the child process group can write, and
cancels it on a marker, timeout or CLI death. Each attempt has a unique scratch
directory. This observes Travel without an atomic admission fence with the
host controller. A remote command admitted before a transition can still
complete. If strict exclusion is required, leave the schedule disabled until a
separately reviewed coordination change is approved. Lifecycle authority and
service startup stay with the existing host controller.

The source cap is 512 MiB. Check capacity for two artifacts, up to about
1.01 GiB total scratch. Staging and each tool launch require 128 MiB of reserve
in addition to the planned local writes. The download process receives a hard
file-size limit equal to the trusted ciphertext size in the intent or receipt.
GPG listing and encryption have their own output ceilings. The stage copy is
budgeted 20 seconds under the shared lock, SQLite checking 30 seconds,
each child at most 90 seconds and the run eight minutes. An abrupt power
loss or SIGKILL can leave a mode-0400 or mode-0600 scratch file in the private
state directory. Once the replica lock is free, the next invocation removes
only the job's known files in its private attempt directories and starts in a
new directory. Use owner-controlled local storage. If the OS cannot reap a
child blocked in kernel I/O, leave the run blocked until the OS releases it.

## Owner-local preflight and installation

1. Obtain independent security and data-integrity review of the exact tree
   and the applicable CI. Use the existing approved `scripts/deploy.sh`
   route for any authorized source deployment. Obtain separate exact
   approval for any deployment step that restarts the backend. Confirm the Latitude checkout
   matches the reviewed deployed revision and the host is HOME.
2. Reuse the approved .210-only SFTP identity, restricted account and
   independently verified host key from the fixture. Confirm the source
   bind address and server-side source restriction, public-key-only
   authentication, and the `/files` jail. Within the jail, create and verify
   the new empty `/files/homehub-replica-v1` directory for this one writer.
   Check that the directory and its parent cannot be redirected, replaced or
   written by other clients. Use the existing owner-local route for this
   bounded setup. The job requests only this namespace. Existing shares and
   fixture locations remain outside it.
3. Before real snapshots, verify the deployed client and WD server support
   its exact OpenSSH batch operations in that namespace using an authorized
   synthetic fixture. In particular, `ln old new` must negotiate
   `hardlink@openssh.com`, publish a completed file atomically, and fail
   without changing an existing destination. Acknowledge that a dropped
   connection may outlive the client. Confirm batch errors are nonzero for
   `mkdir`, `put`, `get` and `ln`, and that the final file reads back with
   identical bytes. Verify the negotiated
   host key and authentication policy, scratch capacity, DB format, throughput
   and clock against the actual client/server versions. The previously accepted
   fixture proves encryption and independent recovery. This acceptance step
   covers the new publication protocol with the older server. If compatibility
   fails, leave the replica disabled and return to #97 for a reviewed change.
   Acceptance also requires a capacity and reconciliation plan for retained
   staging links and any uncertain partial upload. The job cannot clear them.
4. As the Latitude backup operator, prepare the three input files locally
   using the existing approved identity and exported public key. Set
   `OWNER_SFTP_PRIVATE` to the path of the existing dedicated private
   identity, `OWNER_HOST_PIN` to the independently verified single
   `IPv4 key-type public-key` known-hosts line in a local file, and
   `OWNER_RECIPIENT_PUBLIC` to the exported **public** recipient file. The
   job uses `~/home-hub` and the same UID as the existing snapshot and
   health reader. First-install commands follow. If files already exist,
   reconcile their ownership and the receipt history before reusing them.

   ```bash
   umask 077
   cfg="$HOME/.config/home-hub/backup-replica"
   state="$HOME/.local/state/home-hub/backup-replica"
   : "${OWNER_SFTP_PRIVATE:?}" "${OWNER_HOST_PIN:?}" "${OWNER_RECIPIENT_PUBLIC:?}"
   test ! -e "$cfg" && test ! -L "$cfg" && test ! -e "$state" && test ! -L "$state" || exit 1
   install -d -m 0700 -- "$cfg" "$cfg/gpg" "$state"
   install -m 0600 -- "$OWNER_SFTP_PRIVATE" "$cfg/identity"
   install -m 0600 -- "$OWNER_HOST_PIN" "$cfg/known_hosts"
   /usr/bin/gpg --no-options --homedir "$cfg/gpg" --import "$OWNER_RECIPIENT_PUBLIC"
   /usr/bin/gpg --no-options --homedir "$cfg/gpg" --batch --with-colons \
     --with-fingerprint --with-subkey-fingerprint --list-keys
   ```

   Create `$cfg/config.json` with mode 0600 using the following shape.
   Replace every placeholder locally. Independently match the full encryption
   **subkey** fingerprint to the owner-held recovery public-key record. Use its
   uppercase hex characters. The public-only ring must contain one usable
   certification primary with no encryption capability of its own, at least one
   user ID, and exactly one usable encryption-only subkey matching the pin.
   Extra primaries, extra subkeys and additional restricted decryption subkeys
   (GnuPG capability `r`) fail closed, including when unusable subkeys are listed.
   Verify the installed GnuPG produces one public-key recipient packet for the
   pinned subkey and integrity-protected ciphertext in the synthetic acceptance
   run. Allow only the reviewed layout and CLI version. Keep
   the SSH identity directory free of adjacent certificates and default
   identities. The client uses the explicitly named identity, the one host pin,
   and hard-fails if batch authentication or strict host verification fails.

   ```json
   {
     "host": "<WD IPv4 address from the pinned fixture>",
     "bind_address": "<approved Latitude IPv4 address>",
     "user": "<approved restricted SFTP account>",
     "recipient_subkey": "<full independently verified encryption subkey fingerprint>"
   }
   ```

5. Approve independent retention of the source verification receipts with
   the owner before relying on disaster recovery. Record the exact trusted
   destination, who can write it, how a copy for each new verified snapshot is
   retained there, and the first verified copy. The approval must cover
   `receipts.json` only and keep it independent of Latitude and the WD write
   account. For example, on the approved owner-local path export a read-only
   copy to that named destination under the replica lock after a successful
   run. Preserve prior copies. A trusted backup of the receipt ledger and the
   previously verified offline GPG recovery key serve different roles. A new
   signing key, automated receipt transport or custody change needs its own
   exact owner approval naming the identity, storage, access and recovery
   paths, followed by independent review. None is provisioned here.
6. After explicit activation approval, run the reviewed job once from the
   owner-local Latitude shell after the normal snapshot has completed.

   ```bash
   /usr/bin/env -i HOME="$HOME" PATH=/usr/bin:/bin \
     /usr/bin/python3 "$HOME/home-hub/scripts/replicate-db.py"
   ```

   Copy the trusted source receipt to the approved destination and run the
   recovery check below using the first real encrypted snapshot retrieved
   to the PC through the approved reader path. Review the retention plan in
   dry-run. For the user `anthony`, use `crontab -e` to add this one
   independent line after successful preflight and owner approval. Align
   with the snapshot job's timezone and confirm the first scheduled run
   starts after actual snapshot completion. There is one retry after three
   minutes if the first attempt exits nonzero.

   ```cron
   50 4 * * * { /usr/bin/env -i HOME=/home/anthony PATH=/usr/bin:/bin /usr/bin/python3 /home/anthony/home-hub/scripts/replicate-db.py || { /usr/bin/sleep 180; /usr/bin/env -i HOME=/home/anthony PATH=/usr/bin:/bin /usr/bin/python3 /home/anthony/home-hub/scripts/replicate-db.py; }; } >/dev/null 2>&1
   ```

   Verify a natural scheduled run, receipt preservation, and the existing
   internal monitoring signal before accepting operation. In the existing
   private Uptime Kuma monitoring workflow, inspect `GET /health` at
   `backup_replica`. Review `status`, `last_result`, `last_attempt_at`,
   `last_verified_snapshot_at`, `last_verified_at`, `age_seconds`,
   `attempt_age_seconds`, `attempt_stale` and `snapshot_stale`. The age flags
   are independent of the reason, so an old paused or failed attempt remains
   visibly paused or failed while also showing its age.
   A missing record is `not_configured`. A failed, stale or invalid record
   calls for operator review. A successful snapshot ages to stale at
   30 hours. Travel reports `paused` when the scheduled job observes it.
   Verify failure reporting through an authorized bounded test window.
   Public ping, guest routes and core readiness do not depend on the WD.

## Publication, recovery and 30-day retention

Only ciphertext goes over SFTP. The job durably journals an intent before
requesting exclusive creation of a unique staging directory. It verifies a
download of the completed upload against the local ciphertext, attempts a
no-replace hard link, and verifies the final download before recording a
receipt. The job retains the staging link and records its exact stage ID in
the v2 journal. There are no remote remove or rename commands. The journal
binds the namespace profile, selected snapshot, stage, and ciphertext sizes
and SHA-256 digests to the source verification time. A retry confirms the actual
download bytes against journal evidence. Matching names alone establish
neither ownership nor success.

An ambiguous stage creation, unreadable or mismatched stage, unknown existing
final, or stale unpublished intent can hold the job. Preserve `receipts.json`
and all remote objects. The ledger bounds tracked receipts and their stages
to 128, plus an outstanding intent only while below that limit. Successful
staging and final names are hard links to one payload on a compatible WD, so
each stage retains a name and inode reference with storage consequences when
either name is removed later. Before enabling any standing schedule, the owner
must approve an exact reconciliation and storage plan. Verify the exact
journal stage and both remote identities through the approved operator path.
Any unlink requires its own review of ownership and the verification-to-unlink
race, then explicit approval. Preserve old ledgers for restore provenance.
A changed target host pin or recipient requires separate reviewed enrollment
and retention handling for the prior receipts. A host timezone change also
requires reviewing the snapshot-time and receipt mapping before retrying.
WD can lose or withhold
objects at any time. The Latitude owner UID is trusted by the local ledger,
and compromise of that UID defeats subsequent local receipt authenticity.

On a trusted PC, select the exact timestamped ciphertext through the
authorized reader path. Use an independently preserved copy of the trusted
source ledger from before any incident. Source provenance comes from that
ledger and its verified hashes. OpenPGP modification detection protects the
encrypted message, but anyone holding the recipient public key can produce a
different valid ciphertext. With missing, ambiguous or untrusted receipt
evidence, treat the object as unverified and stop rather than restoring it.

After obtaining the approved independent receipt and downloaded ciphertext,
use a new private directory on encrypted PC storage, and the verified
separate offline recovery keyring. The following example runs on that PC
using a shell with Python and GnuPG. Set `RECEIPTS`, `CIPHER`,
`RECOVERY_GPG_HOME` and `RESTORE_PARENT` to the exact owner-local paths first.

```bash
set -eu
umask 077
: "${RECEIPTS:?}" "${CIPHER:?}" "${RECOVERY_GPG_HOME:?}" "${RESTORE_PARENT:?}"
restore_dir="$(mktemp -d "$RESTORE_PARENT/homehub-restore.XXXXXXXX")"
artifact="${CIPHER##*/}"
install -m 0400 -- "$CIPHER" "$restore_dir/cipher.gpg"
cat > "$restore_dir/verify.py" <<'PY'
import hashlib
import json
import re
import sqlite3
import sys
from pathlib import Path

ledger, artifact, filename, phase = sys.argv[1:]
if not re.fullmatch(r"home_hub_[0-9]{8}_[0-9]{6}\.db\.gpg", artifact):
    raise SystemExit("Unexpected artifact name")
if Path(ledger).stat().st_size > 128 * 1024:
    raise SystemExit("Unexpected receipt ledger size")
receipt_file = json.loads(Path(ledger).read_bytes())
receipt = receipt_file.get("receipts", {}).get(artifact.removesuffix(".gpg"))
if (receipt_file.get("version") != 2 or not isinstance(receipt, dict)
        or receipt.get("name") != artifact.removesuffix(".gpg")
        or type(receipt.get("snapshot_at")) is not int
        or type(receipt.get("verified_at")) is not int
        or not 0 < receipt.get("snapshot_at", 0) <= receipt["verified_at"]):
    raise SystemExit("Missing trusted verification receipt")
file = Path(filename)
size = receipt[phase + "_size"]
digest = hashlib.sha256()
with file.open("rb") as stream:
    if file.stat().st_size != size:
        raise SystemExit("Receipt size mismatch")
    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
        digest.update(chunk)
if digest.hexdigest() != receipt[phase + "_sha256"]:
    raise SystemExit("Receipt digest mismatch")
if phase == "plain":
    with sqlite3.connect(file.resolve().as_uri() + "?mode=ro&immutable=1", uri=True) as db:
        if db.execute("PRAGMA quick_check(1)").fetchall() != [("ok",)]:
            raise SystemExit("SQLite quick_check failed")
PY
python3 "$restore_dir/verify.py" "$RECEIPTS" "$artifact" "$restore_dir/cipher.gpg" cipher
gpg --no-options --homedir "$RECOVERY_GPG_HOME" --no-auto-key-retrieve \
  --output "$restore_dir/restored.db" --decrypt "$restore_dir/cipher.gpg"
python3 "$restore_dir/verify.py" "$RECEIPTS" "$artifact" "$restore_dir/restored.db" plain
```
Treat partial decrypted output as sensitive and discard it through the PC's
approved local procedure if decrypt or either check fails. On success record
only sanitized evidence on #97, preserve the offline key custody, and clean
the PC fixture according to the approved procedure. Installing a recovered
DB on Latitude is a separate authorized recovery action.

To produce the retention plan as the Latitude operator, run:

```bash
/usr/bin/env -i HOME="$HOME" PATH=/usr/bin:/bin \
  /usr/bin/python3 "$HOME/home-hub/scripts/replicate-db.py" --retention-plan
```

The plan requires a fresh matching successful status, no pending operation
and valid local receipts. It re-downloads the newest verified copy and up to
eight candidates strictly older than 30 elapsed days. The newest verified
copy is always excluded. Any readback error produces a failure without a
partial candidate list. Foreign paths and unreceipted files are outside
scope. The ledger holds at most 128 receipts. Arrange the retention review
well before capacity is reached. This candidate ships dry-run only. Enable
any future deletion only after an exact owner-approved plan and separate
review of deletion semantics and the risk of a remote object changing
between verification and unlink. Never approve deletion on names alone.

## Owner-local rollback

Remove the single 04:50 replica line with `crontab -e`. Let any current
invocation and its possible retry finish before withdrawing the configuration.
The scheduled pair has a 19-minute run budget including the retry delay.
Confirm the original 04:30 and offsite arrangements in the existing schedule.
Preserve WD objects, trusted receipts and offline recovery custody. If this
job has run, quiesce it and withdraw its status under the replica lock. Check
for an abandoned private attempt and handle its plaintext with the approved
owner-local cleanup. Keep the receipt ledger and any uncertain stage intact.

```bash
umask 077
state="$HOME/.local/state/home-hub/backup-replica"
if [ -f "$state/replica.lock" ]; then
  (
    /usr/bin/flock -n 9 || exit 1
    /usr/bin/rm -f -- "$state/status.json" "$state/status.new"
    if [ -d "$state/scratch" ] && [ ! -L "$state/scratch" ]; then
      /usr/bin/find -P "$state/scratch" -maxdepth 2 -mindepth 1 -print
    fi
  ) 9<"$state/replica.lock"
fi
```

A source rollback, if needed, uses the established approved deployment route.
Obtain exact approval for any restart that rollback would cause.
Host transition markers have their existing authority. Firmware, WD reboot
and route persistence, obsolete OS and disk health remain outside this
rollout. #97 closes after the original revised operational acceptance and
owner acceptance, including retention, have been recorded.
