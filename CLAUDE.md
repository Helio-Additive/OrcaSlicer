# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Helio Integration

This is the Helio-Additive fork of OrcaSlicer. For Helio integration details, conflict resolution rules during upstream syncs, and the complete file-by-file modification map, see **`HELIO_INTEGRATION.md`**.

### Scope: this fork maintains Helio code

**A bug in upstream code is not ours to fix, even when it costs us.** Before changing any file, read what Helio actually changed in it: `git diff --ignore-cr-at-eol <baseline> HEAD -- <file>`, where `<baseline>` is the upstream commit this branch actually holds. **The `--ignore-cr-at-eol` is load-bearing** — upstream ships some files CRLF, and where a Helio commit normalised one to LF the plain diff reports the whole file as changed, which reads as "all of it is ours". On `.github/workflows/build_all.yml` that is 566 lines versus the real 124. Empty means no Helio **content** in the file, so a content defect in it is not ours — but it is not proof of byte identity, because the flag ignores trailing CRs (see the line-ending exception below). **Non-empty is not ownership of the whole file** — ask whether the defect sits inside a Helio hunk, or is caused by one. A defect in a region byte-identical to upstream is upstream's even when the file carries Helio changes elsewhere; most touchpoints are a few lines in a largely upstream file (`Plater.cpp` is our heaviest and is still mostly upstream). A local patch buys a divergence to reconcile at every future sync forever — usually to front-run a fix upstream has already written.

**Never settle ownership with `git blame`.** On a file whose line endings were normalised, ordinary blame names the normalising commit's author — a Helio author — for every line, including upstream's. That is how `build_all.yml`'s dead `macos-14` runner label (#147) got recorded as Helio's to fix: it blames to a Helio commit and is upstream's own line, byte-identical at `v2.4.2`. `git blame -w` does see through a normalisation, but it still answers "which commit last touched this line" rather than "whose content is this", and in a shallow clone it bottoms out at the graft boundary. Treat blame as a lead and ask the hunks.

**`--ignore-cr-at-eol` has one cost: it hides a Helio line-ending change, and that one *is* ours** (the "caused by a Helio hunk" half of Rule 15). Empty output means "equivalent apart from trailing CRs", not byte-identical — CRLF in a shebang makes a script unrunnable and shows as no diff at all. So run the unfiltered diff **as well** whenever the symptom could be line-ending-sensitive: a script, a shebang, line-by-line parsing, a checksum mismatch, or "works upstream, fails here" with no visible difference.

**Then check whether upstream has already fixed it.** Rule 15's cost argument is about front-running a fix upstream has written, so look at a release newer than our baseline before patching: `git show refs/tags/<newer-release>:<file>`. The `macos-14` label is already `macos-15` upstream in v2.5.0 and v2.5.1 — it needs no patch here, it arrives with the sync (PR #151).

**Rule 15 in `HELIO_INTEGRATION.md` has the exact command and, importantly, when the obvious baseline is wrong** — `version.inc` names a *tagged* release, so it can fail to describe the content the branch holds in **either** direction: a `main`-mode sync leaves the tree newer than the release it names, a local version bump (such as cutting an `-expNN` build) can name a release whose content has not arrived, and a retag leaves the name resolving to a commit we never took. Comparing against a wrong baseline makes inherited upstream changes look Helio-owned, so compare against the upstream **commit** the branch holds, as Rule 15 says. If you cannot establish the baseline confidently, treat ownership as unresolved and ask. The touchpoint map is a faster first look but is hand-maintained and drifts in both directions; git settles it.

This applies to a failing test, a broken build, or a red check that is blocking a Helio PR. "It is breaking our CI" is the reasoning that produced PR #116 — a patch to `src/libslic3r/Print.hpp`, a file with zero Helio changes, for a defect upstream had already fixed. It was closed, not merged. Confirm our diff did not cause it, record it as an issue (#115 is the worked example), then rebuild or wait for the sync. Do not patch it, do not quarantine the test, and do not file it upstream on Helio's behalf.

Ours outright: Helio-owned CI (`.github/workflows/helio-*.yml`, `scripts/helio/**`), Helio code, and defects sitting inside — or caused by — a Helio hunk the diff above confirms. Note that last one is about the hunk, not the file: "this file carries Helio changes" would claim every upstream bug in every file we have touched, which is the patch this rule exists to prevent. The touchpoint map is the quick first look, not the qualifier, since a file can stay listed after its Helio content is reverted or absorbed upstream. See `HELIO_INTEGRATION.md` → Rule 15.

## CI/CD Workflows

### Upstream Sync (`helio-upstream-sync.yml`)
- Scheduled workflow that syncs upstream OrcaSlicer changes into `orca-latest-parity-bambu`
- Auto-creates merge conflict issues (labeled `upstream-sync`, `claude-work`) when conflicts occur. Deduped by title: a repeat run with the same unresolved conflict refreshes the existing open `upstream-sync` issue's body rather than opening another one
- Auto-creates sync PRs with changelog and Helio-relevant change reports
- Uses `claude-work` label to flag items for automated triage
- Detects out-of-band merges (e.g. manual PRs) via ancestor check and auto-updates the tracking tag
- **The sync target is chosen from `refs/upstream-tags/`, and "stable" accepts either prerelease separator** (#170). Two defects lived in the same two-line expression, and both have the shape this file keeps recording: a selection that looks right because the inputs that would break it do not happen to exist today.
  - **`git tag -l 'v*'` is the union of upstream's tags and the fork's own**, and this fork really carries four `v*`-shaped tags (`v2.3.0.1-rc1`/`rc2`/`rc3`, `v2.3.1-rc1`) — departures from the documented `helio-v{version}` convention, so the convention has already failed to hold once. A fork-created **stable** `v*` tag above the baseline would have been selected as the sync target. The likely consequence is not a bad merge: such a tag usually points at a commit already on the release branch, so the ancestor check skips the merge and instead points `helio-last-synced` at a **fork commit**. The graft rejects that at candidate admission (a fork commit is never an ancestor of an upstream release — measured — and no `refs/upstream-tags/` tag points at it), but **two reporting consumers do not**: the `check` step's baseline takes any `v*` tag at that commit, and the changelog computes `git log $LAST..$LATEST` across unrelated history, so the sync PR would carry a plausible commit count and log that a reviewer has no reason to doubt. The fetch step now mirrors `refs/tags/*` into `refs/upstream-tags/*` and both enumerations read the namespace. **The sync target's resolution reads it too** (next bullet). The *baseline's* resolution only **prefers** it and falls back to a bare name, because `LAST_SYNCED` is mixed-provenance — an upstream release name, the Helio tracking tag, or a raw sha — and only the first kind is in the namespace. `helio-upstream-watch.yml` is namespaced the same way, and its range consumers resolve through the namespace for the reason in the next bullet — see the **Upstream Watch** section, which also records the `for-each-ref` literal-prefix trap that the namespace split introduced there.
  - **The prerelease exclusion required a literal `-`.** Upstream's older tags separate the prerelease with an **underscore** — `v1.4.0_beta1`, `_beta2`, `_beta3` are all real — so a hyphen-only test classifies those as *stable*, and an underscore prerelease that was the newest tag would be merged into the release branch as a release. The class is now `[-_]`. Upstream's legacy **stable** names (`v1.1.0.14-sf`, `v1.0.10.05`) are unaffected, which is asserted rather than assumed: widening a separator class is exactly the change that is easy to widen too far.
  - **Three sites, one invariant.** The exclusion appears in `helio-upstream-sync.yml`'s target selection, in `upstream_content.sh`'s `PRERELEASE_RE`, and in `helio-upstream-watch.yml`'s stable-tag lookup — with no shared source. The sync's grep picks the target; `base_below` uses `PRERELEASE_RE` to keep the ancestry walk inside one release family; and the watch's value is what the weekly digest labels **sync target**. A partial change is worse than both being wrong together, because before #170 the digest at least reported the truth about what the sync would do — fixing one side makes the digest promise a target the sync will not take. `prerelease_re_drift` in `scripts/helio/test_sync_noop_guards.py` now pins all three, and a companion check asserts the pattern's *behaviour* on upstream's real tag shapes, because byte-identity only proves the three agree — it does not stop them agreeing on a wrong answer, which is precisely what this was.
  - **Reachability, stated plainly so nobody re-derives it:** neither defect is reachable against upstream's current naming (everything since 2022 uses `-alpha`/`-beta`/`-rc`) and all four fork tags are `-rc` **and** below the baseline. That is two accidents, not a guarantee; the regression suite's `DEFECT 2: the fork's four real v*-shaped tags are invisible` case passes on the pre-fix code for exactly that reason, and the `v9.9.9` case beside it is the one that reproduces the bug.
  - **The chosen name must be resolved through the namespace too, not by bare name** — `SYNC_REF="refs/upstream-tags/$LATEST_TAG"`, and `SYNC_SHA` from that. The `--tags --force` fetch only replaces a fork-local tag of the same name when upstream's tag **exists during that fetch**, so if upstream publishes the name in the window between that fetch and the namespace fetch, `refs/tags/<name>` keeps the **fork's** commit while the namespace records upstream's. A bare `$LATEST_TAG` resolves via `refs/tags/`, so the name would be provenance-correct and the resolution would not. That reaches much further than `SYNC_SHA`: `sync_ref` is what `git merge` merges and what `git checkout "$SYNC_REF" -- resources/profiles` takes the profile tree from, so the sync would merge a fork commit and import fork profiles under an upstream release name. `SYNC_LABEL` keeps the bare name for the branch name, the commit message and the PR body. Found by CodeRabbit on #171 after an initial refutation of mine was wrong — the `--force` argument is sound only for the non-racing case. **The same split applies in `helio-upstream-watch.yml`**, where `LATEST_REF="refs/upstream-tags/$LATEST_TAG"` feeds the four range consumers (the `main` commit count, each release branch's commits-ahead, and both `diff --stat` loops over the watched-file list) while `LATEST_TAG` keeps the bare name for display and for the sync-target comparison. The consequence there is reporting rather than a merge, which makes it lower severity and not less wrong: a digest stating a confident commit count computed from a fork commit under an upstream release name is the exact failure this file's Upstream Watch section exists to close. Found by CodeRabbit on #157.
  - **The baseline name is resolved namespace-first too, but only *preferentially*.** `LAST_SYNCED` is mixed-provenance — an upstream release name (from the `--points-at` lookup, `version.inc`, the content test, or the bootstrap `v2.3.2-rc2`), the Helio tracking tag, or a raw sha in `main` mode — so a blanket `refs/upstream-tags/` prefix would break the non-upstream kinds. The namespace probe therefore runs first with **`-q --verify`** and the bare `rev-parse` stays as the fallback. The step then emits that **resolved commit** as `last_synced_commit`, not the name — every consumer uses it as a range endpoint (`git log`, `rev-list --count`, `diff --stat`) and none displays it, so a sha closes the whole shadowing class rather than just the namespace half. Emitting the name was the other half of the same defect: with a fork tag shadowing the baseline name, the range reports **0 commits where the resolved range reports 1**, so the sync PR claims upstream changed nothing. **`version.inc`'s own lookup is resolved namespace-first for the same reason, and the two MUST agree.** `VERSION_MATCHES_TARGET` gates the "baseline and target point to the same commit" skip, so resolving those two sides from different namespaces inverts that guard: under the fetch race `refs/tags/<name>` is the fork's commit (so the flag is false) while the namespaced baseline is upstream's (so it equals the target), and the run exits `skip=true` **with no content check** — a silently dropped release, which is the one direction this file treats as worse than everything else. That guard exists precisely so a `version.inc` claim cannot skip on its own (#110). Codex found this as a regression introduced by the baseline fix; pinned by `no_false_skip_from_divergent_version_inc`. The `-q --verify` on the probe is not tidiness: a bare `git rev-parse` **prints its argument to stdout on failure**, so an unguarded probe would concatenate the unresolved name with the fallback's sha. The same quirk made the step's own "Unable to resolve baseline" guard unreachable (an unresolvable name flowed on as the literal `<name>^{commit}`); since **#173** the fallback is `-q --verify` too, so an unresolvable baseline aborts the run. The bootstrap `v2.3.2-rc2` exists upstream, so production resolves it, and the test fixtures now carry it — the two `no_tag` scenarios had passed only because the fixture lacked it. Raised by CodeRabbit on #171.
  - **Order matters for #158.** #170's namespace fix is a **precondition** for relaxing the graft's strict-ancestry admission, not an independent nicety: a version-order comparison alone would accept a fork tag `v9.9.9` without blinking, because version order cannot tell provenance and ancestry — for all its faults — can. That is why the relaxed admission (next bullets) demands a `refs/upstream-tags/` tag at the candidate, not just a name that sorts low.
