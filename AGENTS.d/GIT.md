# GIT.md — the agent's git identity

> This file ships tracked in the seed. In a project, untrack it once with
> `git rm --cached GIT.md` and keep the file: the `.gitignore` entry only takes
> effect for **untracked** files. Never `git rm` it without `--cached`.
>

Who commits, how commits are signed, where the credentials live, and how a new
project picks this up. **Portable on purpose**: copy it into a new checkout (see
the last section) so every repo carries the same instructions without repeating
them in its `AGENTS.md`.

Part of the pvlb.dev manual — the map is [`AGENTS.md`](AGENTS.md).

## Identity and signing

The resident agent has its own Forgejo identity, separate from the operator's.

| | |
|---|---|
| Account | Forgejo login `dsh` (uid 1002, non-admin), email `dsh@pvlb.dev` |
| Commit identity | global `~/.gitconfig`: `user.name=dsh`, `user.email=dsh@pvlb.dev` — set 2026-10-22; the existing clones keep a redundant repo-local copy |
| Signing | GPG, `commit.gpgsign=true`; key `ed25519/A2B50C83F46BE316`, fingerprint `9283CC675FF21643DFB11293A2B50C83F46BE316` in `~/.gnupg`, no passphrase, registered on the Forgejo account `dsh` (API id 3) |
| SSH key | `~/.ssh/id_ed25519_forgejo` (ed25519, no passphrase), fingerprint `SHA256:Xd2bJb1BzUdFhFjq8arHFxntvTCswHOovJVOBgKubfk` |
| SSH config | `~/.ssh/config`: `Host git.pvlb.dev git-dsh` → `HostName git.pvlb.dev`, `Port 22`, `User git`, `IdentityFile ~/.ssh/id_ed25519_forgejo`, `IdentitiesOnly yes` |
| Host key | `git.pvlb.dev:22`, hashed entry in `~/.ssh/known_hosts`. Older `[127.0.0.1]:2223` entries are stale — srvbtw has no loopback hop |
| GPG agent | **user units**: `gpg-agent.service`, `gpg-agent.socket` (plus -browser/-extra/-ssh). Systemd starts them on demand; no root involved |
| gpg shim | `~/.local/bin/gpg-git` (= `gpg --lock-never`), set as global `gpg.program` on 2026-10-23 — lets sandboxed sessions sign commits (*Signing traps*, below) |

- The commit identity is **global**, so every checkout under `~/Projects` (and
  every future clone) commits as `dsh <dsh@pvlb.dev>` — no per-repo setup.
- The SSH key is registered on the agent's Forgejo account as `dsh_pvlb-dev`;
  `ssh -T git@git.pvlb.dev` reports *Hi there, dsh!*, and `git ls-remote`
  works from all four clones. The SSH config is global too, so a new
  `git clone git@git.pvlb.dev:<org>/<repo>` needs nothing else.
- Commits are GPG-signed by default and Forgejo shows them as *Verified*:
  `GET /api/v1/repos/<owner>/<repo>/commits/<sha>` returns
  `commit.verification.verified: true`. The Forgejo account can hold several
  keys — the operator's `t14btw` agent registered its own SSH and GPG keys on
  2026-10-22, so all of them sign as the same identity.
- The GPG agent runs as **user units** (`gpg-agent.service`, `gpg-agent.socket`),
  started on demand by systemd. **No root is involved.** If it is stuck:
  `systemctl --user restart gpg-agent`. If a `workspace-write` session cannot
  reach it, the cause is the mount, not a missing system unit — check
  `gpg --list-keys` first, and never disable signing to get past it.
- `gpg.program` is a **shim**, not plain `gpg`: `~/.local/bin/gpg-git` runs
  `/usr/bin/gpg --lock-never` (installed 2026-10-23). A `workspace-write`
  session mounts `~/.gnupg` read-only, so gpg cannot create its keyring lock and
  every commit fails with *can't allocate lock for …/pubring.kbx* even while
  the signing agent is up. The flag is scoped to git's path: git only signs and
  verifies, which *reads* the keyring, and key management still goes through
  plain `gpg`, which locks normally. `git config --global --unset gpg.program`
  (or deleting the shim) brings the failure back in every sandboxed session.
- Commits before 2026-10-21 were authored as `Pavel <pvlb.dev@gmail.com>`
  (the old hand-synced identity) and are not linked to the `dsh` account.
- Neither key is in the nightly backup (`dsh-state` covers `~/.dsh` only). The
  SSH key is regenerable; the GPG key is not (same fingerprint) — keep a copy
  of `~/.gnupg` plus the revocation certificate before losing the disk.

## Signing traps

- `commit.gpgsign=true`: a stopped agent breaks every commit (*gpg failed to
  sign the data*). Restart it yourself with `systemctl --user restart gpg-agent`.
  A running agent is not enough either:
  gpg cannot lock `~/.gnupg/pubring.kbx` in the read-only mount, which is why
  global `gpg.program` is the `--lock-never` shim `~/.local/bin/gpg-git`.
  Unset it and sandboxed commits break again.

## Sandbox noise (harmless)

In a `workspace-write` session `~/.ssh` is read-only, so every `ssh`/`git`
connection prints `update_known_hosts: … Permission denied`. Auth and pushes
still work — ignore those two lines.

## Tokens and credentials

- The Forgejo API token is a DSH credential ref: `GITEA_TOKEN` in
  `/home/deeps/.dsh/.credentials.yaml` (mode 600). The `gitea_*` tools read it;
  never print it, never commit it. **Its scope is write, packages included** - it
  can push, create branches, tags, releases and package entries. The `dsh`
  account is a normal user, not an admin.

  **Creating a repository in an organisation depends on the org.** Some allow it,
  some answer `Given user is not allowed to create repository in organization`.
  Assume you can, try it, and if it is refused, ask the operator to create the
  repo and push into it. Do not conclude "repositories cannot be created" from one
  refusal.
- Resend keys live service-side (`.env` files) or as the `RESEND_API_KEY` ref in
  the same store. Same rule.
- `~/.ssh` and `~/.gnupg` are **not** in the nightly backup. The SSH key is
  regenerable; the GPG key is not — keep a copy of `~/.gnupg`, including
  `openpgp-revocs.d/`.
- Repos are **private**: anonymous API and browser requests return 404. A clone
  without the keys looks like a missing repository.

## Take it into a new project

A new project gets the same file, gitignored so it never lands in its history:

```bash
# from the new project's checkout; the seed already ships this file, so this
# copy step is only for a project that was not created from the seed
cp /home/deeps/Projects/pvlb-dev/GIT.md .
printf 'GIT.md\n' >> .gitignore     # only if it is not ignored already
git status --short                  # GIT.md must not show up as untracked
```

Commit identity, signing key and the SSH config are global (see above), so a
fresh clone commits as `dsh <dsh@pvlb.dev>` with a verified signature. **The one
exception:** on a cold box the user units must have been started once, so a
brand-new machine may sign nothing until a login has started `gpg-agent`. Check
with `gpg --list-keys` and `systemctl --user status gpg-agent` before blaming the
sandbox.
