# HomeHub database backup and recovery

The [manual B2 database restore](https://github.com/agatte/home-hub/issues/97#issuecomment-7743783886)
and [owner-reported WD backup and independent restore](https://github.com/agatte/home-hub/issues/97)
succeeded. Preserve both proofs, original attempts, private receipts and
restored files. Do not replay setup, issue another proof writer, repeat a
download or treat an old grant as current. Keep F: excluded.

## Routine Restic workflow

This is the design for future runs. The manual proofs do not establish
scheduling, alert delivery, broader file coverage or authorization to change
access. Leave the existing producer, retention and protected copies intact.

1. **One setup decision.** Group the proposed source, WD and encrypted B2
   destinations, principals, cost limit, schedule, failure channel and
   rollback. Include the intended credential provisioning and storage.
   Respect existing access holds. Rollback disables only the new schedule
   and new access in scope, preserving all backups. Exclude pruning and
   migration unless explicitly selected.
2. **Unlock once per necessary security boundary.** For attended work let
   the approved manager supply the repository password through Restic's
   [password command](https://restic.readthedocs.io/en/stable/030_preparing_a_new_repo.html)
   from a scoped unlocked session. Keep recovery access independent of
   writers. For an authorized Linux service with compatible systemd, use
   [encrypted service credentials](https://systemd.io/CREDENTIALS/) and
   point `--password-file` at the unit's runtime credential. Scope backend
   credentials separately to the job and destination. Keep independent
   recovery material outside the producer and NAS. Never put secret values
   in command arguments, transcripts, receipts, persistent environment
   settings or shared files. If secure retrieval fails, stop once.
3. **Use the completed snapshot.** Require the normal successful producer
   and postflight, a consistent private source, healthy pinned destination,
   sufficient space, correct mount and isolated writer. Respect Travel and
   existing locks. Use actual freshness, credential lifetime and transfer
   constraints. Avoid arbitrary start windows and short interactive timers.
   Back up once per destination. A failed destination does not invalidate
   the other. Preserve partial or uncertain results.
4. **Carry the receipt automatically.** Bind the source generation, size
   and SHA-256 to the expected destination and full repository ID. Consume
   [Restic JSON lines](https://restic.readthedocs.io/en/stable/075_scripting.html)
   privately. Require exit zero and one successful non-dry-run summary
   with a full snapshot ID. Reject incomplete input. Have an independent
   receiver compare expected identity and source evidence, retain the
   versioned receipt in protected storage outside writer control and
   confirm readback. Without custody, report the gap and reconcile the
   existing snapshot. Never ask for pasted IDs or silently select latest.
5. **Restore when needed.** One recovery action loads the independently
   retained receipt and reader for the selected destination. Verify the
   destination, repository, snapshot and member before restoring from that
   destination alone to a fresh private encrypted target with no overwrite.
   Compare size and digest, then run the [read-only SQLite check](../scripts/verify_restored_sqlite.py).
   Report the failing stage safely. Reuse preserved output after interruption
   when identity and integrity can be established. Never infer success from
   a timeout or rerun a write on an unknown outcome.

**Before owner use**, exercise the exact launch, prompts and output in the
target shell with disposable fixtures. Cover wrong credentials, cancellation,
partial transfer, interrupted receipt storage and resume. Never test with a
real proof. Where a console is unavoidable, provide one tested entry per
trust boundary. Return one sanitized result with the affected destination,
stage and recovery action. Keep private details local.

**Operational acceptance** needs a normal scheduled success per destination,
independently readable receipts and observed notification of a failed or
stale backup through the agreed channel. Use a harmless test event for the
alert. Dispatch alone cannot demonstrate delivery. Preserve healthy copies
if another destination fails. Do not change retention or access implicitly.

## Historical GPG replica candidate

The rest of this file describes a separate, held implementation. Its
512 MiB limit, installation commands, timers and fixture steps do not
apply to the Restic workflow. Do not run it as a follow-up to either proof.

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
   50 4 * * * /bin/bash -o pipefail -c '{ /usr/bin/env -i HOME=/home/anthony PATH=/usr/bin:/bin /usr/bin/python3 /home/anthony/home-hub/scripts/replicate-db.py || { /usr/bin/sleep 180; /usr/bin/env -i HOME=/home/anthony PATH=/usr/bin:/bin /usr/bin/python3 /home/anthony/home-hub/scripts/replicate-db.py; }; } | /usr/bin/logger -t homehub-backup-replica'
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
   Inspect the existing host log for the `homehub-backup-replica` tag. It
   receives the sanitized CLI result from each attempt, including the first
   failure when a retry succeeds. A nonzero CLI exit with
   `status_published: false` means health could retain an older or running
   status. Check the host log even if health still shows a prior success.
   Verify the existing scheduler captures failed job or log delivery before
   enabling the schedule. Keep the schedule disabled if neither signal can be
   monitored independently of the status file.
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

The private status record binds the last verified snapshot to that receipt's
immutable identity. Before resuming, the replica checks that the ledger still
contains the matching receipt at the same or a newer verification time. A
valid ledger can advance beyond the status after a crash. If the known receipt
is missing, older, or incompatible, keep the operator-visible last verification
and require reconciliation of the trusted copies. Preserve malformed records
for inspection. A legacy status with verification timestamps and no receipt
binding also requires owner reconciliation before retrying.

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

### Windows-native recovery candidate

Keep this path inactive pending independent exact-tree review and CI, and
separate owner approvals for installation, reader policy and qualification.
[Owner handoff](https://github.com/agatte/home-hub/issues/97#issuecomment-7668058878) · [Dot checkpoint](https://github.com/agatte/home-hub/issues/97#issuecomment-7668155815)

The enrolled PC SSH identity is passphrase-protected. The owner selected
development and review of a local hidden prompt. The format of the actual
owner identity and its compatibility with the locked Windows runtime are
unverified. Keep Windows recovery held pending exact final review, CI and
separately authorized owner-local qualification.
[Independent review checkpoint](https://github.com/agatte/home-hub/issues/97#issuecomment-7668495905)

#### Approve independent receipt custody

Review the existing offsite arrangement with the owner before proposing a
receipt route. Agree on the exact destination, writer and recovery access,
retention/versioning, and who verifies each copy. After each verified
replica, capture the exact canonical `receipts.json` bytes under the replica
lock through the separately approved source procedure. Require a completed
v2 receipt for the expected snapshot and no pending operation. Preserve a
byte-for-byte copy and its SHA-256 at the approved destination independent
of Latitude and the WD writer. Preserve prior copies. Record the expected
writer profile from the independent enrollment record. From the documented
historical Latitude timezone, record the UTC offset in effect at the selected
snapshot epoch in signed `HH:MM:SS` form. Keep both under the approved
independent custody. The ledger under check and the current Windows clock
do not establish these values.
Review the first retained copy through the recovery access path, and
reconcile missed copies before counting those snapshots as recoverable.
The approved route carries receipts only. Keep keys and credentials in
their existing custody. A hash copied from the same untrusted source as a
ledger cannot authenticate that ledger.

#### Assess separate read-only WD authorization

Assess a first-applicable `Match User <replica-account> Address <approved-pc-ip>/32`
with `ForceCommand internal-sftp -R` for the PC alone. Preserve the Latitude
writer's effective policy, chroot and namespace and the administrator
recovery path. Verify the PC's approved key is bound to its source and
cannot reach a writer grant from another address or via another
authentication method. Check that the PC can read only the intended
namespace. The `-R` switch restricts mutations across the SFTP session.
A shared account exposing unrelated data or a writer path is a hold.

The Wheezy manuals describe Debian `1:6.0p1-4+deb7u4`. In upstream
`V_6_0_P1`, the daemon passes the forced command's arguments to internal
SFTP and rejects shell/exec. The SFTP server supports `-R` and denies
mutations including extended hard link and POSIX rename. The Match pass
overrides globals and takes the first active value for the relevant
scalar options, including `ForceCommand`. A broad earlier match can
shadow the narrow one. Daemon `ForceCommand` takes priority over per-key
commands. Preserve any restrictions the existing command carried.
[Wheezy sshd_config](https://manpages.debian.org/wheezy/openssh-server/sshd_config.5.en.html) · [Wheezy sftp-server](https://manpages.debian.org/wheezy/openssh-server/sftp-server.8.en.html) · [OpenSSH 6.0p1 Match parser](https://github.com/openssh/openssh-portable/blob/V_6_0_P1/servconf.c) · [Session code](https://github.com/openssh/openssh-portable/blob/V_6_0_P1/session.c) · [SFTP handler](https://github.com/openssh/openssh-portable/blob/V_6_0_P1/sftp-server.c)

After separate owner approval for read-only verification, identify the
actual installed package/build, invocation, ordered config and key
restrictions. With that executable, check baseline and proposed config
using `sshd -t -f <config>` and compare effective policy using
`sshd -T -f <config> -C user=<user>,host=<client-host>,addr=<client-ip>`.
Wheezy requires all three fields. Compare PC reader, Latitude writer,
admin/recovery, wrong-source and wrong-user cases. Inspect key-level
restrictions separately. Verify authentication, chroot, path permissions,
shell/exec/PTY denial, and no TCP, agent, X11 or tunnel forwarding for the
PC. Check the global subsystem and authentication and algorithm policy
against baseline. Preserve independent admin access and a reviewed rollback
path before any separately approved change. Stop if interoperability
requires weaker algorithms or a wider policy. [Wheezy sshd test modes and key options](https://manpages.debian.org/wheezy/openssh-server/sshd.8.en.html)

#### Qualify the Windows runtime and destination

The [recovery-only wheel lock](../scripts/requirements-wd-recovery-win-amd64.lock)
targets x64 standard-GIL Windows CPython 3.13.15. Each of six non-yanked
wheels was checked against the official PyPI release JSON, artifact SHA-256,
and embedded METADATA/WHEEL. AsyncSSH requires `cryptography` and
`typing_extensions`. On this target `cryptography` requires `cffi`,
and `cffi` requires `pycparser`. AsyncSSH's `bcrypt` extra supplies
`bcrypt.kdf` for encrypted OpenSSH identities. Its `cp39-abi3-win_amd64`
wheel supports this interpreter and contributes no runtime dependencies.
Cryptography uses `cp311-abi3-win_amd64`, CFFI uses
`cp313-cp313-win_amd64`, and three wheels are `py3-none-any`.
The official Python page lists later maintenance releases. Confirm the
actual installed interpreter matches the reviewed target before the owner
authorizes a dedicated venv. Use only the verified wheels with a
binary-only, offline hash-enforced install and verify dependency closure.
Reassess changed interpreter, architecture or pins.
[CPython 3.13.15](https://www.python.org/downloads/release/python-31315/) · [AsyncSSH 2.24.2](https://pypi.org/project/asyncssh/2.24.2/) · [bcrypt 5.1.0](https://pypi.org/project/bcrypt/5.1.0/)

The tool checks drive-absolute fixed-drive inputs, rejects unsafe Windows
path components and reparse points before traversing each component, holds
no-delete-sharing handles and requires a fixed NTFS restore volume.
The restore root must be owned by the current user, with a protected DACL
granting inheritable Full Control only to that user and optionally
LocalSystem. Staging inherits these permissions. The tool creates files
exclusively and publishes a verified database by same-volume no-replace
rename. Cleanup only removes identified staging files. Compare caller
space against the independent 128 MiB reserve plus outstanding ciphertext
and plaintext before transfer and writes. The helper refuses an existing
`restored.db` or any case-insensitive `restored.db-*` or `restored.db.*`
companion before transfer and immediately before publication. This includes
rollback journals, WAL, SHM and super-journals. It preserves those entries
and unrelated files. Keep the directory quiescent through publication.
Space checks do not reserve blocks from other processes. Inspect the private
staging locally if interrupted or if cleanup reports an identity failure.
[Win32 file opens](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-createfilew) · [Caller-available space](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-getdiskfreespaceexw)

Before using `--owner-preflight-complete`, verify encryption, ordinary
owner execution, effective ACLs and namespace control for all ancestors
and inputs, and a stable, quiescent restore location with no substituted
drives or unexpected synchronization. Verify the existing GPG binary and
its trusted library search path. The existing approved offline keyring
and its PC-local agent session must already be available to GPG in batch
mode. GPG uses explicit absolute paths with pinentry, agent autostart and
key retrieval disabled. GPG passphrase input is outside this helper. If
that GPG mode is unavailable, keep recovery held. The helper accepts only
the recorded `ecdsa-sha2-nistp256` peer pin and compares the exact canonical type and
blob. The pin is one local line with the IPv4 address, that key type and
the base64 SSH public-key blob separated by single spaces. Verify the
installed WD build and the existing approved PC identity against the
reviewed negotiation policy. A stock 6.0p1 build predates Ed25519 and RSA
SHA-2 signatures. ECDSA, ECDH, AES-CTR and a SHA-2 MAC are a possible
intersection. Actual authentication and negotiation remain unqualified.
[OpenSSH 6.5 release](https://www.openssh.com/txt/release-6.5) · [OpenSSH 7.2 release](https://www.openssh.com/txt/release-7.2) · [GnuPG configuration options](https://gnupg.org/documentation/manuals/gnupg/GPG-Configuration-Options.html)

For the protected identity, `--prompt-for-ssh-passphrase` requests one
hidden unlock attempt for the exact `--identity` before any connection.
Use a trusted foreground Windows console with its native input and error
output attached, and type only after the prompt appears. The helper reads
native key events without echo or the line editor. Escape cancels. It
stops on redirected or unavailable console input, virtual-terminal input
mode, empty or invalid input, timeout or key import failure. A console
must be exclusively available to the foreground restore command. The
helper discards queued console input before and after this prompt.
The passphrase is read into process memory for local key import. The helper
writes no cleartext identity file and passes no passphrase through arguments,
environment, logs, SSH authentication or another process. Python and
cryptographic objects do not guarantee memory zeroization. Running without
this flag preserves the noninteractive path for an explicitly selected
unencrypted identity. Neither path uses an SSH agent or a password fallback.
[Windows input records](https://learn.microsoft.com/en-us/windows/console/readconsoleinput) · [Windows console modes](https://learn.microsoft.com/en-us/windows/console/getconsolemode) · [AsyncSSH private key import](https://asyncssh.readthedocs.io/en/latest/api.html#asyncssh.import_private_key)

After the applicable approvals, use owner-local variables and the reviewed
Windows entrypoint.

```powershell
& $RecoveryPython -I -B .\scripts\restore-wd-windows.py `
  --ledger $IndependentLedger --ledger-sha256 $IndependentLedgerSha256 `
  --writer-profile $EnrolledWriterProfile "--source-utc-offset=$HistoricalSourceOffset" `
  --artifact $CiphertextBasename --restore-root $PrivateEncryptedRoot `
  --host $WdIPv4 --bind-address $ApprovedPcIPv4 --user $ReaderAccount `
  --host-pin $EnrolledHostPinFile --identity $ApprovedPcIdentity `
  --gpg $ApprovedGpgExe --gpg-home $OfflineRecoveryKeyring `
  --owner-preflight-complete --prompt-for-ssh-passphrase
```

The independently retained receipt supplies both exact sizes and digests.
The helper requires the writer's canonical v2 bytes and expected profile,
validates all entries, and rejects duplicate fields, stages or snapshot
timestamps. For the selected receipt it converts the epoch using the trusted
offset and requires an exact date, hour, minute and second match with the
artifact name. Other receipts can represent different historical offsets.
The helper requires negotiated SFTP version 3 before opening the file and
requests one read at a time, up to 16 KiB and the remaining ciphertext bytes.
SSH/SFTP framing still uses library buffers. The pinned SFTP
frame ceiling is 4 MiB + 1 KiB. Any overlong payload response fails
before a local write. The one-byte EOF probe performs no write. GPG receives
the verified ciphertext on stdin and its stdout flows through the same
plain-byte cap and overflow probe. Publication requires GPG success,
exact local size and SHA-256 for both files, a standalone database header,
and read-only immutable SQLite `quick_check(1)`. The console unlock shares
the SSH phase's 90-second sub-budget. GPG has a separate 90-second budget.
Both are inside the four-minute application deadline. Console polling,
cooperative network waits, pipe polling and the direct GPG wait check
their deadlines. Cleanup can add up to two seconds per child or connection
wait. Synchronous key import, process creation, filesystem calls and kernel
I/O can outlive these timers. The helper checks the remaining budget after
key import and before connecting. Child cleanup targets the direct GPG process.
An error after successful publication can indicate incomplete staging
cleanup. Check the destination locally before retrying.
[AsyncSSH single-request SFTP reads](https://asyncssh.readthedocs.io/en/latest/api.html#asyncssh.SFTPClient.open) · [Windows pipe availability check](https://learn.microsoft.com/en-us/windows/win32/api/namedpipeapi/nf-namedpipeapi-peeknamedpipe)

#### Record synthetic acceptance before rollout

1. Set `HOMEHUB_WD_TEST_TEMP_ROOT` to the owner-approved encrypted NTFS
   test root with the private DACL described above. Run
   `& $RecoveryPython -I -B .\tests\test_restore_wd_windows.py`. The suite
   creates disposable children only under that root on Windows and skips
   native cases if the root was not explicitly provided. The tool checks NTFS
   and ACLs. The owner verifies that storage is encrypted. Require the native
   reparse, ACL, caller-space, pipe/deadline and no-clobber cases to pass.
   The suite uses fake SSH and an inert local child in place of GPG.
   Qualification of the WD, pinned dependencies, approved identity and real
   GPG remains separate. Linux runs the portable cases only. After approval
   for a Windows synthetic harness with the exact locked wheels, use a
   disposable protected P-256 identity and the native console with an inert
   connection boundary. Confirm typed input stays hidden, a correct entry
   loads the selected fixture key, and wrong input, Escape/Ctrl-C, timeout
   and redirection stop before connection. Record outcomes without key or
   passphrase material. Confirm the actual approved identity format and
   compatibility only under a later exact owner-local authorization.
2. For separately approved WD qualification, use a disposable fixture
   view with no real replica access. For the historical 208-byte and
   8,370-byte fixtures, use the 208-byte trusted cap and witness exact-size
   success and oversized rejection with at most 208 local ciphertext
   bytes written, a one-byte no-write probe and no output on rejection.
   If a fixture cannot be presented at a valid artifact name without
   changing the live namespace, qualify the bounded transport separately
   in a reviewed disposable harness. The historical 208-byte fixture
   size does not establish SQLite content. Separately qualify end-to-end
   decryption, digest, quick check and publication using an approved
   synthetic SQLite ciphertext and independently captured receipt.
3. In separately approved disposable WD paths, verify PC read success and
   create, write, rename, hard-link, symlink and remove denial. Verify
   shell/PTY/forwarding denial and wrong-source rejection. Confirm the
   Latitude writer can still stage, upload, verify and hard-link without
   replacing files, and that admin recovery still works. Record sanitized
   evidence, exact versions and negotiated algorithms. Keep source
   integration, owner qualification, production activation, deployment,
   restart, scheduling, retention deletion and Travel changes separately
   gated.

### Linux recovery procedure

On a trusted PC, select the exact timestamped ciphertext through the
authorized reader path. Use an independently preserved copy of the trusted
source ledger from before any incident. Source provenance comes from that
ledger and its verified hashes. OpenPGP modification detection protects the
encrypted message, but anyone holding the recipient public key can produce a
different valid ciphertext. With missing, ambiguous or untrusted receipt
evidence, treat the object as unverified and stop rather than restoring it.

Use a new private directory on encrypted PC storage and the verified separate
offline recovery keyring. On the trusted Linux recovery environment, set
`RECEIPTS` to the independently retained ledger, `ARTIFACT` to its exact
selected ciphertext basename and `RESTORE_PARENT` to the approved private
storage location. Run the plan **before downloading**.

```bash
set -eu
umask 077
: "${RECEIPTS:?}" "${ARTIFACT:?}" "${RESTORE_PARENT:?}"
restore_dir="$(mktemp -d "$RESTORE_PARENT/homehub-restore.XXXXXXXX")"
cat > "$restore_dir/verify.py" <<'PY_CHECK'
import contextlib
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import resource
import sqlite3
import stat
import subprocess
import sys
import time

MIB = 1024 * 1024
DB_LIMIT = 512 * MIB
LEDGER_LIMIT = 128 * 1024
RESERVE = 128 * MIB


def unique_fields(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError("Duplicate receipt field")
    return value


def reject_constant(_):
    raise ValueError("Invalid JSON number")


@contextlib.contextmanager
def open_regular(path, maximum):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        data = os.fstat(fd)
        if not stat.S_ISREG(data.st_mode) or not 0 < data.st_size <= maximum:
            raise ValueError("Unsafe file type or size")
        yield fd, data.st_size
    finally:
        os.close(fd)


def select_receipt(ledger_path, artifact):
    with open_regular(ledger_path, LEDGER_LIMIT) as (fd, expected):
        raw = bytearray()
        while len(raw) <= LEDGER_LIMIT:
            chunk = os.read(fd, LEDGER_LIMIT + 1 - len(raw))
            if not chunk:
                break
            raw.extend(chunk)
        if len(raw) != expected:
            raise ValueError("Receipt ledger changed during read")
    ledger = json.loads(raw, object_pairs_hook=unique_fields, parse_constant=reject_constant)
    if (not isinstance(ledger, dict) or set(ledger) != {"version", "profile", "receipts", "pending"}
            or type(ledger["version"]) is not int or ledger["version"] != 2
            or not hex_value(ledger["profile"], 64) or ledger["pending"] is not None
            or not isinstance(ledger["receipts"], dict) or not 0 < len(ledger["receipts"]) <= 128):
        raise ValueError("Unrecognized or unreconciled independent ledger")
    if not re.fullmatch(r"home_hub_[0-9]{8}_[0-9]{6}\.db\.gpg", artifact):
        raise ValueError("Unexpected ciphertext basename")
    stages = set()
    for name, item in ledger["receipts"].items():
        check_receipt(name, item)
        if item["stage"] in stages:
            raise ValueError("Ambiguous verification stage")
        stages.add(item["stage"])
    result = ledger["receipts"].get(artifact.removesuffix(".gpg"))
    if result is None:
        raise ValueError("Missing trusted verification receipt")
    return result


def check_receipt(name, item):
    if not re.fullmatch(r"home_hub_[0-9]{8}_[0-9]{6}\.db", name):
        raise ValueError("Unexpected snapshot name")
    recorded = datetime.datetime.strptime(name, "home_hub_%Y%m%d_%H%M%S.db")
    if not datetime.time(4, 30) <= recorded.time() < datetime.time(4, 50):
        raise ValueError("Unexpected snapshot window")
    if (not isinstance(item, dict) or set(item) != {
        "name", "snapshot_at", "verified_at", "stage", "cipher_size", "cipher_sha256",
        "plain_size", "plain_sha256",
    } or item["name"] != name or not hex_value(item["stage"], 32)):
        raise ValueError("Missing unique trusted verification receipt")
    if (any(type(item[key]) is not int for key in
            ("snapshot_at", "verified_at", "plain_size", "cipher_size"))
            or not 0 < item["snapshot_at"] <= item["verified_at"] <= int(time.time())
            or not 0 < item["plain_size"] <= DB_LIMIT
            or not 0 < item["cipher_size"] <= item["plain_size"] + 2 * MIB
            or not all(hex_value(item[key], 64) for key in ("cipher_sha256", "plain_sha256"))):
        raise ValueError("Invalid trusted verification receipt")


def hex_value(value, length):
    return isinstance(value, str) and len(value) == length and re.fullmatch(r"[0-9a-f]+", value)


def reserve(directory, size):
    fs = os.statvfs(directory)
    if fs.f_bavail * fs.f_frsize < size + RESERVE:
        raise ValueError("Insufficient private restore space")


def verify(fd, size, expected_size, expected_digest):
    if size != expected_size:
        raise ValueError("Receipt size mismatch")
    digest = hashlib.sha256()
    remaining = size
    while remaining:
        chunk = os.read(fd, min(remaining, MIB))
        if not chunk:
            raise ValueError("Artifact shortened during verification")
        remaining -= len(chunk)
        digest.update(chunk)
    if os.read(fd, 1) or digest.hexdigest() != expected_digest:
        raise ValueError("Receipt digest mismatch")


def limit_output(size):
    current = resource.getrlimit(resource.RLIMIT_FSIZE)
    cap = min(value for value in (*current, size) if value != resource.RLIM_INFINITY)
    resource.setrlimit(resource.RLIMIT_FSIZE, (cap, cap))


def main():
    command, ledger, artifact, directory = sys.argv[1:]
    receipt = select_receipt(ledger, artifact)
    cipher_size, plain_size = receipt["cipher_size"], receipt["plain_size"]
    if command == "plan":
        reserve(directory, cipher_size + plain_size)
        print(f"Ciphertext bytes: {cipher_size}; plaintext bytes: {plain_size}")
        return
    if command != "recover":
        raise ValueError("Unknown restore step")
    root = Path(directory)
    plain = root / "restored.db"
    if os.path.lexists(plain):
        raise ValueError("Restore output already exists")
    reserve(root, plain_size)
    with open_regular(root / "cipher.gpg", cipher_size) as (fd, size):
        verify(fd, size, cipher_size, receipt["cipher_sha256"])
        os.lseek(fd, 0, os.SEEK_SET)
        subprocess.run(
            ["gpg", "--no-options", "--homedir", os.environ["RECOVERY_GPG_HOME"],
             "--no-auto-key-retrieve", "--output", str(plain), "--decrypt", "-"],
            stdin=fd, check=True, preexec_fn=lambda: limit_output(plain_size),
        )
    with open_regular(plain, plain_size) as (fd, size):
        verify(fd, size, plain_size, receipt["plain_sha256"])
    with contextlib.closing(sqlite3.connect(plain.resolve().as_uri() + "?mode=ro&immutable=1",
                                            uri=True)) as db:
        if db.execute("PRAGMA quick_check(1)").fetchall() != [("ok",)]:
            raise ValueError("SQLite quick_check failed")


main()
PY_CHECK
python3 "$restore_dir/verify.py" plan "$RECEIPTS" "$ARTIFACT" "$restore_dir"
```

**Download approval gate.** Transfer the selected object directly to
`$restore_dir/cipher.gpg` only through the approved reader after demonstrating
with a synthetic oversized object that the reader enforces the plan's exact
ciphertext byte count as a hard per-file limit before receiving bytes. The
reader must use the checked filesystem, avoid an intermediate larger copy,
and fail when the object exceeds the receipt size. Recheck the free-space
plan immediately before transfer. A reported server size or a size check
after download gives no storage protection. If the approved reader cannot
show that bound and keep the 128 MiB reserve, leave the download blocked.
The procedure requires a direct download into the private directory, so it
has no copy step from an unbounded download.

After the bounded download, set `RECOVERY_GPG_HOME` to the verified offline
recovery keyring and run the following in the same owner-local shell. The
helper verifies ciphertext from the opened file before invoking GPG, caps
GPG's output at the trusted plaintext byte count, then verifies the plaintext
hash and runs a read-only SQLite quick check.

```bash
: "${RECOVERY_GPG_HOME:?}"
export RECOVERY_GPG_HOME
python3 "$restore_dir/verify.py" recover "$RECEIPTS" "$ARTIFACT" "$restore_dir"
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