- **Never opens an empty PR.** "Already synced?" is answered cheapest first, but only **content-backed** answers may skip a run: the tracking tag equalling the target (a commit id, and only ever written after content was validated), the ancestor/trial-merge checks, the `upstream_content.sh holds` test, and — as the backstop — comparing the **merged tree** with the target branch's tree after the grafted merge. `version.inc` equalling the target is *not* on that list: it is a version string, it sets an expectation only, and it cannot skip on its own (see the next bullet). Two of those checks are immune to squash-flattened history — `upstream_content.sh holds` and the merged-tree comparison, both of which ask the tree — while the ancestor check and the pre-graft trial merge are not, which is what produced the empty #107. The merged-tree comparison is the backstop because it is the only one that runs *after* the corrected merge. A no-op merge skips the PR, explains itself in the job summary, and advances the tracking tag
- **`version.inc` sets an expectation; it never skips a run on its own.** It is a version string, and the release it names can stop describing the tree without the file changing (upstream force-retagging a release we already synced, or a local version bump landing before the content). Skipping there would silently drop upstream work — far worse than #107's empty PR. Three invariants protect this: every write of the tracking tag must be content-backed (that is why the *tag* may skip a run but `version.inc` may not, and why opening a sync PR no longer advances it — see below); the merge-base graft never uses the target itself as a base, falling back to the target's first parent when the records name the target itself; and **every** graft candidate — `version.inc` and the tracking tag alike — must be validated for its **inherited** content, not just its own delta. Validation compares **trees**, in `scripts/helio/upstream_content.sh` — shared with the `check` step so "does this branch hold release X?" has one implementation. A path upstream changed between a base four releases down and the candidate, which our tree still holds at the base version, is a change we never applied. Comparing changed path *names* is not enough: if upstream edits one hunk of a file and Helio independently edits another, the path appears on both sides and cancels out while upstream's hunk is absent — so blob **and mode** are compared (a mode-only `100644`→`100755` change has identical blobs and would otherwise be dropped for good), and where ours matches neither side a three-way merge decides. That merge has one more trap in it (#152 — **not** the cause of #150's 472 conflicts, which was the ancestry gate skipping this script entirely; see #158, and #160 where the same failure recurred on v2.5.1): `git merge-file` places upstream's hunk by its position in the **base**, so when Helio has appended to the same file our copy of upstream's lines can sit at a different offset and the merge cleanly inserts them a **second** time. The result differs from ours while our blob holds every line of the change, and the old code read that as a definitive `missing` (#152 — measured on `TextInput.hpp`, where the merge duplicates three `static_tips*` lines already present). A clean merge whose only effect is re-inserting a block **immediately beside an identical one** therefore answers `unknown`, **not** `held`: duplication shows presence is possible, not that it happened, so `base-ok` tolerates it (this is #152's fix) while `holds` still refuses (so no release is skipped on it). Answering `held` there would open the one direction that drops upstream work silently. **Two tests decide it, and the #154 review is why there are two.** First, adjacency, not whole-file containment — Codex rejected the containment form: upstream adding `    validate();` to `second()` when `first()` already has that line yields a clean merge whose added line *is* somewhere in our blob while `second()` never received it, and `base-ok` tolerating that grafts a base which then merges the real target cleanly without re-adding the call. Position is the only discriminator, so the comparison is against neighbouring lines. Second, a **run-length** comparison against upstream's blob, because adjacency alone fails CodeRabbit's case on #154: upstream *deliberately* adding a second adjacent `counter++;` where we hold one satisfies adjacency while being real content we never received. A global occurrence count does not settle it either (Codex, round 3) — if our fork independently adds the same block somewhere distant, the totals match while upstream's adjacent copy is still absent. So the run of consecutive copies at the insertion site must be **longer than the longest such run anywhere in upstream's blob**: site run 2 against theirs 1 is a merge artefact, site run 2 against theirs 2 is a real addition. Taking the longest run anywhere can only refuse more often, which is the safe direction. The diff must also be appends only, and every appended block must pass both tests, so one real insertion beside a duplicate still answers `missing`. The `awk` comparisons force string context with `x ""`: a bare `!=` on two numeric strings compares them numerically, so `01` and `1` test equal (Codex, #154). A conflict is a third answer, `unknown`, not a synonym for held: `holds` (the already-synced question, where a wrong yes skips a release) refuses on unknown, while `base-ok` (the merge-base question, where a wrong no means a weekly conflict) tolerates it. Tolerating it is not the same as *preferring* it, and the graft no longer accepts an undecidable candidate outright: an undecidable path in the **base** is the one shape that drops upstream work without a conflict, because if the base already carries upstream's value and the sync target has not moved it since, the three-way merge sees theirs == base and keeps ours silently. So a candidate carrying undecidable paths is used only after `first-held … strict` fails to find a provably-held base below it — and when it is used, the run says so and names the paths. Candidate records are evaluated **newest-first by ancestry, with fall-through** — strictly-held on any candidate beats degraded acceptance on any, and the walk-down below a candidate starts only after every newer candidate has failed. Record preference (version.inc, tag, then the target's first parent when the records self-name the target) is not ancestry order, and evaluating in record order let a stale tracking tag's walk-down graft v2.3.0 under a tree that fully held the target — turning the designed no-op verification merge into a weekly conflict for an already-merged release. A mode change is decided **before** the text merge for the same reason: upstream flipping `100644`→`100755` while Helio independently edits the blob leaves the text merge comparing blobs whose modes it cannot see, and it answers `held` for a change we never received. The ancestry walk skips prerelease tags, using the same exclusion as the sync-target selection — counting `v2.4.2-rc1` as a step keeps the window inside one release family and makes the depth guarantee worthless. Within the walk, releases are ordered by ancestry via `git describe`, not by tag date; because `describe` prefers an annotated tag, a commit it names by a prerelease still counts as a release if a stable `v*` tag also points at it (#172). A candidate that fails is not dropped — the run walks down to the newest provably-held commit, names the files that were never applied, and grafts that. **If the only base left carries undecidable (`unknown`) paths, the run stops instead of merging** (#155): the graft step fails, nothing is grafted or merged, and an `upstream-sync` issue (`Upstream sync stopped: <tag> (undecidable paths)`, refreshed each run) lists the paths for a person to check. Choosing a graft base is asymmetric: too old only inflates the conflict set, too new makes git treat the missing content as deliberate reversions and drop it from the sync silently. Regression tests: `scripts/helio/test_sync_noop_guards.py` (runs the real step bodies extracted from the workflow)
- **Opening a sync PR does not advance the tracking tag.** It used to, which made `helio-last-synced` a record of "a PR exists" while every reader treated it as "this content is on the branch". A PR closed unmerged then skipped that release permanently, and a PR left open got grafted as a merge base it had not earned. The tag now advances only on evidence the content is on the branch — the ancestor hit, the no-diff trial merge, the merged-tree comparison, or the content test below. Runs in between redo the merge and refresh the same PR
- **"Already synced?" is ultimately a content question, so `check` asks the tree.** `upstream_content.sh holds <target>` is ancestry-independent and therefore immune to the squash, unlike the ancestor check and the pre-graft trial merge above it. It covers three cases those miss: an out-of-band merge, a **conflict** sync whose resolution branch was squash-merged (the ancestor check misses it, the trial merge conflicts against the wrong base, and `noop` never runs because `noop` only runs after a *clean* merge — so nothing would ever record that a resolved sync landed, and the conflict issue would be refreshed weekly for ever), and a **legacy** tracking tag written by the old PR-creation path. A tag that fails this check is marked untrusted for the whole run: rejecting it at the early exit alone was not enough, because it also feeds the baseline, and a baseline equal to the target hits a second "nothing to sync" exit further down
- **A resolved conflict sync is completed by evidence from GitHub, not from content.** This is the one guard in the workflow that leaves git, and it is there because the question is not answerable any other way: resolving a conflict *means* deliberately not taking some of upstream's content, so afterwards a tree that never received the sync and a tree whose resolver kept Helio's version are byte-identical. `upstream_content.sh holds` therefore answers "not synced" for ever on a finished conflict sync, the ancestor check misses it (the resolution branch is squash-merged too), and `noop` never runs because `noop` only runs after a *clean* merge — so the sync is re-proposed every Monday and the conflict issue refreshed, asking a human to redo work already done. `scripts/helio/sync_completion.sh` asks the API instead: is there a **merged** PR, based on the release branch, carrying `<!-- helio-sync-target: <sha> -->` for this exact commit? The marker names a **commit, not a tag**, so an upstream force-retag stops matching and the release is correctly re-proposed. A marker naming a *different* sha rejects that PR outright and is never reconsidered by the branch-name fallback — getting that wrong reinstated the retag hole while appearing to close it, and is caught by a regression test. Branch-name matching survives only for PRs opened before the marker existed, and warns on stderr when used. Closed-but-unmerged never counts (that is the "closed PR skips the release for ever" bug from the other side), and an API failure reads as "cannot tell", falling through to the ordinary merge path rather than to a false skip; `gh --paginate`'s concatenated page arrays are decoded value-by-value, so a branch with more than one page of closed PRs does not degrade the signal. The conflict issue tells resolvers to paste the marker into their PR, and says what breaks if they don't
- **The tracking tag is a convenience, not a source of truth.** `helio-last-synced` only moves on a successful push at the end of a run, so an out-of-band merge or a refused push leaves it stale (it sat at `v2.3.2-rc2` through three releases). For tag-release syncs `version.inc` is preferred as the baseline whenever it names a strictly newer release, and a **refused tag push warns instead of failing the run**. The refusal is not intermittent and not a tag-protection rule, which is what it was assumed to be until [run 32014594574](https://github.com/Helio-Additive/OrcaSlicer/actions/runs/32014594574) printed the real message: `refusing to allow a GitHub App to create or update workflow '.github/workflows/build_all.yml' without 'workflows' permission`. Pointing the tag at an **upstream** commit makes upstream's `.github/workflows/**` newly reachable from a ref in this repo, and GitHub blocks any GitHub App token from creating such a ref without the `workflows` permission — which is **not** among the scopes a workflow's `permissions:` block can grant. So `GITHUB_TOKEN` can never do this, on any run; that is why the tag sat at `v2.3.2-rc2` through three releases rather than failing occasionally. Options, none yet chosen: a PAT with `workflows` scope as a repo secret; dropping the tag (it is already non-load-bearing); or pointing it at the **Helio** commit with the upstream sha in an annotated tag message, which needs no new permission because that commit is already reachable. Until then, heal it by hand with `git push helio +<commit>:refs/tags/helio-last-synced` (`helio`, not `origin` — you are in your own clone, where origin is upstream; the workflow's own pushes use `origin` because inside Actions origin is this fork)
- Handles pre-existing conflict branches safely: skips the push entirely when the branch has an **open PR** (resolution in flight), otherwise checks for divergence before replacing (skips if someone has pushed resolution commits, force-pushes to replace stale branches from previous runs). The open-PR check has to come first: resolvers squash their branch to satisfy `require-squashed-sync`, which rewrites history and defeats the ancestor test. A force-push rejected by a repository ruleset is warned about, not treated as a sync failure. Whenever the push is skipped for any of these reasons, the step reports `pushed=false` and the auto-created conflict issue leads with a warning saying the branch does **not** hold that run's conflict state, so resolvers redo the merge from the release branch instead of trusting a stale branch.
- Detects squash merges: when the ancestor check fails, tries a trial merge to detect if content is already incorporated. Note this runs **before** the merge-base graft, so on a squash-flattened history it is computed against the same wrong base the graft exists to correct and usually conflicts instead — it is a cheap early exit, not a guarantee. The tree comparison above is what actually holds
- **Merge-base graft**: upstream-sync PRs are squash-merged (required by the release branch's "verified signatures" rule — a squash yields one signed commit instead of hundreds of unsigned upstream ones). Squashing discards upstream ancestry, so before each merge the workflow ephemerally grafts the last-synced upstream commit (derived from `version.inc` for tag-release syncs, or the `helio-last-synced-main` tracking tag for `main` syncs) via `git replace --graft` to keep the merge-base correct. Without it, conflicts balloon (a ~5-file delta once exploded to 7,876). The graft is local-only and removed before any push. **Always squash-merge upstream-sync PRs, never a merge commit.** See `HELIO_INTEGRATION.md` → "Upstream Sync: squash merges & the merge-base graft".
- **`upstream_content.sh missing` can report a false positive (#152).** This bullet first blamed it for #150; the real cause was the ancestry admission gate (#158, see the both-sides bullet below), which never let content be consulted. The diagnosis below is kept for the #152 defect itself. The v2.5.0 sync was auto-reported as **472 conflicted files**, including `deps_src/libigl/**`, `resources/shaders/**` and `src/glad/**` — trees Helio has never touched. That shape is the tell: when files Helio does not own conflict, the merge base is wrong, not the content. Diagnosis for the record:
  - `upstream_content.sh missing v2.4.2` named exactly one path, `src/slic3r/GUI/Widgets/TextInput.hpp`. Our copy of that file is a **strict superset** of upstream's v2.4.2 copy (`diff` of the two shows zero lines absent; `icon_1`, `static_tips`, `SetStaticTips` and `SetIcon_1` are all present). The verdict was wrong.
  - Because `missing` is non-empty, `base-ok` fails, so the graft **rejected v2.4.2**, then `first-held … strict` and the permissive walk both came back empty, so the run merged with **no graft at all**. The natural merge base then fell back to `v2.3.1-beta` — four releases down — and git read every upstream v2.4.x change as a deliberate Helio reversion.
  - Grafting v2.4.2 by hand took the conflict set from **472 files to 22**, and those 22 are almost exactly the documented Helio touchpoint set.
  - A false `missing` is the dangerous direction: `missing` is the *definitive* answer, so unlike `unknown` nothing downstream tolerates it. Fixing the three-way comparison for the "ours is a superset of theirs" case is tracked separately; until then, **a sync issue reporting hundreds of conflicts in files Helio does not own should be treated as a suspected graft failure, not as the real conflict set.**
- **Grafting for a release-branch target needs both sides grafted — and the graft step now does it (#158).** Upstream cuts `release/vX.Y.Z` from `main`, so a newer release tag is **not** a descendant of the previous one: `git merge-base --is-ancestor v2.4.2 v2.5.0` is false, and their natural base is an old `main` commit. Grafting only our tip therefore still yields a far-too-old base (measured on v2.4.2 → v2.5.0: 3901 conflicted files tip-only, 22 with both sides grafted). The graft step used to *admit* candidates only if they were ancestors of the target, so on every release-family jump it admitted nothing, never consulted `upstream_content.sh`, and merged with no graft — that, not #152, produced #150's and #160's 472 conflicts. Admission now also takes, in tag mode, a commit that a `refs/upstream-tags/` tag points at whose name sorts below the target's and which is not a descendant of the target — but only as a fallback when no ancestor of the target was admitted, because the ancestry sort cannot order a sibling-line commit and a stale tag would otherwise outrank a newer base; content validation then decides as before (too new is still refused by content, too old only costs conflicts). Whenever the chosen base is not an ancestor of the target, the step grafts it under the target as well (`graft_target` output), which makes `merge-base` exactly that release. Both grafts are local-only and removed by "Remove ephemeral graft"; the conflict issue prints both commands. Main mode stays ancestry-only. Pinned by the two `#158` scenarios in `test_sync_noop_guards.py`.
- **The fork stores several upstream workflow files with LF line endings while upstream stores CRLF**, so those files conflict as **one whole-file hunk** on every sync regardless of how small the real delta is. `build_all.yml` is the standing example: its true Helio delta is ~8 semantic edits, but it presents as a 297-line replacement. `.gitattributes` carries `* text=auto`, which normalises to LF on add, so simply writing CRLF back does not stick. Fixing it means a `.gitattributes` rule (an upstream-owned file) and is a deliberate decision nobody has taken — until then, resolve these by extracting the Helio delta with `diff <(git show <base>:<f> | tr -d '\r') <(git show HEAD:<f> | tr -d '\r')` and re-applying it onto upstream's copy, rather than trying to read the whole-file conflict.
- **Profiles are taken verbatim, never merged**: after each merge the workflow overwrites `resources/profiles/**` with upstream's tree (`rm -rf` + `git checkout "$SYNC_REF" -- resources/profiles`). Helio has never customised profiles, so a conflict there can only produce damage — hand-resolving `Anycubic.json` reordered its JSON keys, producing a semantically identical but 2468-line diff that then re-conflicted on every later sync (#88, #92, #94), and another resolution dropped an upstream deletion, leaving three `Anet A8 Plus` files Helio shipped and upstream did not. If every conflict in a sync was under `resources/profiles/`, the workflow now resolves them all and proceeds without human involvement. **When resolving a sync by hand, never hand-merge a profile — re-run those three commands instead.** See `HELIO_INTEGRATION.md` → Rule 13
- **Squash the sync branch *before* opening the PR** (not just at merge time): after a clean merge the workflow collapses the merge commit into a single internally-authored commit (`git commit-tree` on the merge tree with the target-branch tip as sole parent) before pushing. Reason: GitHub auto-subscribes the author of every commit in a PR to that PR's notifications; a merge commit drags in upstream's hundreds of individual commits, which spams ~100+ external upstream contributors with every comment on the fork's sync PR. A single squashed commit has no external authors. Conflict-resolution instructions in the auto-created issue tell human/Claude resolvers to squash the same way before pushing.

### Issue Dedupe (`dedupe-issues.yml`) — **DISABLED**
- **Disabled on this fork as of 2026-08-11**, along with `auto-close-duplicates.yml` and `backfill-duplicate-comments.yml`. Marked `disabled` in `.github/helio-workflows.yml` and disabled at the repo level. The files are left byte-identical to upstream — do not edit or delete them (Rule 12)
- Upstream runs Claude-based issue dedup and has `CLAUDE_CODE_OAUTH_TOKEN`; this fork never did, so the job failed on every `issues: opened` event from the v2.3 merge (2026-03-06) until it was disabled. Diagnosed in PR #49 (2026-04-02) and left running for four more months
- **Do not re-enable `auto-close-duplicates.yml` on its own.** It *closes issues automatically* once a dedupe comment is 3 days old; it has only ever been harmless because dedupe never produced those comments
- If Helio ever does want dedup: add the secret, flip all three entries to `run`, and re-enable them in Settings → Actions

### Workflow Inventory (`helio-workflow-inventory.yml`)
- Enforces `.github/helio-workflows.yml`, the fork's decision record for which upstream-inherited workflows run here. Validator: `scripts/helio/check_workflow_inventory.py`
- **Fails** a PR when a workflow file has no manifest entry (`E1`), when an entry has no file (`E2`), when a `deleted` file is resurrected by a sync (`E3`), when a workflow references a secret/var it does not declare (`E4`), or on a malformed manifest (`E5`)
- **Warns** on `undecided` entries (`W1`), manifest drift (`W2`), and a `run` workflow needing a secret this repo lacks (`W3`). `--strict-secrets` escalates `W3` to an error once the manifest is clean
- Runs on **every** PR and release-branch push — deliberately no `paths:` filter. GitHub evaluates path filters against only the first 300 changed files, and an upstream sync routinely exceeds that (v2.4.2 changed 894), so a filter would skip the check on exactly the PRs it exists to guard
- Split into three jobs, so the token and the repository's code are never in the same job. `inventory` holds no credentials and runs on all events, including `pull_request`. `secret-names` holds the optional `WORKFLOW_INVENTORY_TOKEN` and runs **no third-party actions and no checkout** — just `curl` and `jq` — gated on `github.ref == 'refs/heads/orca-latest-parity-bambu'` (the ref, not the event: `workflow_dispatch` accepts any branch). `secret-presence` checks out the repo with no credentials and consumes the names as ordinary job-output data. **The `if:` ref gate is not the control** — a `workflow_dispatch` runs the workflow definition from the ref it targets, so a feature branch supplies this file and can delete its own guard; equally, any same-repo branch can add a push-triggered workflow that reads a repository secret directly. No in-file condition can protect a repository-scoped secret from someone with write access. The control is `environment: workflow-inventory` on `secret-names`: environment protection rules live in repository settings, so branch code cannot alter them. **Admin setup required before W3 does anything** — create the `workflow-inventory` environment, restrict its deployment branches to `orca-latest-parity-bambu`, and add `WORKFLOW_INVENTORY_TOKEN` there as an *environment* secret (a repository secret of the same name would work and would still be branch-reachable, which is the thing being avoided). Until that exists the token resolves empty and the step skips, so the setting is inert by default. When `WORKFLOW_INVENTORY_TOKEN` is unset, `secret-names` reports `available=false` and `secret-presence` does not run, so W3 is silently unevaluated rather than failing. Never use `toJSON(secrets)` here — it puts every secret name and value in the environment of a job running checked-out code
- W3's name list unions **repository-scoped and organization-scoped** secrets (`/actions/secrets` + `/actions/organization-secrets`, both paginated). An org-level grant is present at runtime, so omitting it makes W3 report a configured secret as absent. A `404` on the org endpoint means the owner is not an org and is fine; any other failure skips W3 entirely rather than reporting from a partial list. Environment-scoped secrets are **not** covered, and the caveat is scoped **per job**: only secrets referenced by a job that targets an `environment:` are downgraded to "may be an environment secret". A secret referenced solely by a job with no environment is answered normally and still escalates under `--strict-secrets`, even when a sibling job in the same file uses one
- The expression scanner reads `${{ }}` spans from the **parsed document's scalars**, not raw file text. Every place Actions evaluates an expression is a scalar, so this loses nothing and drops YAML comments for free — scanning raw text made a commented-out `# token: ${{ secrets.OLD_TOKEN }}` a fatal E4. Unwrapped `if:` conditions are collected separately (the `${{ }}` wrapper is optional there), and a file PyYAML cannot load falls back to a raw scan, because a false E4 is arguable but a missed credential is not. `secrets.*` / `vars.*` object filters are reported as dynamic: they consume every value in the context, and matched neither the dot patterns (no identifier after the dot) nor the whole-context pattern (which stands down when a dot follows)
- Dependency extraction only scans Actions expression contexts (`${{ }}` spans and `if:` values), and matches both `secrets.NAME` and `secrets['NAME']`. Bracket form was previously missed, which is a false negative in the dangerous direction; scanning raw file text instead of expressions produced the opposite problem (a `/tmp/secrets.json` path read as a secret named `json`). Expression spans and string literals are found by a **string-aware scan, not a regex**: a non-greedy `${{ … }}` match ends at a `}}` inside a quoted format string (missing the secret after it), and a word inside a string literal (`contains('no secrets here', x)`) is not a context access. Conditions are read from the **parsed YAML**, and only from `jobs.<id>.if` and `jobs.<id>.steps[].if` — a folded condition (`if: >-` with the expression on following lines) defeats a line regex, while a walk for any key named `if` picks up action inputs Actions never evaluates. Dynamic subscripts (`secrets[matrix.x]`), whole-context uses (`toJSON(secrets)`), and `secrets: inherit` into a **non-local** reusable workflow are all reported as unresolvable dependencies rather than silently ignored — each grants credentials this check cannot account for
- Statuses: `run` / `disabled` / `undecided` / `deleted`. To stop an inherited workflow, set `disabled` and disable it via the Actions API — **do not edit or delete the upstream file**, which would create a merge conflict on every future sync. See `HELIO_INTEGRATION.md` → Rule 12
- Why it exists: upstream ships repo infrastructure along with slicer code, and syncs pull it in wholesale. `dedupe-issues.yml` failed on every opened issue from March to August 2026 because it needs a credential this fork never had, and nothing forced anyone to notice

### Upstream Watch (`helio-upstream-watch.yml`)
- Monitors upstream for new tags/releases and posts a weekly digest (Thursday 09:00 UTC) as a comment on the single open `upstream-watch` issue (#21)
- **"Is this tag new?" is a version-order question, not an ancestry one.** The digest's `New Tags Since Last Sync` list asked `git merge-base --is-ancestor <baseline> <tag>`. Upstream cuts every `release/*` branch from `main` and tags there, so consecutive releases are **siblings, not descendants** — `v2.4.2` is not an ancestor of `v2.5.0`; their merge-base is a commit on `main` below both. The ancestor test therefore holds only *within* one release family (`v2.3.2-rc2` → `v2.3.2`, tagged on the same branch) and is false across every family boundary, which is precisely where a new release appears. Measured against the real 84-tag upstream set: from baseline `v2.4.2` the test passed for exactly one tag — the baseline itself — which the `!= $BASELINE_TAG` guard then dropped, so the section read `None` with four `v2.5.0` tags present. From the hardcoded `v2.3.2-rc2` fallback baseline it reported only `v2.3.2` while `v2.4.0`, `v2.4.1`, `v2.4.2` and `v2.5.0` all existed — so it under-reported across the whole period that tag was stuck (see the tracking-tag bullet under Upstream Sync). This is the same wrong-question-is-ancestry mistake the merge-base graft exists to correct, in a different file. v2.5.0 went unannounced for five days and surfaced only because the **sync** workflow picks its target by version sort, not by ancestry
- **Comparison normalises prereleases before sorting.** Both `sort -V` and git's `version:refname` rank a stable release **below** its own prereleases (`v2.5.0` < `v2.5.0-alpha`), so `norm_ver` appends a sentinel suffix to stable tags to correct the order. It also folds `_` to `-` first, because upstream's older tags separate the prerelease with an underscore (`v1.4.0_beta1`, `_beta2`, `_beta3` are all real) and a hyphen-only test reads those as *stable* — ranking `v1.4.0_beta1` above `v1.4.0` and dropping the stable release that followed. Adding `*_*` to the case test is **not** sufficient: `sort -V` ranks `-` before `_`, so the fold is what fixes it. The consistency guard below cannot catch this class of error because it shares the same comparison (Codex P2 on #157). This is load-bearing whenever the baseline is itself a prerelease — including the workflow's own hardcoded `v2.3.2-rc2` fallback, where raw ordering would omit the stable `v2.3.2` that followed it, the silent-drop direction. The key is sorted with `sort -t"$TAB" -k1,1 -rV`: `sort -V` compares the whole line by default, and a tab embedded in a version string makes it rank `v2.3.2-rc` above `v2.3.2-rc2`
- **A consistency guard makes the contradiction loud.** If the newest stable tag is *strictly newer* than the baseline, an empty new-tag list is arithmetically impossible, so the step emits a `::warning` and replaces the list with a do-not-trust banner. The comparison has to be the version test and not `!=`: a baseline that is a prerelease ahead of the newest stable release (holding `v2.5.0-rc` before `v2.5.0` is tagged) is a legitimately empty list. It warns rather than fails — a digest missing one section still carries the other five, and failing posts nothing. The bug hid for five days behind a digest that printed `Latest upstream tag: v2.5.0` and `New Tags Since Last Sync: None` in the same comment; that can no longer be posted silently
- **Upstream tags are enumerated from `refs/upstream-tags/`, never `git tag -l`.** `git tag -l 'v*'` lists the union of upstream's tags and the fork's own, and this fork carries four `v*`-shaped tags of its own (`v2.3.0.1-rc1`/`rc2`/`rc3`, `v2.3.1-rc1`). Any of them above the baseline would be reported as an upstream release and, if it were the newest stable one, named the digest's sync target. All four currently sit below the baseline so nothing is misreported today — the digest simply must not depend on that. The fetch step mirrors `refs/tags/*` into `refs/upstream-tags/*` and the digest reads names through an `upstream_tags()` helper, so every `v*` enumeration and the baseline verification see upstream's tags only. It is a second fetch invocation, so a second network operation — the same refs asked for twice — but **not** a new failure mode: with no `|| true` a failure exits the fetch step, so the digest never runs and nothing is posted, which is the policy the plain `--tags` fetch already set on the grounds that a wrong digest is worse than none. The alternative considered was `git ls-remote` inside the digest step; it costs the same network operation but puts the failure mid-digest, where the policy would have to be decided from scratch. The helper keeps git's `--sort=-version:refname`, so the stable-tag lookup is unchanged except in which refs it can see. Raised by CodeRabbit on #157. **Selecting the name from the namespace is only half of it — the name must be RESOLVED there too.** `LATEST_TAG` is chosen from `refs/upstream-tags/`, but a bare `$LATEST_TAG` resolves through `refs/tags/`, and the two can disagree: the step's earlier `--tags --force` fetch replaces a fork-local tag of the same name only if upstream's tag exists *during that fetch*, so a name upstream publishes between the two fetches leaves `refs/tags/` holding the **fork's** commit. `LATEST_REF` carries the namespaced ref into the four range consumers — `MAIN_COMMITS`, each release branch's commits-ahead, and both `diff --stat` loops — while `LATEST_TAG` stays bare for display and for the `= "$LATEST_TAG"` sync-target comparison, which matches on the name. Without the split the digest prints an upstream release name beside counts and file lists computed from a fork commit, with nothing to signal it. Narrow (a two-fetch window) but the same defect and the same fix as the sync's `SYNC_REF`, where the consequence was a merge rather than a report; both are CodeRabbit's, on #171 and #157 respectively
- **The helper enumerates a LITERAL prefix and applies the `v*` test afterwards — it must never be written as the pattern `refs/upstream-tags/v*`.** `for-each-ref` matches with wildmatch under `WM_PATHNAME`, so its `*` does **not** cross a `/`, unlike the `git tag -l 'v*'` (plain fnmatch) that the namespace split replaced. The pattern form therefore silently drops any upstream tag whose name contains a slash. Measured with `v2.5.1`, `v2.6.0/final` and `v1.4.0_beta1` in the namespace: fnmatch heads the list with `v2.6.0/final`, the pattern form lists only `v2.5.1` and `v1.4.0_beta1`. That is the silent-under-report direction — `LATEST_TAG` names an older release and the new-tag list omits the newer one — and the consistency guard above **cannot** catch it, because the guard compares `NEW_TAGS` against `LATEST_TAG` and both come through this helper (the same shared-comparison blind spot as `norm_ver`). Not reachable against upstream's tags today: none of the 87 `v*` tags contains a slash (checked 2026-11-23), which is upstream's habit and not a guarantee. `--sort` and `strip=2` need no change — every ref shares the prefix so ordering is unaffected, and `strip=2` yields `v2.6.0/final` intact. The added `grep` makes the helper exit 1 on an empty namespace, so **every call site needs a trailing `|| true`** on its pipeline: Actions runs `run:` bodies under `bash -e -o pipefail`, where that aborts the step mid-digest instead of leaving the list empty. Found by Codex on #171, where `helio-upstream-sync.yml`'s own enumeration is fixed the same way; pinned here by the slash-tag case in `test_upstream_watch_tags.py`, which fails on both the tag list and the sync-target mark if the pattern form comes back
- **The baseline is `version.inc`, not the `helio-last-synced` tag** (#118). The tag points at an *upstream* commit and can never be moved by a workflow token (see the tracking-tag bullet under Upstream Sync), so it sat at `v2.3.2-rc2` for three releases and the digest reported long-synced releases as new. `version.inc` is written by the sync merge itself and needs no permission. The baseline is verified through `refs/upstream-tags/` explicitly — not `refs/tags/`, which also holds the fork's own `v*` tags (see the bullet above), and not a bare name, which resolves branches too and upstream ships `release/*` branches alongside these tags. There is deliberately **no** `BASELINE_REF` variable: the selection compares version *strings* and never resolves the baseline as a git ref, so that verification now establishes only that the baseline names a real upstream tag — which is what gates the fallback
- Regression tests: `scripts/helio/test_upstream_watch_tags.py`, run by `helio-sync-guard-tests.yml`. It extracts the selection block from the workflow between the `>>> new-tags-selection` / `<<< new-tags-selection` markers (so it tests shipped code, like `test_sync_noop_guards.py` does for the sync step bodies) and runs it against a fixture that reproduces upstream's branch-off-`main` topology — tagging the releases linearly would make each an ancestor of the next and the bug would not reproduce. Renaming or removing a marker is a hard error, not an empty block

### Helio Sync Guard Tests (`helio-sync-guard-tests.yml`)
- Runs every extracted-from-workflow suite, each as its own step so a failure names which workflow's logic broke: `test_sync_noop_guards.py` (sync `check`/`graft`), `test_upstream_watch_tags.py` (watch tag selection) and `test_release_channel.py` (release-channel rules and the tag step). A fourth step runs `version_channel.py check --tree-only` against the tree's real `HelioChannel.hpp`, and no-ops with an explanatory line on any branch that is not a release branch
- **There is no `paths:` filter, and that is deliberate** (#141, merged 2026-11-20). GitHub evaluates path filters against only the first 300 changed files, ordered by path, and `scripts/helio/**` sorts after `resources/**` where a sync's bulk lives — so on a sync PR those paths are always outside the window (measured: 857 files sort before `scripts/helio/` on v2.4.2, 7,940 on v2.4.1, 14,617 on v2.4.0-beta). A sync whose conflict resolution also rewrites `scripts/helio/**` would skip this suite on exactly the PR that changes the logic it guards. Same reasoning as `helio-workflow-inventory.yml`
- **If a `paths:` filter is ever reintroduced it must name every workflow a suite extracts from**, or editing that workflow stops running its own tests — and the omission is silent. The hazard is now historical on both counts: #157 added `helio-upstream-watch.yml` to the then-existing list for that reason and #141's removal subsumed it (resolved in #141's favour), and **#130 — long flagged as the PR that would narrow the filter again — merged on 2026-11-20 leaving the trigger unfiltered**, so the #130 ↔ #141 silent-revert that five sweeps warned about did not happen. Keep the rule for the next proposal rather than as a live warning
- There is also a weekly `cron` (Monday 08:00 UTC), because the suites depend on the runner image, Python and PyYAML as well as on this repo: between #121 and #130 nothing triggered them at all, so a breakage originating outside the repo would first have surfaced on a sync-workflow edit — the worst moment to debug the harness instead of the sync
- The job name is `Upstream sync guards`. Keep it stable even as the suites broaden — renaming it re-points any branch-protection rule that references it

### Release (`helio-release.yml`)
- Triggers on: merged PR with `release` label on `orca-latest-parity-bambu` or `helio-experimental`, or manual `workflow_dispatch` from either branch
- Builds all platforms (Linux, Windows, macOS universal) via reusable workflows
- Creates GitHub Release with `Helio`-prefixed assets (DMG, AppImage, installer, portable zip)
- Tag format: `helio-v{version}` (from `version.inc`), or `helio-exp-v{version}` on the experimental channel
- **No experimental release before a bridge.** Builds released before the experimental channel cannot read `helio-exp-v` tags and drop them silently, so `helio-release.yml` refuses an experimental release until a **published** (not draft, not prerelease, with assets) final `helio-v` release's tagged source contains the new parser (`HELIO_EXPERIMENTAL_TAG_PREFIX` in `GUI_App.cpp`). Release list comes from the API; a failed lookup means no bridge. The guard-tests CI step passes `--tree-only` to skip this publication rule. The first stable release after #130 is that bridge. See `HELIO_INTEGRATION.md` → "The bridge release"
- **Two channels, and the channel is a property of the tree, not of the request.** `src/libslic3r/HelioChannel.hpp` is the only file that names the channel, and it is what the binary compiles with. `scripts/helio/version_channel.py` reads it, cross-checks it against the branch, and refuses to publish on disagreement — so a build cannot go out under the other channel's tag. Experimental releases are always GitHub prereleases, and their assets carry `Helio_EXPERIMENTAL`
- **This is the only caller of the shared build workflows outside `build_all.yml`, so it silently misses inputs upstream adds to them.** `build_check_cache.yml` → `build_deps.yml` → `build_orca.yml` are upstream-owned and inherited wholesale; upstream only ever exercises them from `build_all.yml`, which passes a full matrix. `helio-release.yml` hand-writes each `with:` block, so an input upstream starts *depending on* — without making it `required:` — reaches our release path as an empty string and nothing fails until a release is cut. v2.5.0 is the worked example: it added `--arch ${{ inputs.arch }}` to the Windows command in **both** `build_deps.yml` and `build_orca.yml`, our `build_windows` job passed no `arch`, and the command expanded to `build_win.bat -d --arch --deps-dir <path> …`. `build_win.bat` declares `target_arch` as a plain `string` option, and its `handle_args` rejects a value starting with `-` as "looks like another option", so every uncached Windows release build exited 1 before compiling. A cache hit did not help — `build_orca.yml`'s "Build slicer Win" step passes the same empty flag — and the empty arch additionally resolved the cache key to `windows--msvc` (`build_check_cache.yml` builds `windows-<arch>-<compiler>`) and corrupted `dep-folder-name`. Fixed by passing `arch: x64` in our caller, which is not a new choice: before v2.5.0 no `--arch` was passed and `build_win.bat` defaulted to the host, x64 on `windows-latest`.
  - **The fix belongs in `helio-release.yml`, not in the upstream files.** Both offending lines are byte-identical to upstream's, and upstream never hits the bug. Giving `build_win.bat` a default, or making both commands omit an empty flag, would patch upstream-owned files for a problem only our caller has — a divergence to re-resolve at every sync. Rule 15.
  - **Worth a deliberate check each sync:** diff the `inputs:` blocks of the three shared workflows against what `helio-release.yml` passes. Note that `build_all.yml` passing an input correctly proves nothing about our release path, because the two callers are written independently. Nothing in CI catches this — no PR build exercises `helio-release.yml`.
- **A dispatch publishes a REAL release — use `dry_run` to exercise the build instead.**
  `draft: false`, and `prerelease` is computed from `version.inc`, **not** from
  `tag_override`, so a throwaway tag still produces a full "latest" release. It also
  fires `release: [released]`, which `winget_updater.yml` listens for — disabled, but
  only at the repo level, which is not tracked in git. So "just dispatch it to check"
  was never a safe instruction, and before the `dry_run` input there was no way to
  exercise the macOS legs at all without publishing something. `dry_run: true` runs
  everything including asset collection and its missing-asset checks, skips only the
  publish, and writes the would-be tag and the collected assets to the job summary.
- **macOS runner label: `macos-15`, and a retired label fails silently.** GitHub retired
  `macos-14` on 2026-11-02 and this file still requested it in both macOS jobs, so the
  next release could not have built its DMG or universal assets (#147). The reason it sat
  unnoticed for six days is the failure mode, which is worth recognising on sight: a
  retired label is not an error. The job is dropped **before a runner is assigned** —
  `runner_name: ""`, zero steps, `completed_at` ~1s after `started_at` — and reports
  `cancelled`, not `failure`. Everything downstream of it then reports `skipped` via
  `needs:`, which on this fork looks exactly like the deliberate `ready-to-build` label
  gate, and a `cancelled` run reads as "someone stopped it". Scheduled `Build all` runs on
  the release branch all conclude `skipped` anyway, so nothing scheduled would have
  surfaced it either. **`macos-15` rather than `macos-latest`**: `macos-latest` now tracks
  macOS 26, while `build_orca.yml` passes `-t 10.15` and the deps cache key
  (`build_check_cache.yml`) is keyed on **arch only, not on the runner image** — so a cache
  built on one image is silently consumed on another. Pinning to `macos-15` keeps the SDK
  close to what that target and that cache were built against — and since v2.5.0 moved
  `build_all.yml` to `macos-15` too, both callers of the shared workflows now request the
  same image, which is what makes that image-independent cache key safe rather than merely
  untested. Keep the two in step for that reason. Both `macos-14` and
  `macos-15` are arm64, so the `x86_64` leg is cross-compiled exactly as it was before.
  **The Xcode cleanup in `build_orca.yml` is upstream's again.** Before v2.5.0, its
  `Free disk space` step kept `Xcode_15.4.app` by name. That deletes the whole toolchain
  on `macos-15`, which has only 16.x and 26.x. #149 patched it, and upstream v2.5.0 then
  shipped the same fix: it keeps whatever `xcode-select -p` resolves to. The Helio hunk
  was dropped at the v2.5.0 merge, so don't re-add one. See `HELIO_INTEGRATION.md` → CI/CD
  Workflows.
- **`build_all.yml` is on `macos-15` as of v2.5.0**, so macOS PR coverage is back. Before
  the sync, its `os: ${{ vars.SELF_HOSTED && 'orca-macos-arm64' || 'macos-14' }}` was
  upstream's dead label and was deliberately left for the sync to move (Rule 15).
  `vars.SELF_HOSTED` is **not** set on this repo: run 42443681491's dropped jobs carried
  `labels: ["macos-14"]`, the expression's fallback branch.

### Experimental channel
- **Experimental code lives on the release branch, not on a branch of its own**, behind `helio_experimental_features_enabled()`. `helio-experimental` is a *two-line* branch — the channel header and the version in `version.inc` — re-cut from the release branch whenever a build is wanted. So there is no long-lived divergence to reconcile, and a feature graduates by deleting its gate rather than by porting it: what stable ships is the same code the experimental testers ran
- The channel has to come from checked-out content because the compile is done by upstream-owned `build_orca.yml`, which builds the ref as-is. Giving it a "build feature X" input would be an upstream file edit, and so a conflict on every sync
- **Experimental builds are deliberately offered to stable users** through the ordinary in-app update prompt. That is a product decision, not an accident: the update check reads this fork's own releases (`AppConfig.cpp` `VERSION_CHECK_URL`) and `check_stable_update_only` **defaults to false**, so a prerelease reaches everyone who has not ticked that box. The dialog carries the checkbox next to Skip/Cancel, and the release body — which the dialog renders verbatim — leads with what the build is
- **The version rule is what makes it work, and it is easy to get backwards.** An experimental version must sort *above* the newest stable release and *below* the stable release it anticipates: `2.4.3-exp01` against a `2.4.2` stable. Too low (`2.4.2-exp01`) and the update check skips it — the build publishes, looks healthy, and is offered to nobody. Too high, or missing the marker, and testers are never moved back onto stable when it ships. `version_channel.py` enforces both, and `scripts/helio/test_release_channel.py` pins the rules
- **The format is `X.Y.Z-expNN`, and neither the dot nor the padding is cosmetic.** `get_version()` applies its regex with `std::regex_match` — whole-string — and the prerelease group is `(-[A-Za-z0-9]+)?`, so `2.4.3-exp.1` parses as **invalid** and that release is skipped in silence. **This cannot be fixed in the C++**: the clients that must read an experimental tag are the stable builds already installed, whose copy of that regex was fixed when they were compiled, so the published format is what has to comply. The zero-padding is the second half — prerelease identifiers that are not purely numeric compare as strings, so `exp9` sorts *above* `exp10` and the tenth build of a version would look older than the ninth. Both verified against the shipped matcher and the `semver` library the app links
- Cutting one: re-create `helio-experimental` from the release branch, flip `HELIO_EXPERIMENTAL_BUILD` to `1` and `HELIO_RELEASE_CHANNEL` to `"experimental"`, set `version.inc` to the next patch with an `-expNN` marker, push, then dispatch `helio-release.yml` from that branch
- **Before cutting a *stable* release, check that no unfinished feature is sitting on the branch ungated.** The gate is what keeps experimental work out of a stable build, so a feature that merges before its gate does is, for that window, shipping to everyone. Nothing enforces this — `grep` for the feature's entry points and confirm each is behind `helio_experimental_features_enabled()`. **The #126 warpage views were this entry's worked example and are no longer an instance of it** — the earlier plan is what made them one. They were to merge ungated with a follow-up adding the gate; instead #126 carries its own gate, verified on head `54479766` at 9 call sites: `HelioDragon.cpp:1444` and `:1509` (the outgoing `enableWarpingAnalysis` request field), `GCodeViewer.cpp:1442` (`is_warpage_view` rejected on a stable build), `:1516`, `:2099` and `:2102` (legend and view-type plumbing), `Preferences.cpp:2419` (both residual-stress toggles), `GUI_App.cpp:9927` and `HelioReleaseNote.cpp:903`. **That list is a snapshot of one commit, so re-run the grep rather than trusting it — or the sentence it replaced.** The whole risk here is a single missed entry point, which is exactly what a stale inventory hides; the previous wording is the demonstration, having told two sweeps that a gate which had landed was still pending

### Build Pipeline (reusable workflows)
- `build_check_cache.yml` → `build_deps.yml` → `build_orca.yml`
- macOS signing/notarization gated by `ENABLE_SIGNING` repo variable
- Dependency caching per OS/arch with hash of `deps/**`

#### A dependency pinned to a commit that is no longer a branch tip breaks every platform at once

Worth recognising on sight, because the symptom looks like a fork problem and is not.
On 2026-11-20 **all six `Build Deps` legs and both Flatpak jobs went red at the same
time**, on PRs *and* on the release branch's own post-merge run
([44819525351](https://github.com/Helio-Additive/OrcaSlicer/actions/runs/44819525351)) —
the first build after the v2.5.1 sync, whose `deps/**` changes invalidated every cache
and so forced a real dependency build for the first time in weeks.

The cause was outside this repository. `deps/wxWidgets/wxWidgets.cmake` pins
`OrcaSlicer/Orca-deps-wxWidgets` at commit `b44c39c1`, and that repo's `v3.3.2` branch
has since **moved past it** (tip is now `89844cb1`; `b44c39c1` survives only as the tag
`orca-3.3.2-1`). A shallow clone fetches only branch tips, so the pinned commit's tree is
simply absent:

- CMake (`GIT_SHALLOW ON`) → `fatal: unable to read tree (b44c39c1…)`, `Failed to checkout tag`
- flatpak-builder (`branch: v3.3.2` + `commit:`) is explicit about it →
  `Git commit for branch v3.3.2 is 89844cb1…, but expected b44c39c1…`

**The tell is the shape:** when a dependency Helio has never touched fails identically on
every platform, suspect the pin or its remote, not the fork.

Ownership was settled by Rule 15's own test: both files were byte-identical to upstream
v2.5.1, and neither contains the string `helio`. So this was upstream's, and **upstream
had already written the fix on `main`** — `GIT_SHALLOW OFF`, and on the Flatpak side
dropping the branch name plus `disable-shallow-clone: true`. Per the Scope rule the answer
was to take upstream's text, not to write one, so it was backported verbatim.

**That backport is over.** The v2.5.2 sync (#174) carries upstream's own version of both
files, and our copies are byte-identical to `refs/tags/v2.5.2`, so the whole
"Temporary backports from upstream `main`" section of `HELIO_INTEGRATION.md` was deleted
with that sync — along with the other three rows (`deps/Boost/**`, `deps/OCCT/**` and the
`/var/lib/flatpak` volume in `build_all.yml`), which v2.5.2 absorbed in the same way. The
fork carries no temporary backports now; if one is ever added again, that section is where
it is recorded.

Note a cache hit hides this completely, so "CI was green yesterday" says nothing about
the pin — only that nothing had to clone it.

#### A red `Build all` whose every build leg is green is probably the macOS artifact cleanup

Worth recognising on sight, because the run reports `failure` while nothing was built wrong
and the only casualty is an artifact nobody notices is missing until they go looking for it.

`build_orca.yml`'s `Delete intermediate per-arch artifacts` step removes the two
`OrcaSlicer_Mac_bundle_{arm64,x86_64}_<sha>` bundles once the universal DMG exists. It is
`geekyeggo/delete-artifact@v6` with `failOnError` defaulting on, so a flake in GitHub's
artifact API fails the step. Seen on [run 45923595817](https://github.com/Helio-Additive/OrcaSlicer/actions/runs/45923595817)
(PR #180, 27 Nov 2026) — 1 failing job out of 49:

```
Attempt 1 of 5 failed with error: Request timeout: …/ArtifactService/DeleteArtifact. Retrying…
##[error]Failed to delete artifact: "OrcaSlicer_Mac_bundle_x86_64_…":
         Received non-retryable error: Failed request: (404) Not Found: artifact not found
Artifact 'OrcaSlicer_Mac_bundle_arm64_…' (ID: 15167704794) deleted
```

The first `DeleteArtifact` timed out server-side having **succeeded**; the retry's `404` is
non-retryable, so the step fails on a deletion that already happened.

**The tell:** the step runs after the build, so `Build universal mac app bundle` and
`Create DMG without notary` are both green in the same job, as are all six build legs and
all seven `Unit Tests` jobs. What it costs is the *next* step — `Upload artifacts mac` is
skipped, so **the run produces no macOS universal DMG**. On a `ready-to-build` PR that is
the whole point of the label, and nothing else in the run looks wrong.

**Re-run the whole run, not the failed job.** The step's own comment explains it defers
deletion "so a failed run keeps them available for a re-run instead of forcing a full
rebuild" — which assumes the deletion did not happen. When it did and the step failed
anyway, a job-level re-run finds nothing for `Download macOS app bundles` and only a full
re-run regenerates the DMG.

Upstream's, not ours: the step is byte-identical to `v2.5.2` and the file's only Helio
hunks are the two signing-condition ones (see *External slicer regression tests* below).
Rule 15 — record it, don't add `continue-on-error`.

### Build All (`build_all.yml`)
- Triggers on push/PR to `main`, `release/*` and `orca-latest-parity-bambu`
- Runs full build matrix + unit tests + Flatpak builds
- **On `orca-latest-parity-bambu`, PR builds are opt-in**: the PR must carry the
  `ready-to-build` label. PRs to `main` / `release/*` are not label-gated. This is how a
  reviewer asks for build artifacts on a parity PR. Four jobs enforce it directly —
  `build_linux`, `build_windows`, `build_macos_arch`, `flatpak` each carry the `if:`.
  The other two do not: `build_macos_universal` (`needs: build_macos_arch`) and
  `unit_tests` (`needs: build_linux`) skip only because their dependency skipped. Same
  outcome today, but the gate on those two is inherited, not stated — dropping or
  re-pointing a `needs:` would let them run unlabelled.
- **A red `build_linux` costs the *Linux* Catch2 jobs, and only those.** The unit-test
  jobs each depend on their own platform's build, so the blast radius is two of seven —
  read from the parsed `jobs.*.needs`, not from the job names:

  | unit-test job | `needs:` |
  |---|---|
  | `unit_tests_linux_x86_64`, `unit_tests_linux_aarch64` | **`build_linux`** |
  | `unit_tests_windows_x64`, `unit_tests_windows_arm64` | `build_windows` |
  | `unit_tests_macos_arm64` | `build_macos_arch` |
  | `unit_tests_flatpak_x86_64`, `unit_tests_flatpak_aarch64` | `flatpak` |

  The mechanism for the Linux pair: `needs: build_linux` +
  `if: ${{ !cancelled() && success() }}`, and `success()` is false if any needed job
  failed — so a red `build_linux` skips them. `build_linux` goes red at
  *Run external slicer regression tests* (`build_orca.yml:403`), which runs **after**
  everything they consume: *Build slicer and tests* (`:381`) and
  *Upload Test Artifact* (`:393`). The bundle is built, uploaded and left unexpired, and
  the jobs decline to run it anyway.

  **Do not over-state this, in either direction.** It was once true that a red external
  suite cost the fork *every* Catch2 assertion, and this file said so; the v2.5.x syncs
  added the Windows, macOS and Flatpak test jobs, each wired to its own build, so that
  claim is now wrong and was corrected here only after review caught it. Equally, a red
  `unit_tests` on **any** platform is real and must not be waved through — since the
  v2.5.1/v2.5.2 syncs the external suite has been passing and all seven jobs have been
  running (see *External slicer regression tests* below for the runs and the caveats).
  The Linux coupling is
  unchanged, so the signal goes away again the moment that third-party suite goes red,
  which it can do without a commit here. The gate is inherited upstream code, so per
  Rule 15 it is recorded here, not patched; #133 carries the options.
- **The test targets are compiled on Linux, Windows and macOS arm64 — and the one gap is
  macOS x86_64.** `BUILD_TESTS` is `OFF` by default (`CMakeLists.txt:167`), and three legs
  turn it on. Verified against the current tree rather than quoted, because the line
  numbers below move with every sync — re-derive with
  `grep -nE 'build_linux\.sh|build_win\.bat|build_release_macos\.sh' .github/workflows/build_orca.yml`:

  | leg | invocation | tests? |
  |---|---|---|
  | Linux | `./build_linux.sh -istrlL` | ✅ `t` → `BUILD_TESTS=1` (`build_linux.sh:116`) |
  | Windows x64 + arm64 | `build_win.bat -s --tests …` | ✅ `--tests` → `-DBUILD_TESTS=ON` (`build_win.bat:555-557`) |
  | macOS **arm64** | `build_release_macos.sh … -t 10.15 -T` | ✅ uppercase `-T` → `BUILD_TESTS=1` (`build_release_macos.sh:45`, `:338`) |
  | macOS **x86_64** | same command, **without** `-T` | ❌ the `-T` is `arch == 'arm64'`-conditional |

  Note `getopts ":dpa:snt:xbc:i:j:Tuh"` still makes **lowercase `-t` the deployment
  target** and **uppercase `-T` the tests flag**, which is the trap that made this
  paragraph wrong twice. The arch-conditional `-T` is also why there is no
  `unit_tests_macos_x86_64` job — the seven jobs listed above are exactly the
  configurations that compile tests.

  **This paragraph has now been wrong in both directions, which is the thing to remember.**
  It first claimed cross-platform test coverage that did not exist (#126, corrected by
  Codex on #138); it was then rewritten to say tests compile *only* on Linux, which was
  true at the time and which the v2.5.x syncs falsified by adding `--tests` and `-T` — and
  it kept asserting the old state, with stale line numbers, until review caught it on
  #181 after that PR had already merged. So "it built on every platform" is now *weak*
  evidence about `tests/**` rather than none at all: it covers everything except macOS
  x86_64. Check the invocations instead of trusting this table.
- **The `paths:` filter runs before the label gate.** GitHub evaluates trigger paths at
  the workflow level, so a PR that touches no path in the `pull_request` `paths:` list
  never starts the workflow at all and the `ready-to-build` label does nothing — the
  label cannot re-trigger a workflow that was filtered out. Keep the `pull_request`
  `paths:` list a superset of anything a reviewer might want built; it previously omitted
  `resources/**` and `localization/**` (which the `push` filter already had), which left
  the label inert on profile-only and translation-only PRs.
- Adding those paths does **not** make profile syncs build automatically — the label gate
  still skips every job on an unlabelled parity-branch PR. Widening `paths:` only changes
  whether the workflow *starts*; the label decides whether it *builds*. The exception is
  PRs based on `main` / `release/*`, which are not label-gated: a PR to those branches
  touching only a filtered path now builds the full matrix. **This fork does open such
  PRs** (see Git Workflow below), so this is a real cost, not a theoretical one. An
  earlier revision of this line claimed the fork opens none.

### External slicer regression tests — green since the v2.5.1 sync; red 14 Sep–20 Nov 2026 on a v2.4.2 tree (#133)

**Pinned since Dec 2026 (#133, owner's decision).** The step now fetches `orca-test-repo` at
`279fdb693626cd104ab3875b4710bb916fa29acd` instead of cloning its default branch. That SHA is
an inference, not a log record: no run logs the suite revision, but the merge times of
`orca-test-repo` PRs #40 (26 Nov) and #41 (8 Dec) put it at `main`'s tip during the last real
green release-branch build (run 46945965602, 2 Dec). It is a **Helio hunk** in upstream-owned
`build_orca.yml` (listed in `HELIO_INTEGRATION.md` → "upstream files carrying Helio hunks"):
keep it at every sync, and move the SHA only on purpose after a green run against it. Text
below that calls the clone unpinned, or says not to patch the file, predates this.

**Current state, 25 Nov 2026: passing, and the mechanism that made it dangerous is
unchanged.** Read this block before the historical analysis below it, which describes a
tree this fork no longer has.

| | then (29 Oct, v2.4.2 tree) | now (21 Nov, v2.5.1 tree) |
|---|---|---|
| suite | `25 failed / 58 passed / 4 skipped / 6 xfailed` | **`84 passed, 0 failed`** / 4 skipped / 5 xfailed |
| `build_linux` | red | **green** |
| `unit_tests` | skipped on every PR | **runs** — 3,023 tests, 21,010 runs, 0 failures |

**The baseline run this section says has never been taken, now exists — three times.**
Its strongest complaint was that all 25 failures had *"only ever been observed in PR
builds"* with no release-branch baseline to compare against. Release-branch post-merge
runs [44895806778](https://github.com/Helio-Additive/OrcaSlicer/actions/runs/44895806778),
[44935255665](https://github.com/Helio-Additive/OrcaSlicer/actions/runs/44935255665) and
[44935380778](https://github.com/Helio-Additive/OrcaSlicer/actions/runs/44935380778)
(21 Nov) all concluded **success**, with `Run external slicer regression tests` green and
`Unit Tests` green on Linux x86_64, Linux aarch64, Windows x64 and Windows arm64. So the
ten crashes this section attributes to *"our own binary"* — the four `transform-*`
SIGSEGVs among them — **no longer reproduce on this tree against this suite revision.**

**A fourth baseline run, on a v2.5.2 tree, carries the same reading plus one caveat.**
Release-branch push run
[46019235385](https://github.com/Helio-Additive/OrcaSlicer/actions/runs/46019235385)
(27 Nov, `28c48a48`) ran both `build_linux` legs green — so `Run external slicer
regression tests` passed on the release branch on a v2.5.2 tree as well — and six of the
seven `Unit Tests` jobs green. It still concluded **failure**, on exactly one job:
`Flatpak aarch64 / Flatpak Unit Tests`, where one upstream Catch2 case **segfaulted**
(1 failed of 3,063). That case and the whole `src/slic3r/plugin/**` subsystem it exercises
are byte-identical to upstream v2.5.2 with zero Helio content, and the same leg passed on
three PR runs earlier the same day (log-verified on one of the three). **That makes a content
regression from `28c48a48` unlikely but does not exclude one**, and the reason is worth keeping
because it is easy to get wrong: a PR run builds the *merge* commit, not the head, and the two
green comparisons each control a different variable and neither controls both.

| green comparison | controls for | does **not** control for |
|---|---|---|
| `f844b433` (run 45954107856 — the log-verified row) | #126's content: its tree differs from `28c48a48` by **only** `HelioChannel.hpp`, with the plugin subsystem, the test and `run_unit_tests.sh` byte-identical | the channel. It was built `HELIO_EXPERIMENTAL_BUILD 1`; the failing run was `0`, so `helio_experimental_features_enabled()` differs and the test links `libslic3r_gui` either way |
| `48695065` (run 45923595817, job-level) | the channel — also `HELIO_EXPERIMENTAL_BUILD 0`, the failing configuration | #126's content: it merged into `cade5f32`, before #126 landed |

And **neither controls the environment**, which is not pinned at all: `unit_tests_flatpak.yml`
runs in `ghcr.io/flathub-infra/flatpak-github-actions:gnome-50`, a **floating tag**, installs
the runtimes best-effort (`|| true`), and no run records the resolved digest or runtime
versions. So "the same test passed earlier today" is evidence about the source tree and says
nothing about the sandbox. Note the green history is only visible on **PR** runs: scheduled
release-branch runs skip the Flatpak legs, the same trap as the paragraph below.

**Those two facts do not make it upstream's, and #193 does not claim they do.** They dispose of
one half of the ownership question — the defect does not *sit inside* a Helio hunk — and say
nothing about the other half, whether one *causes* it. `slic3rutils_tests` links
`libslic3r_gui` and `libslic3r` (`tests/slic3rutils/CMakeLists.txt:77`), and the fork changes
both — `Plater.cpp` is `+2416/−276` against v2.5.2, `AppConfig.cpp` `+29/−1`,
`PrintConfig.cpp` `+21/−0` — so a Helio change elsewhere in that binary is not excluded, and
neither is the Python runtime or the Flatpak sandbox, which no source comparison covers.
Resolving it needs what the regression-suite analysis below prescribes for its own crashes: a
causal trace, or a reproduction on unmodified upstream v2.5.2 in the same sandbox. Until then
attribution is **open** on #193. Rule 15's *operational* conclusion is unaffected and does not
depend on it — do not patch the upstream files, and do not quarantine the test — but that is a
rule about what to change, not a finding about what caused it. Raised by CodeRabbit on #194;
an earlier revision of this paragraph called it "an intermittent upstream defect" outright,
which is the same conclusion-outruns-evidence move this file records six times below. The point for this block: `unit_tests` *running* again
does not make it *reliably green*, and a red unit-test job still has to be read from the
job log rather than assumed to be either real or this flake.

**That is an observation, and the historical attribution stays unresolved.** It is
tempting to read it as clearing those crashes to upstream, and an earlier revision of
this block did exactly that. It does not follow: **both variables moved at once.** The
slicer tree went v2.4.2 → v2.5.1, *and* the suite is floating and records no revision,
so the runs cannot separate "upstream fixed the defect" from "the suite stopped
exercising it". Neither check the analysis below prescribes was performed — no per-case
causal trace, and no reproduction on unmodified upstream with the same inputs and the
same suite revision. Until one of them is, the question is **open**, exactly as that
section says. Reporting these runs is not the same as answering it.

**What had *not* changed then (before the pin above).** The clone was still unpinned and
still recorded no revision, so this says nothing about future runs: one commit in
`orca-test-repo` can recreate the skew against a v2.5.2 tree with no commit here. Do not
read "green" as a standing fact — the whole point of the section below is that this
repository has over-read exactly this evidence, in the reassuring direction, six times.

**Why the dated analysis below is kept rather than deleted.** This section instructs that
when it stops applying, the dated incident details should be deleted and the
unpinned-clone warning and ownership reasoning kept. That is followed only in part,
deliberately: **#133 is still undecided**, and its options are priced against exactly
that evidence (what the 25 failures were, what pinning to `0dfd8df` would cost). Deleting
it while the decision is open would remove the basis for the decision. It is therefore
**labelled historical** instead, and should be deleted once #133 is closed.

---

**Everything below this line is a historical record of the 14 Sep – 20 Nov 2026 incident
on a v2.4.2 tree. It is not the current state.** It is an observation of a moving
third-party repository, not a standing fact, and it describes builds of this fork while
pinned to **v2.4.2**, between 14 Sep and 12 Oct 2026. The suite is cloned unpinned, so its result can change without
any commit here — and it can change to *green*, or to a **genuine** failure. Re-check
against the job log before concluding a red `build_linux` is this issue; do not treat a
red Linux leg as pre-diagnosed. If you confirm it still applies, note the date on #133.

**When it stops applying, re-scope this section — do not delete it.** An upstream sync past
v2.4.2 may close the version skew below, but it does not fix the **mechanism**: `:410` still
clones a default branch with no ref, so one later commit in `orca-test-repo` can recreate
the skew against a post-2.4.2 tree with no commit here. Delete the dated incident details
(the drift table, the 2.5.0-dev baseline, the `0dfd8df` numbers) and keep the unpinned-clone
warning and the ownership reasoning, which are durable. Deleting the lot discards the one
part that stops this being re-derived a twelfth time.

**How good is the evidence below — read this before quoting any of it.** The step records no
suite revision, so *nothing here establishes which revision produced which result*; every
such link is inferred from run times and is not sound (see the re-run note). What survives
that gap are the claims that do not depend on the revision at all: that the clone is
unpinned (read from the workflow), that #135 contains no C++ and so cannot have changed
slicer behaviour, and the ownership facts. Treat the rest as dated observation. Where this
section states a conclusion, it is about the runs named — not a rule about future ones.

`build_orca.yml:403` runs a pytest suite from a **third party's default branch, cloned
unpinned on every build**: `git clone --depth 1 https://github.com/OrcaSlicer/orca-test-repo.git`
(`:410`) — no tag, no SHA, no `--branch`. Over that window it was the sole red check on
every PR that built, and **none of the changes in #126, #135 or #137 could have turned it
green** — which is a claim about those three diffs, not about the repository. Changes that
plainly *could* turn it green exist: pinning the clone, a sync that aligns this tree with
the suite's expectations, or implementing the features its failing cases exercise. None was
in those PRs.

**Attribution rests on one sound argument and several weaker ones. Use the sound one.**
Three structurally unrelated diffs produced a byte-identical tally: #135 (two files,
`build_all.yml` trigger paths + `CLAUDE.md`, **no C++ at all**), #126 (26 files of GUI/C++)
and #137 (a Helio download-lifecycle change).

- **Sound, and independent of the suite revision:** #135 compiles no code, so it cannot
  have changed slicer behaviour. Whatever made its Linux leg red was not its diff. That
  argument needs no revision data and is the one to cite.
- **Weaker:** that the three *identical* tallies show a common cause. It is suggestive, but
  it assumes the three runs used the same suite revision, which nothing recorded. Same for
  the same commit going `13 failed` → `24 failed` 21 hours apart with no push between —
  consistent with the suite moving, and not proof of it.

So "this red is not my diff's" is well supported for a diff that touches no compiled code,
and is an inference for anything else. Check it per-PR rather than by precedent.

**What is established is *provenance*, not *cause*, and provenance does NOT clear a PR.**
`orca-test-repo` is public and `git clone` works (only the GitHub *API* is scoped to Helio
repos), so the suite can be read directly rather than inferred from our job logs. What that
measures is **when each failing case entered the repository** — and that is all it measures.
It does not say why any case fails, and critically it does **not** establish that a PR's diff
is innocent: a case added after v2.4.2 can perfectly well expose a regression a Helio hunk
introduced in long-standing code. Version skew is established for some of the 25, refuted for
others, and untraced for the rest. Two measured facts:

- **Every failing case postdates our pin, and they arrive from two commits.** All 25 failures
  live in `test_cases.py` (21) and `test_settings_import.py` (4). `8d475c2` *"CLI Test Suite"*
  (31 Aug 2026, merged `a4faa36` on 8 Sep) introduced **20** of them — 16 in `test_cases.py`
  and all 4 in `test_settings_import.py`; `f720aad` (11 Sep) introduced the **5**
  `mixed-filament-*` cases. Dating each failing case file by its introducing commit
  (`git log --diff-filter=A`) returns **those two dates and nothing else**. No failure comes
  from content that predates v2.4.2. That also explains the 8 Sep → 14 Sep flip this section
  opens on: the suite merged to `main` on 8 Sep.
- **The baseline is re-pegged to upstream `main` automatically.**
  `cases/_snapshots/cli_surface_full.json` is refreshed by `github-actions[bot]` under the
  commit subject *"Refresh `cli_surface_full.json` from OrcaSlicer main"* — **10 times**
  between 25 Sep and 26 Oct 2026. Twelve commits touch that file in all; the other two are
  the suite's own introduction and a formatting normalisation, both human-authored.

So the suite is a **moving conformance test against upstream `main`**, and we build v2.4.2 —
*an inherited workflow pulling a floating upstream-`main` artifact into a release-pinned fork*.
This dating is **revision-independent**: it asks when a case entered the repository, not which
revision a run resolved, so the unrecorded-SHA gap below does not weaken it.

**What provenance does not buy — and the measurement nobody has taken.** It is tempting to read
"every case postdates our tree" as "no PR's diff caused these". It does not follow. Dating a
case establishes neither that it fails on an unchanged baseline nor that Helio hunks cannot
reach the code it exercises — and the transform crashes make that concrete, since `--scale`
and `--rotate-*` are long-standing paths a Helio change to shared geometry or G-code code
could plausibly disturb. Two further non-arguments: `grep -i` for `helio|thermal_index|warpage`
across the **entire suite** at `main` returns nothing, which means the cases name no Helio
identifier but says nothing about which code they *execute*; and #135 compiling no C++ clears
**#135's** diff only, not any other PR's.

**And the identical-failure-set argument cannot close this gap either.** Matching sets across
#126 and #140 show a *common* cause — but a Helio hunk already merged on
`orca-latest-parity-bambu` would be common to every PR too, and would produce exactly the same
identical sets. So there are **three** candidate causes, not two: inherited upstream behaviour,
a Helio hunk already merged on the release branch, and the PR under test. PR builds alone
separate none of them.

The measurement that separates them is a run of the suite against the **unmodified release
branch**, and **it has never been taken.** `build_all.yml`'s scheduled trigger is gated
`github.event_name != 'schedule' || github.repository == 'OrcaSlicer/OrcaSlicer'` (`:79`), so
the daily cron builds nothing on this fork. **Do not check that by the run's conclusion — it
reads `success`.** Since the v2.5.0 sync added `Publish Test Results` (`if: !cancelled()`), that
one job runs while all fourteen build and test jobs skip, and it alone decides the run-level
conclusion: runs 46215684302 (29 Nov), 46097836174 (28 Nov) and 45928169103 (27 Nov) each
report `skipped:14 success:1` under a **green** check mark. This line previously said every
scheduled run concludes `skipped`, which was true when written and now reads in the
reassuring direction — a `success` on a scheduled release-branch run is **not** a baseline
build. Ask the jobs, not the run. The
last `build_linux` that actually executed on the release branch was **28 Aug 2026**, eleven
days *before* the CLI suite merged to `orca-test-repo` on 8 Sep (superseded by the four
release-branch runs named in the current-state block above; kept because the rest of this
paragraph's argument rests on the gap it describes). So **all 25 failures have only
ever been observed in PR builds**, and no baseline exists to compare them against.

A **`workflow_dispatch` on `orca-latest-parity-bambu`** gets the first separation and needs no
divergence or permission. Verified against the job conditions rather than assumed — for
`workflow_dispatch`, `github.event_name != 'schedule'` is true so the fork gate passes, and
**both label-gate clauses are `pull_request`-scoped** (`github.event_name != 'pull_request'`
short-circuits them), so `ready-to-build` is irrelevant. `build-deps-only` defaults to `false`,
so `build_linux` runs with the regression step included. Generally useful beyond this entry:
**a manual dispatch bypasses the `ready-to-build` gate entirely**, which is the escape hatch
when the `paths:` filter has excluded a PR (how #109 was built).

**But that dispatch builds the release branch, so it carries the merged Helio hunks too — it
separates the PR from the other two and cannot tell upstream behaviour from a merged Helio
regression.** Do not read a reproducing baseline as "not ours".

### Rule 15's own test answers it for the 10 crashes, and costs nothing

The prescribed ownership test — `git diff <upstream baseline> HEAD -- <file>` — settles this
without building anything. Against **upstream `refs/tags/v2.4.2`** (fetchable: `git fetch
--depth 1 https://github.com/OrcaSlicer/OrcaSlicer.git refs/tags/v2.4.2:refs/tags/v2.4.2`),
every entry point the 10 crashes exercise is **byte-identical to upstream**:

| file | role for these crashes | vs upstream v2.4.2 |
|---|---|---|
| `src/OrcaSlicer.cpp` | CLI entry: `--scale`, `--rotate-*`, `--datadir`, `--outputdir`, and the handler that should catch instead of abort | **identical** |
| `src/libslic3r/Config.cpp` / `.hpp` | option deserialization, throws `ConfigurationError` | **identical** |
| `src/libslic3r/Model.cpp`, `Geometry.cpp` | transform application | **identical** |
| `src/libslic3r/PrintConfig.hpp` | option definitions | **identical** |
| `src/libslic3r/PrintConfig.cpp` | option definitions | `+21/−0` — **purely additive**: three new `helio_*` option defs (`helio_printer_id`, `helio_initial_room_air_temp`, `helio_layer_threshold`). No existing option or deserialization path touched |

So the segfaults on long-standing transform options and the unhandled-exception aborts are in
**implementations this fork has not modified**. That is what the test shows, and it is worth
having — but it is **half** of the ownership question, not the answer.

**Attribution is unresolved. Do not record these as upstream's on the strength of the table
above.** Scope covers a defect *sitting inside* a Helio hunk **or caused by one**, and the diff
only disposes of the first. The fork changes `GCodeProcessor.cpp` (`+70/−1`), `AppConfig.cpp`,
`PlaceholderParser.cpp` and much of the GUI, and a CLI run links all of it — so unchanged entry
points do not establish that nothing Helio changed makes them fail. An earlier revision of this
paragraph asserted *"by Rule 15 they are upstream's"* while stating this same limit two
sentences later; that was the conclusion outrunning its evidence, and it is the sixth instance
of this entry doing so in the same direction.

What would actually resolve it, either one:

- a **per-case causal trace** from the crash to the code that produces it, checked against the
  Helio hunks that code links; or
- a reproduction on **unmodified upstream v2.4.2** with the same inputs and the same suite
  revision. Note a reproduction on *the fork* distinguishes nothing — it is consistent with
  both causes.

Until one of those exists: not patching upstream code remains right under Rule 15, but **that
is not a licence to exclude a fix to a Helio hunk** if a trace finds one responsible. "We did
not touch `OrcaSlicer.cpp`" is not an answer to "did our change break it".

### Attribution: what the 25 actually report (29 Oct run)

**10 of the 25 are our own binary crashing. That is not version skew and must not be filed as
it.** Read from the job log, `[no_crash] process was killed by signal N`:

| cases | signal | what the log shows |
|---|---|---|
| `transform-rotate-x`, `transform-rotate-y`, `transform-rotate-z`, `transform-scale` | **11 (SIGSEGV)** | segfault, `expected exit code 0, got -11` |
| `datadir-missing-parent-directory`, `outputdir-missing-parent-directory` | **6 (SIGABRT)** | `terminate called after throwing an instance of 'boost::filesystem::filesystem_error'` |
| `nil-value-for-vector-option`, `nil-value-for-scalar-vector-option`, `nil-value-for-machine-axis-array-option`, `load-filaments-count-exceeds-project` | **6 (SIGABRT)** | `terminate called after throwing an instance of 'Slic3r::ConfigurationError'` |

**`--rotate-x`, `--rotate-y`, `--rotate-z` and `--scale` are long-standing CLI options, not
2.5.0 additions.** A segfault there cannot be explained by a newer test or a refreshed
snapshot — it is a defect in the binary this fork ships. The six aborts are unhandled
exceptions where the case asserts a clean error exit instead. Whether upstream `main` has since
fixed any of them is **unchecked**; that would make them skew *symptoms*, but it is not known.

The rest, for completeness:

| group | count | reading |
|---|---|---|
| `mixed-filament-*` | 5 | **skew, established** — `Invalid option --filament-is-mixed`, absent in this tree |
| `test_settings_import.py` | 4 | see the carve-out below — 1 skew, 1 test-repo-internal, 2 our binary disagreeing with itself |
| missing-key / behavioural (`partial-load-filaments-variant-key-zero-filled`, `variant-key-zero-filled-on-full-filament-load`, `vector-override-single-value-multi-filament`, `filament-override-with-support-disabled`, `invalid-boolean-option-value`, `boolean-flag-help-shows-no-argument`) | 6 | **untraced individually.** Some report absent config keys (skew-shaped); `invalid-boolean-option-value` reports our binary accepting an invalid value (`expected exit code 254, got 0`), which is not |

So: **skew established for 6, refuted for 10, open for 9.** Anyone citing this section to
dismiss a `build_linux` red must say *which* case, and the 10 crashes are not available for
that argument — nor, absent the baseline run above, is any of it available as a blanket
clearance for a PR that compiles code. This matters for the option choice too — "accept as advisory" is accepting a
step that is currently reporting four segfaults.

**Carve-out: the 4 `test_settings_import.py` failures are NOT explained by the above, and one
of them may be a real defect in our binary.** That module reads **no snapshot** — `grep`
for `cli_surface` in it returns nothing. It derives probe expectations *"from the fixture
preset files themselves"* and checks that the artifacts our binary exports agree with each
other. So the bot-refresh argument does not reach it, and "the test is newer than v2.4.2"
does not establish that the behaviour it checks is. Taking them one at a time, from the
29 Oct log:

| case | what it reports | reading |
|---|---|---|
| `multi-filament:4-ordered` | `Invalid option --filament-is-mixed` → setup params error | skew: the flag does not exist in this tree |
| `test_reference_gcode_only_3mf_is_self_consistent` | `filament_mixed_*` / `filament_dev_ams_drying_*`: `'""'` vs `['']` | compares two **checked-in fixtures** and never invokes our binary — a test-repo-internal inconsistency |
| `multi-filament:partial-2-of-4` | `filament_cooling_before_tower`: gcode `['10','0','0','0']` vs json `['10']` | **our binary disagreeing with itself**; not a Helio key, not a snapshot artifact |
| `3mf+uptodate` | same `filament_cooling_before_tower` disagreement | as above |

The last two are the point. A v2.4.2 binary emitting a 4-element vector into the G-code
config block and a 1-element one through `--export-settings` is an internal inconsistency in
the build we ship. It may well be fixed in upstream `main` — that would make it a skew
*symptom* rather than a Helio defect — but **that has not been checked**, and nothing above
licenses waving it away. This is exactly the hazard this section's point (3) predicts: a
step known-red for explainable reasons swallowing one that is not yet explained. Do not cite
the bot-refresh mechanism at a `test_settings_import.py` failure.

**The observed drift over this window, kept for the dates rather than for the argument:**

| date | result |
|---|---|
| 8 Sep | ✅ passed |
| 14 Sep | 13 failed / 61 passed / 10 xfailed |
| 26 + 30 Sep | 24 failed / 58 passed / 7 xfailed |
| 10 Oct | 25 failed / 58 passed / 6 xfailed |

Failures roughly doubled in a month while `xfailed` *fell* — cases arrived faster than they
were marked, and some marks were removed.

**That option is now closed, and not on the strength of this table.** The table is four
observations and never could have settled it. What settles it is the mechanism above: the
failures are not a backlog of cases awaiting `XFAIL` markers, they are a conformance diff
against a baseline a bot regenerates from upstream `main`. Marking them would not help — the
next refresh re-derives them. And **upstream will not pin the clone for us**: checked
directly, `OrcaSlicer/OrcaSlicer`'s `build_orca.yml` on `main` still runs
`git clone --depth 1 … orca-test-repo.git` with no ref, identical to `v2.4.2`. Upstream has
no reason to change it — it builds `main`, so a main-tracking suite is correct *for upstream*.
The unpinned clone is a defect only for a **release-pinned fork**, which is us. Do not
re-open "wait for upstream" on #133 without new evidence about upstream's own CI.

**Superseded: the owner chose to pin it in `build_orca.yml`** (see the top of this section).
The reasoning this paragraph used to give still prices the choice: the manifest marks the file
`owner: upstream`, so the pin is a deliberate Helio divergence in an upstream-owned file for a
problem only this fork has, to be carried through every sync.

**The shortcut this paragraph used to take is now false: its Helio delta is two hunks, not
zero.** It settled ownership with *"`grep -c -i helio` on it returns 0"*; that count is
**2** (measured on `28c48a48`). So ask the hunks, which is what Rule 15 says anyway:

```
# $SYNCED is the upstream release version.inc names, derived — not typed. Rule 15 in
# HELIO_INTEGRATION.md has the derivation, and the cases where version.inc is itself
# the wrong baseline.
git diff --ignore-cr-at-eol "$SYNCED" HEAD -- .github/workflows/build_orca.yml
```

**Naming a release in that command rather than deriving it would re-create the rot this
paragraph exists to fix** — against a fixed `v2.5.2` the diff starts reporting upstream's
own v2.5.2→vNext changes to this file as Helio hunks the moment a sync lands, which is the
"makes inherited upstream changes look Helio-owned" failure the Scope section opens with.
The `2` below is a dated measurement and may rot; the command must not. Caught by
CodeRabbit on #192, where the first draft of this very paragraph hardcoded the tag.

Measured on `28c48a48` (`version.inc`: 2.5.2), both hunks are the macOS signing condition
and nothing else — `Sign app and notary` extended with `vars.ENABLE_SIGNING`, and
`Create DMG without notary` rewritten as its exact negation — each carrying a `# Helio:`
comment. **Non-empty is not ownership of the whole file**, so this corrects the argument
and leaves the conclusion standing: the
`orca-test-repo` clone sat outside both hunks, byte-identical to upstream. Since #133 it is a
third Helio hunk: the pin.

Whether that line was wrong when written or rotted later **cannot be read off this clone**,
and is not worth guessing: `git log -S 'vars.ENABLE_SIGNING'` on the file bottoms out at
`8df6c510`, which is a `.git/shallow` boundary — the same graft-boundary artefact the Scope
rule warns about for `blame`. It is wrong now, which is what the next reader needs.

**A re-run means something only if both runs provably used the same suite — and today
nothing records that.** The step clones a default branch with no ref and logs no SHA, so two
attempts may or may not have fetched the same revision, and **there is currently no sound way
to find out after the fact.** Commit timestamps do not answer it: they are authoring dates,
not the moment a commit became the default-branch tip, and they cannot reveal a force-push.
So an interval that *looks* commit-free does not establish that two runs ran identical code,
and a changed outcome across it cannot be called real flake on that basis.

What that means in practice:

- **Before** comparing two runs, make the revision recordable — have the step print
  `git -C "$test_repo_dir" rev-parse HEAD`. That is a one-line change to upstream-owned
  `build_orca.yml`, so it is **not ours** under Rule 15; it is noted on #133 as one more
  thing the relocate-into-a-Helio-workflow option would buy.
- **Until then**, treat any revision claim as an inference and say so, rather than
  presenting it as measured.
- For the failures recorded here the runs completed in ~150s with their test bodies executed
  and no checkout/install/runner error. Those observations establish that **the suite ran
  without infrastructure errors** — they do **not** rule out nondeterministic assertions,
  which look exactly like that. So flakiness was never excluded on these runs, and they do
  not establish that a re-run was unnecessary: with no recorded revision and no repeated run
  against a known identical one, the honest position is that it is unknown. (The table
  above also rules out a single body count for the window: failed + passed + xfailed is
  84 on 14 Sep and 89 on 26/30 Sep and 10 Oct.)

**What to know before choosing an option.** Both points below are measured against the
external repository as of **2 Nov 2026**, which is still moving, so re-check rather than
re-derive.

- **`orca-test-repo` has no tags.** `git ls-remote --tags` returns nothing — only `main` and
  four `hanif/*` branches. So a pin can only ever be a raw SHA, re-picked by hand each sync.
  (Those branch names track the cases we see red: `hanif/load-filaments-count-fixed`,
  `hanif/ams-drying-ledger`, `hanif/refresh-golden-baseline`.)
- **`0dfd8df` (5 May 2026) is the one defensible SHA, and it keeps the step working.** It is
  the last commit before the CLI suite. Its `run_test.py` is a standalone gcode validator
  — *"Slice every .3mf in `test_projects/` and check output size"* against `baseline.json` —
  so `python3 run_test.py <binary>`, the exact invocation at `:411`, still runs. At `main` the
  same filename is only a wrapper that shells out to `pytest .`, so the two are drop-in
  compatible and a pin does not strand the step.

  **Price the pin against the whole suite, not just its reds.** This was first recorded as
  *"trading away nearly all of the suite's coverage"*, which overstated the cost; a correction
  then called the lost content *"not coverage, just 25 guaranteed reds"*, which understated it
  by the same move in reverse. Neither is right. On the 29 Oct run the suite reported
  **25 failed / 58 passed / 4 skipped / 6 xfailed**, so a pin to `0dfd8df` drops the 58
  passing assertions along with the 25 reds, and those 58 are real coverage of CLI behaviour
  this fork does share with upstream. The cost of the pin is therefore *both* that loss *and*
  the Rule 12 divergence; the benefit is a readable Linux check. That is the trade-off to put
  in front of the decision — do not hand #133 either of the one-sided versions.

  Stated as an observation rather than a prediction: the suite **as inspected on 2 Nov 2026**
  reports 25 failing cases against this v2.4.2 tree. It is cloned unpinned, so a later run can
  report a different count in either direction — and per the attribution table above those 25
  are **not** all incompatibility: 10 are our binary crashing and 9 are untraced. **A pin would
  silence the four segfaults rather than fix them**, which is an argument against option 1 that
  neither of the earlier pricings contained.

  Two things a pin would rest on that are **not** established: that `0dfd8df` is *the revision
  the last green run used* (an inference from clock times — no run records its suite SHA), and
  so that pinning restores a state known to have been green here. The case-dating argument
  above is revision-independent and does not depend on either.

#133 carries the full option list and the evidence. Picking one is a CI-ownership
decision and has been open since 14 Sep; the automated sweep records data points there
rather than choosing. **A reviewer should not read a red `build_linux` as "this PR does
not build"** — the compile and the artifact upload both succeed before the failing step,
so the build status has to be read from the job log, not the check mark. That ambiguity
is itself the risk: every reviewer here is now trained to ignore a red `build_linux`,
which is the state in which a genuine regression gets waved through.

### Profile & locale validation — inactive on this fork
`check_profiles.yml` and `check_locale.yml` are inherited from upstream and both declare
`pull_request: branches: [main]`, each with a `paths:` filter (`resources/profiles/**` and
`localization/**` respectively). **Neither has ever run on a PR here** — 0 `pull_request`
runs for either, per the Actions API — and `check_profiles_comment.yml` (which reports
results via `workflow_run` on "Check profiles") is dead along with them.

That is the status quo, not a guarantee. It holds because Helio PRs almost always target
`orca-latest-parity-bambu`, and the few `main`-based ones (see Git Workflow below) have
not touched `resources/profiles/**` or `localization/**` — not because such a PR is
impossible. One that did would start the checker matching the paths it touched — and the
two run *different* checks, so only one of them is exposed to the validator problem below:

- `resources/profiles/**` → `check_profiles.yml`, which downloads a validator and runs it
  over the full profile tree, then feeds `check_profiles_comment.yml` via `workflow_run`.
  **This is the one that would fail on inherited data** (next paragraph).
- `localization/**` → `check_locale.yml`, which runs gettext `msgfmt --check-format` over
  `localization/i18n/**` and nothing else. No profile validator is involved, so the
  failure mode below does not apply to it.

Do not simply add the parity branch to those filters: as of v2.4.2 the inherited profile
data does not pass the validator the workflow downloads. `check_profiles.yml` fetches the
**nightly** validator built from upstream `main`, while this fork is pinned to the v2.4.2
release, so the validator rejects keys that were valid at v2.4.2 and removed later
(`machine_prepare_compensation_time`, the `filament_dev_ams_drying_*` family). Turning the
workflow on unchanged would fail every profile PR immediately. Pinning the validator to the
matching release, or scoping validation to changed vendors, has to be decided first.

## Git Workflow

- **Never write a bare `@name` in issues, PR bodies, comments or commit messages.** GitHub notifies the account with that login, and quoted tweets, decorators (`@Override`) and variable names can match real users (#97). Write `@name` only for a login you mean to notify; put everything else in backticks or drop the `@`.
- **Base branch**: `orca-latest-parity-bambu` (not `main`)
- **Push remote**: `helio` (never `origin` — that's upstream OrcaSlicer)
- **PRs target**: `orca-latest-parity-bambu` — the default for all Helio work. A few have
  targeted `main` instead (#128, #129 in Aug 2026; #3, #6, #19, #24 older). That is the
  exception, not a second convention, but it is not hypothetical: those bases are **not**
  label-gated, which is why a `build_all.yml` `paths:` entry costs a full matrix there.
  See the Build All section above.

## Overview

OrcaSlicer is an open-source 3D slicer application forked from Bambu Studio, built using C++ with wxWidgets for the GUI and CMake as the build system. The project uses a modular architecture with separate libraries for core slicing functionality, GUI components, and platform-specific code.

## Build Commands

### Building on Windows
**Always use this command to build the project when testing build issues on Windows.**
```bash
cmake --build . --config %build_type% --target ALL_BUILD -- -m
```

### Building on macOS
**Always use this command to build the project when testing build issues on macOS.**
```bash
cmake --build build/arm64 --config RelWithDebInfo --target all --
```

### Building on Linux
 **Always use this command to build the project when testing build issues on Linux.**
```bash
cmake --build build/ --config RelWithDebInfo --target all --
```
### Build System
- Uses CMake with minimum version 3.13 (maximum 3.31.x on Windows)
- Primary build directory: `build/`
- Dependencies are built in `deps/build/`
- The build process is split into dependency building and main application building
- Windows builds use Visual Studio generators
- macOS builds use Xcode by default, Ninja with -x flag
- Linux builds use Ninja generator

### Testing
Tests are located in the `tests/` directory and use the Catch2 testing framework. Test structure:
- `tests/libslic3r/` - Core library tests (21 test files)
  - Geometry processing, algorithms, file formats (STL, 3MF, AMF)
  - Polygon operations, clipper utilities, Voronoi diagrams
- `tests/fff_print/` - Fused Filament Fabrication tests (12 test files)
  - Slicing algorithms, G-code generation, print mechanics
  - Fill patterns, extrusion, support material
- `tests/sla_print/` - Stereolithography tests (4 test files)
  - SLA-specific printing algorithms, support generation
- `tests/libnest2d/` - 2D nesting algorithm tests
- `tests/slic3rutils/` - Utility function tests
- `tests/sandboxes/` - Experimental/sandbox test code

**CI does run these — but check, because it has not always.** Since the v2.5.1/v2.5.2
syncs all seven `unit_tests` jobs run on PRs (Linux x86_64/aarch64, Windows x64/arm64,
macOS arm64, Flatpak x86_64/aarch64), so a failing test now surfaces in CI instead of
nowhere. This file
said the opposite until 25 Nov 2026 — *"CI currently does not … a local `ctest` run is
the only place these assertions are evaluated"* — which was true while the external
regression suite was red, and stopped being true without anyone editing this line.

So confirm rather than assume, in both directions: **a red `unit_tests` must not be
dismissed from the check mark alone**, and a green one covers only the platforms whose
jobs actually ran. If the external suite goes red again, `build_linux` fails and the
**Linux pair** skips with it — the other five are wired to their own builds and keep
running. See *Build All* above for the `needs:` table and *External slicer regression
tests* for the current state.

**And a red `unit_tests` is not always a failed test — the step name is what tells them
apart** (#184). `unit_tests.yml`'s `Delete Test Artifact` step (`:75-79`) carries no
`failOnError`, so the action's default `true` fails the whole job when GitHub's artifact
index 404s a delete that in fact took effect — *after* `Unpackage and Run Unit Tests` has
already passed. That reddens up to **five** of the seven jobs, because `unit_tests.yml`
backs every leg but the two Flatpak ones (`build_all.yml:253`, `:261`, `:269`, `:277`,
`:286`), while the identical cleanup is tolerant in `unit_tests_flatpak.yml:67` and
`build_all.yml:340` — the asymmetry is the whole defect. Recognise it on sight:
`Delete Test Artifact` red, `Unpackage and Run Unit Tests` green,
`(404) Not Found: artifact does not exist`. Upstream's file — byte-identical to
`refs/tags/v2.5.2` with and without `--ignore-cr-at-eol`, zero `helio` matches, and
unfixed on upstream `main` — so per Rule 15 it is recorded here, not patched.

A local `ctest` run is still worth doing on a test change, and worth saying in the PR —
but not for the reason this file gave until 25 Nov 2026. It is **not** true that the
targets compile only on Linux: Windows (both arches) and macOS arm64 compile them too, so
a test that fails to compile is caught on those. The remaining gap is **macOS x86_64**,
whose build omits the `-T` flag. See *Build All* above for the per-leg table and how to
re-derive it.

Run all tests after building:
```bash
cd build && ctest
```

Run tests with verbose output:
```bash
cd build && ctest --output-on-failure
```

Run individual test suites:
```bash
# From build directory
ctest --test-dir ./tests/libslic3r/libslic3r_tests
ctest --test-dir ./tests/fff_print/fff_print_tests
ctest --test-dir ./tests/sla_print/sla_print_tests
# and so on
```

## Architecture

### Core Libraries
- **libslic3r/**: Core slicing engine and algorithms (platform-independent)
  - Main slicing logic, geometry processing, G-code generation
  - Key classes: Print, PrintObject, Layer, GCode, Config
  - Modular design with specialized subdirectories:
    - `GCode/` - G-code generation, cooling, pressure equalization, thumbnails
    - `Fill/` - Infill pattern implementations (gyroid, honeycomb, lightning, etc.)
    - `Support/` - Tree supports and traditional support generation
    - `Geometry/` - Advanced geometry operations, Voronoi diagrams, medial axis
    - `Format/` - File I/O for 3MF, AMF, STL, OBJ, STEP formats
    - `SLA/` - SLA-specific print processing and support generation
    - `Arachne/` - Advanced wall generation using skeletal trapezoidation

- **src/slic3r/**: Main application framework and GUI
  - GUI application built with wxWidgets
  - Integration between libslic3r core and user interface
  - Located in `src/slic3r/GUI/` (not shown in this directory but exists)

### Key Algorithmic Components
- **Arachne Wall Generation**: Variable-width perimeter generation using skeletal trapezoidation
- **Tree Supports**: Organic support generation algorithm  
- **Lightning Infill**: Sparse infill optimization for internal structures
- **Adaptive Slicing**: Variable layer height based on geometry
- **Multi-material**: Multi-extruder and soluble support processing
- **G-code Post-processing**: Cooling, fan control, pressure advance, conflict checking

### File Format Support
- **3MF/BBS_3MF**: Native format with extensions for multi-material and metadata
- **STL**: Standard tessellation language for 3D models
- **AMF**: Additive Manufacturing Format with color/material support  
- **OBJ**: Wavefront OBJ with material definitions
- **STEP**: CAD format support for precise geometry
- **G-code**: Output format with extensive post-processing capabilities

### External Dependencies
- **Clipper2**: Advanced 2D polygon clipping and offsetting
- **libigl**: Computational geometry library for mesh operations
- **TBB**: Intel Threading Building Blocks for parallelization
- **wxWidgets**: Cross-platform GUI framework
- **OpenGL**: 3D graphics rendering and visualization
- **CGAL**: Computational Geometry Algorithms Library (selective use)
- **OpenVDB**: Volumetric data structures for advanced operations
- **Eigen**: Linear algebra library for mathematical operations

## File Organization

### Resources and Configuration
- `resources/profiles/` - Printer and material profiles organized by manufacturer
- `resources/printers/` - Printer-specific configurations and G-code templates  
- `resources/images/` - UI icons, logos, calibration images
- `resources/calib/` - Calibration test patterns and data
- `resources/handy_models/` - Built-in test models (benchy, calibration cubes)

### Internationalization and Localization  
- `localization/i18n/` - Source translation files (.pot, .po)
- `resources/i18n/` - Runtime language resources
- Translation managed via `scripts/run_gettext.sh` / `scripts/run_gettext.bat`

### Platform-Specific Code
- `src/libslic3r/Platform.cpp` - Platform abstractions and utilities
- `src/libslic3r/MacUtils.mm` - macOS-specific utilities (Objective-C++)
- Windows-specific build scripts and configurations
- Linux distribution support scripts in `scripts/linux.d/`

### Build and Development Tools
- `cmake/modules/` - Custom CMake find modules and utilities
- `scripts/` - Python utilities for profile generation and validation  
- `tools/` - Windows build tools (gettext utilities)
- `deps/` - External dependency build configurations

## Development Workflow

### Code Style and Standards
- **C++17 standard** with selective C++20 features
- **Naming conventions**: PascalCase for classes, snake_case for functions/variables
- **Header guards**: Use `#pragma once` 
- **Memory management**: Prefer smart pointers, RAII patterns
- **Thread safety**: Use TBB for parallelization, be mindful of shared state

### Common Development Tasks

#### Adding New Print Settings
1. Define setting in `PrintConfig.cpp` with proper bounds and defaults
2. Add UI controls in appropriate GUI components  
3. Update serialization in config save/load
4. Add tooltips and help text for user guidance
5. Test with different printer profiles

#### Modifying Slicing Algorithms  
1. Core algorithms live in `libslic3r/` subdirectories
2. Performance-critical code should be profiled and optimized
3. Consider multi-threading implications (TBB integration)
4. Validate changes don't break existing profiles
5. Add regression tests where appropriate

#### GUI Development
1. GUI code resides in `src/slic3r/GUI/` (not visible in current tree)
2. Use existing wxWidgets patterns and custom controls
3. Support both light and dark themes
4. Consider DPI scaling on high-resolution displays
5. Maintain cross-platform compatibility

#### Adding Printer Support
1. Create JSON profile in `resources/profiles/[manufacturer].json`
2. Add printer-specific start/end G-code templates
3. Configure build volume, capabilities, and material compatibility
4. Test thoroughly with actual hardware when possible
5. Follow existing profile structure and naming conventions

### Dependencies and Build System
- **CMake-based** with separate dependency building phase
- **Dependencies** built once in `deps/build/`, then linked to main application  
- **Cross-platform** considerations important for all changes
- **Resource files** embedded at build time, platform-specific handling

### Performance Considerations
- **Slicing algorithms** are CPU-intensive, profile before optimizing
- **Memory usage** can be substantial with complex models
- **Multi-threading** extensively used via TBB
- **File I/O** optimized for large 3MF files with embedded textures
- **Real-time preview** requires efficient mesh processing

## Important Development Notes

### Codebase Navigation
- Use search tools extensively - codebase has 500k+ lines
- Key entry points: `src/OrcaSlicer.cpp` for application startup
- Core slicing: `libslic3r/Print.cpp` orchestrates the slicing pipeline
- Configuration: `PrintConfig.cpp` defines all print/printer/material settings

### Compatibility and Stability
- **Backward compatibility** maintained for project files and profiles
- **Cross-platform** support essential (Windows/macOS/Linux)  
- **File format** changes require careful version handling
- **Profile migrations** needed when settings change significantly

### Quality and Testing
- **Regression testing** important due to algorithm complexity
- **Performance benchmarks** help catch performance regressions
- **Memory leak** detection important for long-running GUI application
- **Cross-platform** testing required before releases
