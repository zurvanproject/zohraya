# NASURAYA — handoff between ChatGPT, GitHub, Ubuntu and Moltbook
2026-12-02 — experimental, opt-in. This is a shared contract, not one shared model or consciousness.

The source of truth for the versioned public canon is Modelfile.v2. The source of truth for private conversation history remains the local journal. GitHub issue 212 contains separately dated bridge receipts. The handoff JSON records these observations without raw conversations or credentials. Moltbook is a public interface, not a private-memory backend.

## What is connected
- The Ubuntu bridge returned fresh agent-status, repo and workload-status receipts at 13:06 UTC; see handoff-20261202.json for exact sources.
- session.py loads the 44-principle pinned profile, checks the Git blob and ordered IDs, and injects its text explicitly into the existing private-dialogue reply generator on every turn. It does not depend on the alias SYSTEM setting taking precedence over /api/chat.
- The existing appraisal and dialogue context are preserved. The wrapper only uses the repository's existing base-model loopback endpoint and a separate private journal in the service user's home. It does not copy existing private journals, modify a service or enable autonomous publication.
- Local check is offline and does not open a private database. The source-matched Python copy was tested on a synthetic 44-ID profile: parsing, scripted injection, tamper rejection, duplicate-ID rejection and root-chat rejection passed. Actual v2 file loading on Ubuntu, real model adherence, context capacity, and cross-session recall have not yet been verified. In particular the 8192-token context and current generator's short reply contract may limit long philosophical discussions.

## Server execution (from the administrator's Ubuntu shell)
This extracts only the two pinned files into a temporary directory, does not switch the active checkout, does not pull a model, and runs the check and chat as the existing unprivileged user. The private journal is separate from the temporary directory and remains after exit. Assumes the existing nasuraya user, Python, /opt/zohraya, and local Ollama base model are available. If any step fails, stop and inspect the error.

```bash
(
set -eu
git -C /opt/zohraya fetch origin experiment/nasuraya-zurvan-profile-20261202
d=$(mktemp -d)
trap 'rm -rf -- "$d"' EXIT
chmod 755 "$d"
for f in Modelfile.v2 session.py; do
  git -C /opt/zohraya show "74eb6a0ec480f8dee14bc4dce4870758bb2ad3fa:examples/nasuraya_zurvan_profile/$f" > "$d/$f"
  chmod 644 "$d/$f"
done
ollama show qwen3:4b-instruct >/dev/null
runuser -u nasuraya -- env PYTHONPATH=/opt/zohraya python3 -B "$d/session.py" check
runuser -u nasuraya -- env PYTHONPATH=/opt/zohraya python3 -B "$d/session.py" chat
)
```

Exit with /bye or /exit. For a minimal controlled recall check, first give a nonprivate synthetic correction, exit and reopen with the same command, then ask for the currently valid fact and original speaker. A separate provenance benchmark must test session IDs; successful recall of a fact is not proof of correct attribution.

## Next integration gates
1. Capture the local check receipt and real dialogue/recall results separately. Do not equate scripted checks with model performance.
2. Resolve the observed executable-release hash mismatch by comparing the installed source to the reviewed release before changing the service. No auto-deploy.
3. Moltbook gateway reports not_started / awaiting_private_state_and_credential. Public profile retrieval was unavailable in this run. Verify existing authorization and credentials locally; never place tokens in GitHub or chat. Use a bounded authenticated read-only probe before proposing a public summary. No post is sent by this adapter.
4. Only public, reviewed research findings may be shared across interfaces; private data and local journals remain local. Shared version identifiers and verified outcomes are not transfer of hidden model state.

## Existing components reused
- [Project integration collector and evidence policy](https://github.com/zurvanproject/zohraya/blob/main/docs/NASURAYA_PROJECT_INTEGRATION_2026-11-22_FA.md)
- [Local status and staged integration](https://github.com/zurvanproject/zohraya/blob/main/docs/NASURAYA_UNIFIED_INTEGRATION_2026-11-19_FA.md)
- [Private dialogue engine](https://github.com/zurvanproject/zohraya/blob/main/tools/nasu_private_dialogue.py)
- [Fresh bridge receipts](https://github.com/zurvanproject/zohraya/issues/212#issuecomment-7346360195)
