#!/usr/bin/env python3
"""Exercise the real `check` and `graft` step scripts from helio-upstream-sync.yml
against synthetic repositories that reproduce each false-skip scenario.

The step bodies are extracted from the workflow, so this tests the shipped code
rather than a transcription of it.
"""
import json, os, re, shutil, subprocess, sys, tempfile
import yaml

WF = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                  "..", "..", ".github", "workflows", "helio-upstream-sync.yml")
# Up to the FIRST `}}`, not `[^}]+?` — a character class excluding `}` cannot
# match any expression that contains one (`${{ format('{0}', x) }}`), which
# would let such an expression survive extraction as literal shell text
# instead of raising below. The non-greedy stop still truncates at a `}}`
# inside a string literal, but a truncated key fails the MAP lookup and
# RAISES, which is the safe direction: the guard fires rather than sleeps.
EXPR = re.compile(r"\$\{\{\s*(.*?)\s*\}\}", re.DOTALL)

# The `check` and `graft` steps take their inputs through `env:` (upstream tag
# names must not be interpolated into shell source), so the harness supplies the
# same variable names directly and no expression substitution is needed. Any
# expression left in a body is a mapping the harness does not know about, and is
# raised rather than silently passed through as literal text.
# The `check` and `graft` steps need no entries (see above). The `target` step
# does: its only expression is the sync mode, which the harness supplies as an
# ordinary environment variable so the real selection logic runs unmodified.
MAP: dict[str, str] = {"steps.mode.outputs.sync_mode": "SYNC_MODE_IN"}


def _sub_exprs(name, body):
    """Replace every `${{ }}` expression via MAP; raise on any unmapped one."""
    def sub(m):
        key = m.group(1)
        if key in MAP:
            return "${%s}" % MAP[key]
        raise SystemExit("unmapped expression in %r: %s" % (name, key))
    return EXPR.sub(sub, body)


def step_body(name):
    """Return (script, literal_env) for a step.

    literal_env is the step's own `env:` entries that are plain values rather
    than `${{ }}` expressions — MAX_WALK is one. Reading them from the workflow
    instead of hardcoding them here is what makes the harness catch their
    removal: the graft step's rejection warning interpolates $MAX_WALK under
    `set -u`, so dropping it from the workflow env aborts the step, and the
    scenarios then fail on the step status rather than passing anyway.
    """
    wf = yaml.safe_load(open(WF))
    for s in wf["jobs"]["sync"]["steps"]:
        if s.get("name") == name:
            body = s["run"]
            literal = {k: str(v) for k, v in (s.get("env") or {}).items()
                       if not EXPR.search(str(v))}
            # no-op once every input arrives via env
            return _sub_exprs(name, body), literal
    raise SystemExit("step not found: " + name)


CHECK, CHECK_ENV = step_body("Check if already synced")
GRAFT, GRAFT_ENV = step_body("Establish correct merge base (ephemeral graft)")
TARGET, TARGET_ENV = step_body("Resolve sync target")


CONTENT_SH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "upstream_content.sh")


def install_content_script(repo):
    """Put the real upstream_content.sh where the step bodies expect it.

    The steps resolve it through $GITHUB_WORKSPACE, so the synthetic repo needs
    a copy at the same relative path. Copied rather than reimplemented — the
    point of this harness is to run the shipped code.
    """
    dest = os.path.join(repo, "scripts", "helio")
    os.makedirs(dest, exist_ok=True)
    for name in ("upstream_content.sh", "sync_completion.sh"):
        src = os.path.join(os.path.dirname(CONTENT_SH), name)
        shutil.copy2(src, os.path.join(dest, name))
        os.chmod(os.path.join(dest, name), 0o755)


def sh(cmd, cwd, env=None, check=True):
    e = dict(os.environ)
    # Hermetic by construction: the step bodies invoke sync_completion.sh,
    # which consults GITHUB_REPOSITORY and (through `gh`) GH_TOKEN /
    # GITHUB_TOKEN / GH_REPO. An ambient token plus repo identity — act, a dev
    # shell, a future workflow edit — would let LIVE GitHub API state flip a
    # scenario's verdict. Scenarios that test the completion signal supply
    # HELIO_PR_FIXTURE explicitly through `env`, which is applied after this.
    for var in ("GH_TOKEN", "GITHUB_TOKEN", "GITHUB_REPOSITORY", "GH_REPO"):
        e.pop(var, None)
    e.update(env or {})
    # Match the shell GitHub Actions uses for `run:` bodies:
    # `bash --noprofile --norc -e -o pipefail`. The `check` step body has no
    # `set -e` of its own — only `graft` does — so running it under a plain
    # `bash -c` gives the harness WEAKER error semantics than production. A
    # command that fails mid-body aborts the step on Actions and would have
    # carried on here, so a scenario could pass locally and behave differently
    # in CI. That is the exact class of defect this file exists to catch.
    p = subprocess.run(["bash", "--noprofile", "--norc", "-e", "-o", "pipefail",
                        "-c", cmd], cwd=cwd, env=e,
                       capture_output=True, text=True)
    if check and p.returncode != 0:
        print(p.stdout, p.stderr)
        raise SystemExit("command failed: " + cmd)
    return p


def git(repo, *args):
    return sh("git " + " ".join(args), repo).stdout.strip()


def build(tmp, *, version, retag=False, bump_ahead=False, tag_at_target=False,
          new_release=False, no_tag=False, fork_at=None, tag_at=None,
          chain=None, target_tag=None, bootstrap_tag=True):
    """Fork repo whose profile tree holds v2.4.2 via a SQUASHED commit.

    `chain` selects an alternative upstream shape for the round-5 findings. Both
    need four releases so that a release the records name sits ABOVE a release
    whose content the fork lacks — that gap is what neither guard could see.

    chain="thin" — the top release's whole delta is the version string:

        v2.4.0  core.c            <- what the fork's tree really holds
        v2.4.1  + src/mid.c       <- the content that must not be dropped
        v2.4.2  version.inc only  <- the thin release version.inc names
        v2.4.3  + src/newfile.c   <- the sync target

    Delta-only validation passes v2.4.2 because the only thing it checks is a
    version bump the fork already carries for an unrelated reason.

    chain="stale" — same gap, reached through the tracking tag instead. Upstream
    never rewrites version.inc, so the fork's copy matches at every release and
    cannot conflict; that keeps the merge clean and lets the dropped content show
    up as a missing file rather than being masked by a conflict. version.inc's
    own candidate IS rejected here, which is the point: the run then falls
    through to the tracking tag, which nothing validated.
    """
    up = os.path.join(tmp, "upstream")
    os.makedirs(up)
    sh("git init -q -b main && git config user.email a@b && git config user.name A", up)

    def commit(msg, files):
        for path, content in files.items():
            full = os.path.join(up, path)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            open(full, "w").write(content)
        sh("git add -A && git commit -q -m %r" % msg, up)
        return git(up, "rev-parse", "HEAD")

    def verinc(v):
        return 'set(SoftFever_VERSION "%s")\n' % v

    def cfg(state):
        # 20 lines with one contested region at line 10. `state` is upstream's
        # successive rewrite of that region; the fork's own edit lands on the
        # same line, so any window straddling one of upstream's rewrites is
        # undecidable (the three-way merge conflicts) without anything being
        # definitively missing.
        lines = ["line %d" % i for i in range(1, 21)]
        lines[9] = ("line 10 " + state).rstrip()
        return "\n".join(lines) + "\n"

    if chain == "thin":
        commit("2.4.0", {"version.inc": verinc("2.4.0"), "src/core.c": "int main(){}\n"})
        sh("git tag v2.4.0", up)
        commit("2.4.1", {"version.inc": verinc("2.4.1"),
                         "src/mid.c": "// content that only v2.4.1 introduced\n"})
        v241 = git(up, "rev-parse", "HEAD")
        sh("git tag v2.4.1", up)
        # Whole delta is the version string. This is what defeats delta-only
        # validation: the fork's version.inc already reads 2.4.2.
        commit("2.4.2", {"version.inc": verinc("2.4.2")})
        sh("git tag v2.4.2", up)
    elif chain == "hunks":
        # Codex round 6: upstream edits one hunk of a file, Helio independently
        # edits another hunk of the SAME file. Comparing changed path NAMES sees
        # the path on both sides and cancels it out, while upstream's hunk is
        # genuinely absent. Only looking inside the file can tell.
        wide = "\n".join("line %d" % i for i in range(1, 41)) + "\n"
        commit("2.4.0", {"version.inc": verinc("2.4.2"), "src/wide.c": wide})
        sh("git tag v2.4.0", up)
        # Upstream changes the TOP of the file.
        top = wide.replace("line 3\n", "line 3 CHANGED UPSTREAM\n")
        commit("2.4.1", {"src/wide.c": top})
        v241 = git(up, "rev-parse", "HEAD")
        sh("git tag v2.4.1", up)
        commit("2.4.2", {"src/core.c": "int main(){return 0;}\n"})
        sh("git tag v2.4.2", up)
    elif chain == "deep":
        # Nine releases, and the fork holds only the bottom one. Every candidate
        # is definitively missing content AND so is every one of the MAX_WALK=6
        # steps below it, so `first-held` returns nothing and the graft step
        # reaches its LAST branch — the "no validated older base" warning.
        #
        # Nothing else here reaches that branch, which is how `$MAX_WALK` came to
        # be interpolated into it while only ever being set inside
        # upstream_content.sh's own process: under `set -u` that aborts the step
        # instead of warning and carrying on.
        commit("2.4.0", {"version.inc": verinc("2.4.0"), "src/core.c": "int main(){}\n"})
        sh("git tag v2.4.0", up)
        v241 = git(up, "rev-parse", "HEAD")
        for n in range(1, 9):
            commit("2.4.%d" % n, {"version.inc": verinc("2.4.%d" % n),
                                  "src/only_in_24%d.c" % n: "// only v2.4.%d\n" % n})
            sh("git tag v2.4.%d" % n, up)
            if n == 1:
                v241 = git(up, "rev-parse", "HEAD")
    elif chain == "stale":
        # version.inc is written once and never touched again, so the fork's copy
        # agrees with upstream at every release and the merge cannot conflict on
        # it. Without that, a version.inc conflict masks the dropped file and the
        # scenario passes for the wrong reason.
        commit("2.4.0", {"version.inc": verinc("2.4.2"), "src/core.c": "int main(){}\n"})
        sh("git tag v2.4.0", up)
        # A non-ASCII path, because git octal-escapes those in `--raw` output
        # and this repo has accented filenames under resources/profiles.
        commit("2.4.1", {"src/mid.c": "// content that only v2.4.1 introduced\n",
                         "src/wéird nàme.json": "{}\n"})
        v241 = git(up, "rev-parse", "HEAD")
        sh("git tag v2.4.1", up)
        commit("2.4.2", {"src/core.c": "int main(){return 0;}\n"})
        sh("git tag v2.4.2", up)
    elif chain == "prefer_newer":
        # Round 9: the candidate-ORDER hole. Upstream rewrites the same cfg
        # region every CONTENT_DEPTH (=4) releases, so every window a strict
        # walk can ask about below v2.4.1 straddles one rewrite and `holds`
        # keeps answering unknown — the walk exhausts MAX_WALK instead of
        # finding a provably-held base. version.inc (written once, so it never
        # re-enters any window diff) self-names the target, which puts the
        # target's first parent in the candidate list; the tracking tag is
        # stale at v2.3.2. Evaluating the stale tag first sends its case-2
        # walk-down to v2.3.0 and the verification merge conflicts on content
        # already on the branch; evaluating the strictly newer target^1 first
        # picks it (nothing newer left to try). It carries the undecidable cfg
        # path, so since #155 the run stops on it instead of merging.
        commit("2.3.0", {"version.inc": verinc("2.4.2"),
                         "src/core.c": "int main(){}\n", "src/cfg.ini": cfg("")})
        sh("git tag v2.3.0", up)
        commit("2.3.1", {"src/cfg.ini": cfg("v1")})
        sh("git tag v2.3.1", up)
        for n in (2, 3, 4):
            commit("2.3.%d" % n, {"src/f%d.c" % n: "// f%d\n" % n})
            sh("git tag v2.3.%d" % n, up)
        commit("2.3.5", {"src/cfg.ini": cfg("v2")})
        sh("git tag v2.3.5", up)
        for n in (6, 7, 8):
            commit("2.3.%d" % n, {"src/f%d.c" % n: "// f%d\n" % n})
            sh("git tag v2.3.%d" % n, up)
        commit("2.3.9", {"src/cfg.ini": cfg("v3")})
        sh("git tag v2.3.9", up)
        commit("2.4.1", {"src/f10.c": "// f10\n"})
        v241 = git(up, "rev-parse", "HEAD")
        sh("git tag v2.4.1", up)
        commit("2.4.2", {"src/f11.c": "// f11\n"})
        sh("git tag v2.4.2", up)
    elif chain == "case3_strict":
        # Round 9: version.inc names v2.4.3, whose mid.c the fork never got
        # (case 3). Below it, v2.4.2 is base-ok but undecidable (the fork's
        # cfg edit overlaps v2.4.1's rewrite) while v2.4.0 is provably held.
        # The permissive walk stops at v2.4.2 — and if the fork's cfg edit in
        # fact replaced upstream's v2.4.1 content, that base silently drops
        # the rewrite from the sync. The strict walk lands on v2.4.0, where
        # the merge has to present it.
        commit("2.4.0", {"version.inc": verinc("2.4.3"),
                         "src/core.c": "int main(){}\n", "src/cfg.ini": cfg("")})
        sh("git tag v2.4.0", up)
        commit("2.4.1", {"src/cfg.ini": cfg("v1")})
        v241 = git(up, "rev-parse", "HEAD")
        sh("git tag v2.4.1", up)
        commit("2.4.2", {"src/f242.c": "// f242\n"})
        sh("git tag v2.4.2", up)
        commit("2.4.3", {"src/mid.c": "// content that only v2.4.3 introduced\n"})
        sh("git tag v2.4.3", up)
        commit("2.4.4", {"src/newfile.c": "// genuinely new upstream work\n"})
        sh("git tag v2.4.4", up)
    elif chain == "case3_fallback":
        # Round 9: same case-3 entry, but the rewrite ladder (see
        # prefer_newer) makes the strict walk below v2.4.0 exhaust MAX_WALK,
        # so the permissive fallback is the only base left — and it carries
        # the undecidable cfg path, so the run must stop (#155).
        commit("2.3.0", {"version.inc": verinc("2.4.0"),
                         "src/core.c": "int main(){}\n", "src/cfg.ini": cfg("")})
        sh("git tag v2.3.0", up)
        commit("2.3.1", {"src/cfg.ini": cfg("v1")})
        sh("git tag v2.3.1", up)
        for n in (2, 3, 4):
            commit("2.3.%d" % n, {"src/f%d.c" % n: "// f%d\n" % n})
            sh("git tag v2.3.%d" % n, up)
        commit("2.3.5", {"src/cfg.ini": cfg("v2")})
        sh("git tag v2.3.5", up)
        for n in (6, 7, 8):
            commit("2.3.%d" % n, {"src/f%d.c" % n: "// f%d\n" % n})
            sh("git tag v2.3.%d" % n, up)
        commit("2.3.9", {"src/cfg.ini": cfg("v3")})
        sh("git tag v2.3.9", up)
        commit("2.4.0", {"src/mid.c": "// content that only v2.4.0 introduced\n"})
        v241 = git(up, "rev-parse", "HEAD")
        sh("git tag v2.4.0", up)
        commit("2.4.1", {"src/newfile.c": "// genuinely new upstream work\n"})
        sh("git tag v2.4.1", up)
    elif chain == "sibling":
        # #158: upstream's real topology. Each release/x.y is cut from main
        # (rel-x.y here: the fork's own branch is `release`, which a
        # `release/...` ref would block), so
        # v2.4.2 and v2.5.0 are SIBLINGS — `--is-ancestor v2.4.2 v2.5.0` is
        # false and their natural merge base is the old main commit A. The
        # release-only fix to x.c and main's rewrite of the same line make that
        # visible: merging against A conflicts on x.c (the 3901-file shape of a
        # tip-only graft), merging against v2.4.2 applies main's rewrite cleanly.
        # version.inc is written once on the 2.4 line (see chain="stale") so it
        # never makes a 2.4.x candidate undecidable; v2.5.0 moves it.
        commit("2.4.0", {"version.inc": verinc("2.4.2"), "src/core.c": "int main(){}\n",
                         "src/x.c": "shared\n"})
        sh("git tag v2.4.0", up)
        a = git(up, "rev-parse", "HEAD")
        sh("git checkout -q -b rel-2.4", up)
        commit("2.4.1", {"src/mid.c": "// fix also cherry-picked to main\n"})
        v241 = git(up, "rev-parse", "HEAD")
        sh("git tag v2.4.1", up)
        commit("2.4.2", {"src/x.c": "release fix\n"})
        sh("git tag v2.4.2", up)
        sh("git checkout -q main", up)
        assert git(up, "rev-parse", "HEAD") == a
        commit("main work", {"src/mid.c": "// fix also cherry-picked to main\n",
                             "src/x.c": "main rewrite\n"})
        commit("2.5.0", {"version.inc": verinc("2.5.0"),
                         "src/new25.c": "// only on the 2.5 line\n"})
        sh("git checkout -q -b rel-2.5 && git tag v2.5.0", up)
    else:
        commit("base", {"version.inc": verinc("2.4.1"), "src/core.c": "int main(){}\n"})
        v241 = git(up, "rev-parse", "HEAD")
        sh("git tag v2.4.1", up)

        commit("2.4.2", {"version.inc": verinc("2.4.2"),
                         "src/core.c": "int main(){return 0;}\n",
                         "src/mid.c": "// content that only v2.4.2 introduced\n"})
        sh("git tag v2.4.2", up)

    # The fork: upstream content + a Helio delta, collapsed into ONE commit with
    # no upstream ancestry (what squash-merging a sync PR leaves behind).
    fork = os.path.join(tmp, "fork")
    sh("git clone -q %s %s" % (up, fork), tmp)
    sh("git config user.email a@b && git config user.name A", fork)
    # Check out the release the fork's content is based on FIRST, then make the
    # branch parentless. `--orphan` keeps the index and worktree, so this yields
    # a root commit holding exactly that release's tree plus the Helio delta.
    # (Clearing the index and read-tree'ing afterwards does not work: files from
    # the previous checkout survive as untracked and get committed anyway, which
    # silently made an earlier version of this fixture test nothing.)
    sh("git checkout -q -f %s" % (fork_at or "HEAD"), fork)
    sh("git checkout -q --orphan release", fork)
    open(os.path.join(fork, "helio.c"), "w").write("// helio thermal_index\n")
    if chain == "hunks":
        # Helio edits the BOTTOM of the same file, from the v2.4.0 content.
        wide_path = os.path.join(fork, "src", "wide.c")
        body = open(wide_path).read()
        open(wide_path, "w").write(body.replace("line 38\n", "line 38 helio thermal_index\n"))
    if chain in ("prefer_newer", "case3_strict", "case3_fallback"):
        # Helio rewrites the contested cfg region on top of whatever state the
        # fork's base release carries. Indistinguishable from never having
        # received upstream's rewrite of the same line — that is the point.
        cfg_path = os.path.join(fork, "src", "cfg.ini")
        body = open(cfg_path).read()
        open(cfg_path, "w").write(
            re.sub(r"^line 10.*$", "line 10 helio", body, flags=re.M))
    open(os.path.join(fork, "version.inc"), "w").write(verinc(version))
    sh("git add -A && git commit -q -m 'Upstream sync: v2.4.2 (squashed)'", fork)

    if retag:
        # Upstream force-retags v2.4.2 onto a NEW commit with new content.
        commit("retagged 2.4.2", {"version.inc": verinc("2.4.2"),
                                  "src/newfeature.c": "// added after retag\n"})
        sh("git tag -f v2.4.2", up)
    if bump_ahead or new_release:
        files = {"src/newfile.c": "// genuinely new upstream work\n"}
        if chain != "stale":  # see the chain="stale" note: version.inc stays put
            files["version.inc"] = verinc("2.4.3")
        commit("2.4.3", files)
        sh("git tag v2.4.3", up)

    if bootstrap_tag:
        # The check step's bootstrap baseline. Upstream carries it, so in
        # production it resolves; a fixture without it reaches a path production
        # cannot, and since #173 an unresolvable baseline aborts the check step.
        # Parentless on purpose: the check step only resolves it, and keeping it
        # off the release history leaves every base_below walk here unchanged.
        sh("git tag v2.3.2-rc2 $(git commit-tree -m bootstrap $(git mktree </dev/null))", up)

    install_content_script(fork)
    # refs/upstream-tags/ as well as refs/tags/, because that is what the real
    # workflow's fetch step leaves behind and the step bodies under test
    # ENUMERATE `v*` from the namespace (#170). Mirroring only refs/tags here
    # would leave the namespace empty, and the extracted `check` step would
    # quietly exercise its "no v* tag at the tracking commit" fallback in every
    # scenario — passing while testing a path production never takes.
    sh("git fetch -q origin '+refs/heads/*:refs/remotes/origin/*' '+refs/tags/*:refs/tags/*' '+refs/tags/*:refs/upstream-tags/*' --force", fork)

    target = target_tag or ("v2.4.3" if (bump_ahead or new_release) else "v2.4.2")
    sync_sha = git(fork, "rev-list", "-n1", target)
    if no_tag:
        sh("git tag -d helio-last-synced 2>/dev/null || true", fork)
    else:
        at = sync_sha if tag_at_target else (tag_at or v241)
        sh("git tag -f helio-last-synced %s" % at, fork)
    return fork, target, sync_sha


def run_check(fork, target, sync_sha, extra_env=None):
    outfile = os.path.join(fork, "..", "ghout")
    open(outfile, "w").close()
    env = {
        "SYNC_SHA": sync_sha, "SYNC_LABEL": target,
        "TRACKING_TAG": "helio-last-synced", "SYNC_REF": target,
        "GITHUB_OUTPUT": outfile, "GITHUB_STEP_SUMMARY": outfile + ".sum",
        "GITHUB_WORKSPACE": fork,
        # Inputs to the completion signal. Supplied unconditionally because the
        # step runs under `set -u` — omitting them would abort the step rather
        # than exercise the guard. With no HELIO_PR_FIXTURE and no `gh` on the
        # box, sync_completion.sh reports "cannot tell" and the step falls
        # through to its existing behaviour, which is what every pre-existing
        # scenario here expects.
        "RELEASE_BRANCH": "orca-latest-parity-bambu",
        "BRANCH_NAME": "helio-release-candidate-%s" % target,
    }
    env.update(CHECK_ENV)
    if extra_env:
        env.update(extra_env)
    p = sh(CHECK, fork, env, check=False)
    out = dict(l.split("=", 1) for l in open(outfile).read().splitlines() if "=" in l)
    return p, out


def run_graft_and_merge(fork, target, sync_sha):
    outfile = os.path.join(fork, "..", "ghout2")
    open(outfile, "w").close()
    env = {
        "SYNC_SHA": sync_sha, "SYNC_LABEL": target,
        "TRACKING_TAG": "helio-last-synced", "SYNC_REF": target,
        "GITHUB_OUTPUT": outfile,
        "GITHUB_WORKSPACE": fork,
    }
    env.update(GRAFT_ENV)
    p = sh(GRAFT, fork, env, check=False)
    gout = dict(l.split("=", 1) for l in open(outfile).read().splitlines() if "=" in l)
    pre_merge = git(fork, "rev-parse", "HEAD")
    if gout.get("undecidable") == "true":
        # #155: the step stopped the run; on Actions nothing after it merges.
        return p, gout, "stopped", None
    m = sh("git merge %s --no-edit" % target, fork, check=False)
    status = "clean" if m.returncode == 0 else "conflict"
    # Mirrors the workflow's "Remove ephemeral graft" step: the tip graft, and
    # the target graft a cross-family base needs (#158). Either may be absent.
    if gout.get("grafted") == "true":
        for c in (gout.get("graft_commit"), gout.get("graft_target")):
            if c:
                sh("git replace -d %s || true" % c, fork, check=False)
    noop = None
    if status == "clean":
        noop = git(fork, "rev-parse", "HEAD^{tree}") == git(fork, "rev-parse", pre_merge + "^{tree}")
    return p, gout, status, noop


def scenario(name, expect_skip, expect_noop, expect_file=None,
             no_silent_drop=False, expect_text=None, expect_file_extra=None,
             expect_graft_warning=None, expect_base_tag=None, expect_stop=None,
             **kw):
    """no_silent_drop: pass if the merge conflicts (safe — a human resolves it)
    OR completes cleanly with every expected file present. Fail only on the
    dangerous combination: a clean merge that quietly omits upstream content."""
    wanted = [expect_file] if isinstance(expect_file, str) else (expect_file or [])
    wanted = wanted + (expect_file_extra or [])
    tmp = tempfile.mkdtemp()
    try:
        fork, target, sync_sha = build(tmp, **kw)
        cp, out = run_check(fork, target, sync_sha)
        ok_files = True
        ok_steps = cp.returncode == 0
        skip = out.get("skip") == "true"
        results = ["check.skip=%s (exit %d)" % (skip, cp.returncode)]
        if not ok_steps:
            results.append("check STEP FAILED -> Actions would stop here")
            FAILURES.append(name + " / check step exit %d" % cp.returncode)
        gp = None
        noop = None
        if not skip:
            gp, gout, status, noop = run_graft_and_merge(fork, target, sync_sha)
            if expect_stop:
                # #155: the only base left carries undecidable paths, so the run
                # must stop before grafting or merging, naming base and paths.
                stop_tag, stop_paths = expect_stop
                want_base = git(fork, "rev-list", "-n1", stop_tag)
                listed = os.path.join(fork, "sync-undecidable.txt")
                listed = open(listed).read().split() if os.path.exists(listed) else []
                replaced = git(fork, "for-each-ref", "refs/replace/")
                checks = {
                    "graft step failed": gp.returncode != 0,
                    "no merge": status == "stopped",
                    "base==" + stop_tag: gout.get("undecidable_base") == want_base,
                    "no graft": gout.get("grafted") is None and not replaced,
                    "paths listed": all(x in listed for x in stop_paths),
                }
                ok = ok_steps and all(checks.values())
                print(("  PASS  " if ok else "  FAIL  ") + name)
                print("        " + " | ".join(results + ["%s=%s" % kv for kv in checks.items()]))
                if not ok:
                    FAILURES.append(name + " / did not stop on undecidable base")
                    print(gp.stdout[-1500:])
                    print(gp.stderr[-1500:])
                return ok
            # A nonzero graft step is a FAILED RUN on Actions: the job stops and
            # never reaches the merge. Ignoring it here let an aborted graft be
            # followed by an ungrafted merge whose conflict was then scored as
            # "conflict -> safe" and printed as a PASS, so a scenario could go
            # green for a step that never ran.
            if gp.returncode != 0:
                ok_steps = False
                results.append("graft STEP FAILED (exit %d) -> Actions would stop here" % gp.returncode)
                FAILURES.append(name + " / graft step exit %d" % gp.returncode)
            if gout.get("prev_upstream"):
                results.append("base=%s" % gout["prev_upstream"][:8])
            results.append("grafted=%s" % gout.get("grafted"))
            results.append("merge=%s" % status)
            results.append("noop=%s" % noop)
            # WHICH base was grafted, not merely that one was. The round-9
            # findings are precisely about the loop choosing a wrong-but-
            # functional base, which every outcome-only assertion here forgives
            # when the merge happens to succeed anyway.
            if expect_base_tag:
                want_base = git(fork, "rev-list", "-n1", expect_base_tag)
                got_base = gout.get("prev_upstream", "")
                results.append("base==%s=%s" % (expect_base_tag, got_base == want_base))
                if got_base != want_base:
                    ok_files = False
                    FAILURES.append(name + " / base != " + expect_base_tag)
            # Asserting the WARNING TEXT, not just that the step survived.
            # Without it this scenario passes for any route through the loop,
            # including one that never reaches the branch it exists to cover.
            if expect_graft_warning:
                blob = gp.stdout + gp.stderr
                needles = ([expect_graft_warning]
                           if isinstance(expect_graft_warning, str)
                           else expect_graft_warning)
                for needle in needles:
                    got = needle in blob
                    results.append("graft warns %r=%s" % (needle, got))
                    if not got:
                        results.append("MISSING -> did not reach the intended branch")
                        ok_files = False
                        FAILURES.append(name + " / graft warning")
            # ok_steps guards this: a conflict is only "safe" when it is the
            # conflict Actions would actually have reached.
            if ok_steps and ok_files and no_silent_drop and status == "conflict":
                results.append("conflict -> safe (human resolves, nothing claimed)")
                print("  PASS  " + name)
                print("        " + " | ".join(results))
                return True
            if expect_text:
                path, needle = expect_text
                body = ""
                full = os.path.join(fork, path)
                if os.path.exists(full):
                    body = open(full).read()
                got = needle in body
                results.append("%s contains %r=%s" % (path, needle, got))
                if not got:
                    results.append("MISSING -> upstream hunk silently dropped")
                    ok_files = False
                    FAILURES.append(name + " / " + path)
            for want in wanted:
                present = os.path.exists(os.path.join(fork, want))
                results.append("%s present=%s" % (want, present))
                if not present:
                    results.append("MISSING -> content silently dropped")
                    ok_files = False
                    FAILURES.append(name + " / " + want)
        ok = (skip == expect_skip) and (noop == expect_noop) and ok_files and ok_steps
        print(("  PASS  " if ok else "  FAIL  ") + name)
        print("        " + " | ".join(results))
        if not ok:
            print("        expected skip=%s noop=%s" % (expect_skip, expect_noop))
            print(cp.stdout[-1500:])
            # The graft step's output, not just the check step's: when a
            # scenario fails at the graft stage, printing only `check` shows the
            # step that worked.
            if gp is not None:
                print(gp.stdout[-1500:])
                print(gp.stderr[-1500:])
        return ok
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


FAILURES: list[str] = []


def expr_guard_selftest():
    """The unmapped-expression guard must FIRE on expressions containing '}'.

    With the old `[^}]+?` pattern, `${{ format('{0}', x) }}` matched nothing
    and survived extraction as literal shell text — the guard slept on exactly
    the expressions it existed to catch.
    """
    label = "harness: expression containing '}' raises unmapped-expression"
    try:
        _sub_exprs("selftest", "echo ${{ format('{0}', steps.x.outputs.y) }}")
    except SystemExit:
        print("  PASS  " + label)
        return True
    print("  FAIL  " + label + " (passed through as literal text)")
    FAILURES.append(label)
    return False


WATCH_WF = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "..", "..", ".github", "workflows",
                        "helio-upstream-watch.yml")


def prerelease_re_drift():
    """upstream_content.sh's PRERELEASE_RE, the sync workflow's target-selection
    grep and the watch workflow's stable-tag grep must all be byte-identical.

    Their agreement is load-bearing with no shared source. The sync target is
    chosen by the sync workflow's grep, and base_below walks releases using
    PRERELEASE_RE: if those two drift, a tag one of them counts and the other
    skips puts the walk one release off — the window stops spanning the
    release that was actually skipped, and the depth guarantee is silently
    worth nothing.

    The watch workflow is the third site, added with #170. Its value is what
    the weekly digest labels "**sync target**", so if it drifts from the sync's
    own grep the digest promises a target the sync will not take. That is worse
    than both being wrong together, which was the state before: the digest at
    least reported the truth about what the sync would do.
    """
    label = ("harness: PRERELEASE_RE matches the sync AND watch workflow greps")
    m = re.search(r"^PRERELEASE_RE='([^']+)'", open(CONTENT_SH).read(), re.M)
    grep = ("grep -Evi -- '%s'" % m.group(1)) if m else None
    sites = {} if not m else {
        "helio-upstream-sync.yml": grep in open(WF).read(),
        "helio-upstream-watch.yml": grep in open(WATCH_WF).read(),
    }
    ok = bool(m) and all(sites.values())
    print(("  PASS  " if ok else "  FAIL  ") + label)
    if not ok:
        missing = [k for k, v in sites.items() if not v] or ["(PRERELEASE_RE not found)"]
        print("        the prerelease exclusion has drifted: %s does not carry"
              " upstream_content.sh's PRERELEASE_RE. All three are one"
              " invariant — change them together" % ", ".join(missing))
        FAILURES.append(label)
    return ok


def prerelease_re_behaviour():
    """And it must actually classify upstream's real tag shapes correctly.

    Byte-identity alone only proves the three sites agree; it does not stop
    them agreeing on a wrong answer, which is exactly what #170 was — all
    three required a literal `-` before the suffix, so upstream's underscore
    prereleases (v1.4.0_beta1/_beta2/_beta3, all real) were classified as
    STABLE and an underscore prerelease that was the newest tag would have
    been merged into the release branch as a sync target.

    The stable cases are here because widening the separator class is the kind
    of change that is easy to widen too far: upstream's legacy names
    (v1.1.0.14-sf, v1.0.10.05) must stay stable.
    """
    m = re.search(r"^PRERELEASE_RE='([^']+)'", open(CONTENT_SH).read(), re.M)
    if not m:
        return False
    # Through grep, not Python's re: the shipped sites are greps, and ERE and
    # Python disagree in ways that would let this pass on a pattern grep reads
    # differently.
    prerelease = ["v2.6.0_beta1", "v1.4.0_beta1", "v1.4.0_beta3",
                  "v2.5.0-alpha", "v2.3.2-rc2", "v2.4.2-rc1", "v2.5.0-rc.1",
                  "v2.6.0_RC2", "v2.6.0_dev", "v2.6.0_pre1"]
    stable = ["v2.5.1", "v2.4.2", "v1.1.0.14-sf", "v1.0.10.05", "v2.3.0.1",
              # `-sf-beta` IS a prerelease and is covered above by shape; these
              # are the stable legacy names that must not be swept up.
              "v1.3.3", "v2.10.0"]
    ok = True
    for tag, want_pre in [(t, True) for t in prerelease] + \
                         [(t, False) for t in stable]:
        hit = subprocess.run(["grep", "-Eqi", "--", m.group(1)],
                             input=tag, text=True).returncode == 0
        if hit != want_pre:
            ok = False
            print("  FAIL  harness: %s classified as %s" %
                  (tag, "prerelease" if hit else "stable"))
    label = "harness: PRERELEASE_RE classifies upstream's real tag shapes"
    print(("  PASS  " if ok else "  FAIL  ") + label)
    if not ok:
        FAILURES.append(label)
    return ok


print("Harness self-checks\n")
r = []
r.append(expr_guard_selftest())
r.append(prerelease_re_drift())
r.append(prerelease_re_behaviour())

print("\nScenarios (fork tree holds v2.4.2 via a squashed commit; tag stale at v2.4.1)\n")
# Was expect_skip=False/noop=True: the run merged, then discovered the merge
# changed nothing. The content test in `check` now answers the same question
# before merging, so the same invariant — NO PR for a release we already hold —
# is reached earlier and without depending on ancestry. The assertion is on the
# outcome, not on which guard produced it.
r.append(scenario(
    "#107: cron re-proposes v2.4.2, already merged -> no PR (content test, pre-merge)",
    expect_skip=True, expect_noop=None, version="2.4.2"))
r.append(scenario(
    "FALSE SKIP A: upstream force-retags v2.4.2 onto new content -> must NOT skip",
    expect_skip=False, expect_noop=False, expect_file="src/newfeature.c",
    version="2.4.2", retag=True))
r.append(scenario(
    "FALSE SKIP B: version.inc bumped to 2.4.3 before content landed -> must NOT skip",
    expect_skip=False, expect_noop=False, expect_file="src/newfile.c",
    version="2.4.3", bump_ahead=True))
r.append(scenario(
    "content-backed early exit: tracking tag already at the target -> skip",
    expect_skip=True, expect_noop=None, version="2.4.2", tag_at_target=True))
r.append(scenario(
    "positive control: genuinely new v2.4.3 -> merge brings it, PR proceeds",
    expect_skip=False, expect_noop=False, expect_file="src/newfile.c",
    version="2.4.2", new_release=True))

r.append(scenario(
    "REGRESSION CHECK: #107 shape but NO usable tracking tag -> must still open no PR",
    expect_skip=True, expect_noop=None, version="2.4.2", no_tag=True))

r.append(scenario(
    "hardest: force-retag AND no tracking tag -> parent-of-target base, content must arrive",
    expect_skip=False, expect_noop=False, expect_file="src/newfeature.c",
    version="2.4.2", retag=True, no_tag=True))
r.append(scenario(
    "hardest: version.inc bumped ahead AND no tracking tag -> content must arrive",
    expect_skip=False, expect_noop=False, expect_file="src/newfile.c",
    version="2.4.3", bump_ahead=True, no_tag=True))

r.append(scenario(
    "CODEX P1: tree at v2.4.1, version.inc claims v2.4.2, target v2.4.3 -> v2.4.2 content"
    " must NOT be dropped",
    expect_skip=False, expect_noop=False,
    expect_file=["src/mid.c", "src/newfile.c"],
    version="2.4.2", new_release=True, fork_at="v2.4.1", tag_at="v2.4.1",
    no_silent_drop=True))
r.append(scenario(
    "same, with NO tracking tag to fall back to",
    expect_skip=False, expect_noop=False,
    expect_file=["src/mid.c", "src/newfile.c"],
    version="2.4.2", new_release=True, fork_at="v2.4.1", no_tag=True,
    no_silent_drop=True))

# Round 5. Both findings are the same hole seen from two sides: a candidate was
# accepted on a claim about the tree rather than a check of it. Delta-only
# validation cannot see the gap when the gap is BELOW the delta being checked,
# and the tracking tag was not validated at all.
r.append(scenario(
    "CODEX P1 (a): version.inc names a thin release (version bump only) whose PARENT"
    " release we lack -> v2.4.1 content must NOT be dropped",
    expect_skip=False, expect_noop=False,
    expect_file=["src/mid.c", "src/newfile.c"],
    version="2.4.2", chain="thin", new_release=True,
    fork_at="v2.4.0", tag_at="v2.4.0", no_silent_drop=True))
r.append(scenario(
    "CODEX P1 (b): tracking tag advanced by an unmerged sync PR names v2.4.2 while"
    " the tree is at v2.4.0 -> v2.4.1 content must NOT be dropped",
    expect_skip=False, expect_noop=False,
    expect_file=["src/mid.c", "src/newfile.c"],
    expect_file_extra=["src/wéird nàme.json"],
    version="2.4.2", chain="stale", new_release=True,
    fork_at="v2.4.0", tag_at="v2.4.2", no_silent_drop=True))
r.append(scenario(
    "control for (a): same thin-release shape but the tree really does hold"
    " v2.4.2 -> normal sync, target content arrives",
    expect_skip=False, expect_noop=False, expect_file="src/newfile.c",
    version="2.4.2", chain="thin", new_release=True,
    fork_at="v2.4.2", tag_at="v2.4.2"))
r.append(scenario(
    "control for (b): same stale-tag shape but the tree really does hold v2.4.2"
    " -> normal sync, target content arrives",
    expect_skip=False, expect_noop=False, expect_file="src/newfile.c",
    version="2.4.2", chain="stale", new_release=True,
    fork_at="v2.4.2", tag_at="v2.4.2"))


# Round 6. Both are cases the previous round's fix could not see.
r.append(scenario(
    "CODEX P1: upstream edits one hunk, Helio edits another hunk of the SAME file"
    " -> the upstream hunk must not be treated as already applied",
    expect_skip=False, expect_noop=False, expect_file="src/core.c",
    version="2.4.2", chain="hunks", new_release=True,
    fork_at="v2.4.0", tag_at="v2.4.2", no_silent_drop=True,
    expect_text=("src/wide.c", "line 3 CHANGED UPSTREAM")))
r.append(scenario(
    "CODEX P1: a LEGACY tracking tag at the target, written by the old workflow"
    " for a PR that never merged -> must not skip the release for ever",
    expect_skip=False, expect_noop=False,
    expect_file=["src/mid.c", "src/newfile.c"],
    version="2.4.2", chain="stale", new_release=True,
    fork_at="v2.4.0", tag_at_target=True, no_silent_drop=True))

r.append(scenario(
    "CODEX P2: a resolved+squash-merged CONFLICT sync (branch holds the release"
    " WITH Helio edits on top) -> must be recognised as synced, not re-conflicted"
    " every week",
    expect_skip=True, expect_noop=None,
    version="2.4.2", chain="hunks", fork_at="v2.4.2", tag_at="v2.4.0"))


# ---------------------------------------------------------------------------
# Direct tests of upstream_content.sh. The scenarios above exercise it through
# the workflow, which cannot reach these cases: they are about the boundary
# between "missing", "held" and "cannot tell".
# ---------------------------------------------------------------------------
print("\nupstream_content.sh — the three-way boundary\n")


def content_repo(tmp, *, mode_only=False, overlap=False, prereleases=False,
                 mode_and_blob=False, mode_divergent=False, superset=False,
                 distant=False, coincidental=False, adjacent_repeat=False,
                 fork_local_copy=False):
    """Upstream + a squashed fork, shaped for one boundary case."""
    up = os.path.join(tmp, "up")
    os.makedirs(up)
    sh("git init -q -b main && git config user.email a@b && git config user.name A", up)

    # Read BEFORE opening for write. `open(p, "w").write(open(p).read()...)`
    # truncates the file while evaluating its own argument, so the nested read
    # returns "" and the fixture degenerates to an EMPTY file. That is not a
    # harmless slip: an empty `ours` conflicts against any base/theirs pair, so
    # the `overlap` cases below went on asserting `unknown` and passing while
    # testing nothing like an overlapping edit.
    def edit(repo, path, old_text, new_text):
        full = os.path.join(repo, path)
        text = open(full).read()
        assert old_text in text, "fixture: %r not in %s" % (old_text, path)
        open(full, "w").write(text.replace(old_text, new_text))

    def wr(path, content, mode=None):
        full = os.path.join(up, path)
        os.makedirs(os.path.dirname(full) or up, exist_ok=True)
        open(full, "w").write(content)
        if mode is not None:
            os.chmod(full, mode)

    wr("tool.sh", "#!/bin/sh\necho hi\n", 0o644)
    wr("cfg.ini", "\n".join("k%d=v%d" % (i, i) for i in range(1, 21)) + "\n")
    if superset:
        # The block upstream will insert INTO, blank-line separated so the
        # merge has a real anchor to misplace.
        wr("widget.hpp", "k1=v1\nk2=v2\nk3=v3\n\nk10=v10\nk11=v11\n")
    if fork_local_copy:
        # One `counter++;` in first(); second() has none yet.
        wr("calls2.c", "void first() {\n    prepare();\n    counter++;\n"
                       "    run();\n}\n\nvoid second() {\n    prepare();\n"
                       "    run();\n}\n")
    if adjacent_repeat:
        # One `counter++;` at the base. Upstream will add a SECOND, adjacent.
        wr("loop.c", "".join("line %d\n" % i for i in range(1, 10))
                     + "counter++;\n"
                     + "".join("line %d\n" % i for i in range(10, 20)))
    if coincidental:
        # `validate();` already present in first() and absent from second().
        wr("calls.c", "void first() {\n    prepare();\n    validate();\n"
                      "    run();\n}\n\n// a comment\nvoid second() {\n"
                      "    prepare();\n    run();\n}\n")
    sh("git add -A && git commit -q -m 2.4.0 && git tag v2.4.0", up)

    if prereleases:
        # Upstream tags several prereleases per release. base_below must not
        # count these as steps, or the walk stays inside one release family.
        for n, rc in enumerate(("v2.4.1-rc1", "v2.4.1-rc2"), start=1):
            wr("cfg.ini",
               "\n".join("k%d=v%d" % (i, i) for i in range(1, 21)) + "\nrc%d\n" % n)
            sh("git add -A && git commit -q -m %s && git tag %s" % (rc, rc), up)

    if mode_only or mode_and_blob or mode_divergent:
        # ONLY the mode changes upstream: identical blob on both sides. With
        # mode_and_blob the FORK then edits the blob independently (below), so
        # all three composite mode/blob values differ and the composite
        # comparison added for mode_only no longer catches it — the text merge
        # sees theirs == base, leaves our blob alone and answers `held`.
        os.chmod(os.path.join(up, "tool.sh"), 0o755)
        sh("git add -A && git commit -q -m 2.4.1 && git tag v2.4.1", up)
    elif overlap:
        # Upstream rewrites the SAME line Helio will rewrite.
        wr("cfg.ini", "\n".join("k%d=v%d" % (i, i) for i in range(1, 21)).replace(
            "k5=v5", "k5=upstream") + "\n")
        sh("git add -A && git commit -q -m 2.4.1 && git tag v2.4.1", up)
    elif superset:
        # Upstream inserts a block just after the blank line.
        wr("widget.hpp",
           "k1=v1\nk2=v2\nk3=v3\n\nu1=up1\nu2=up2\nu3=up3\n\nk10=v10\nk11=v11\n")
        sh("git add -A && git commit -q -m 2.4.1 && git tag v2.4.1", up)
    elif fork_local_copy:
        # Upstream adds a SECOND adjacent `counter++;` inside first().
        wr("calls2.c", "void first() {\n    prepare();\n    counter++;\n"
                       "    counter++;\n    run();\n}\n\nvoid second() {\n"
                       "    prepare();\n    run();\n}\n")
        sh("git add -A && git commit -q -m 2.4.1 && git tag v2.4.1", up)
    elif adjacent_repeat:
        # The second `counter++;` is REAL upstream content, not a duplicate.
        wr("loop.c", "".join("line %d\n" % i for i in range(1, 10))
                     + "counter++;\ncounter++;\n"
                     + "".join("line %d\n" % i for i in range(10, 20)))
        sh("git add -A && git commit -q -m 2.4.1 && git tag v2.4.1", up)
    elif coincidental:
        # Upstream adds that SAME line to second(). Nothing else changes.
        wr("calls.c", "void first() {\n    prepare();\n    validate();\n"
                      "    run();\n}\n\n// a comment\nvoid second() {\n"
                      "    prepare();\n    validate();\n    run();\n}\n")
        sh("git add -A && git commit -q -m 2.4.1 && git tag v2.4.1", up)
    elif distant:
        # Upstream INSERTS a line (no removal, so only the added-line check can
        # keep this `absent`); Helio edits a far-away line of the same file.
        wr("cfg.ini", ("\n".join("k%d=v%d" % (i, i) for i in range(1, 21)) + "\n")
           .replace("k10=v10\n", "k10=v10\nup=1\n"))
        sh("git add -A && git commit -q -m 2.4.1 && git tag v2.4.1", up)
    else:
        wr("new.c", "// new\n")
        sh("git add -A && git commit -q -m 2.4.1 && git tag v2.4.1", up)

    fork = os.path.join(tmp, "fork")
    sh("git clone -q %s %s" % (up, fork), tmp)
    sh("git config user.email a@b && git config user.name A", fork)
    sh("git checkout -q -f v2.4.0 && git checkout -q --orphan release", fork)
    if overlap:
        edit(fork, "cfg.ini", "k5=v5", "k5=helio")
    if superset:
        # Our tree holds EVERY line upstream added -- plus a Helio line sitting
        # immediately before upstream's insertion anchor, which is what makes
        # `git merge-file` misalign and duplicate rather than recognise it.
        open(os.path.join(fork, "widget.hpp"), "w").write(
            "k1=v1\nk2=v2\nk3=v3\nhelio=local\n\n"
            "u1=up1\nu2=up2\nu3=up3\n\nk10=v10\nk11=v11\n")
    if distant:
        # Helio edits k18; upstream's inserted `up=1` is genuinely NOT here.
        edit(fork, "cfg.ini", "k18=v18", "k18=helio")
    if fork_local_copy:
        # Helio independently adds `counter++;` to second(), far from
        # upstream's. Global totals now match at two copies each, while
        # upstream's adjacent one is still absent from first().
        edit(fork, "calls2.c", "void second() {\n    prepare();\n",
             "void second() {\n    prepare();\n    counter++;\n")
    if adjacent_repeat:
        # Helio edits a distant line, so all three blobs differ and the merge is
        # clean -- it appends upstream's second `counter++;` right beside ours.
        edit(fork, "loop.c", "line 18\n", "helio local change\n")
    if coincidental:
        # Helio edits only the distant comment, so all three blobs differ and
        # the merge is clean -- but second() never received `validate();`.
        edit(fork, "calls.c", "// a comment", "// a comment, edited by Helio")
    if mode_and_blob:
        # Helio edits the file's CONTENT while leaving the mode at 100644.
        tool = os.path.join(fork, "tool.sh")
        open(tool, "w").write("#!/bin/sh\necho helio\n")
        os.chmod(tool, 0o644)
    if mode_divergent:
        # Upstream sets 100755; Helio moves the SAME path to a THIRD mode by
        # replacing it with a symlink (120000). No side agrees with any other.
        tool = os.path.join(fork, "tool.sh")
        os.remove(tool)
        os.symlink("cfg.ini", tool)
    sh("git add -A && git commit -q -m squashed", fork)
    sh("git fetch -q origin '+refs/tags/*:refs/tags/*' '+refs/tags/*:refs/upstream-tags/*' --force", fork)
    install_content_script(fork)
    return fork, git(fork, "rev-list", "-n1", "v2.4.0")


def content(fork, *args):
    return sh("scripts/helio/upstream_content.sh " + " ".join(args), fork, check=False)


def boundary(label, *, kw, cmd, want_rc=None, want_out=None, want_empty=False,
             want_v240=False, want_not_v240=False):
    tmp = tempfile.mkdtemp()
    try:
        fork, v240 = content_repo(tmp, **kw)
        p = content(fork, *cmd)
        got = p.stdout.strip()
        ok = True
        detail = "rc=%d out=%r" % (p.returncode, got)
        if want_rc is not None and p.returncode != want_rc:
            ok = False
        if want_out is not None and want_out not in got:
            ok = False
        # `x in y` is vacuously true for the empty string, so "reports nothing"
        # needs its own assertion rather than want_out="".
        if want_empty and got != "":
            ok = False
        if want_v240:
            detail += " v2.4.0=%s" % v240[:8]
            if got != v240:
                ok = False
        # "stopped somewhere newer than v2.4.0" — the permissive counterpart to
        # want_v240, so the pair actually asserts the two forms DISAGREE rather
        # than both merely exiting 0.
        if want_not_v240:
            detail += " v2.4.0=%s" % v240[:8]
            if got == v240 or got == "":
                ok = False
        print(("  PASS  " if ok else "  FAIL  ") + label)
        print("        " + detail)
        if not ok:
            print("        wanted rc=%s out~=%r empty=%s v2.4.0=%s"
                  % (want_rc, want_out, want_empty, want_v240))
            FAILURES.append(label)
        return ok
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


b = []
# A mode-only change has identical blobs on both sides, so a blob-only
# comparison reports nothing missing and the executable bit is dropped for good.
b.append(boundary("mode-only change (100644 -> 100755) is reported missing",
                  kw=dict(mode_only=True), cmd=["missing", "v2.4.1"],
                  want_out="tool.sh"))
b.append(boundary("mode-only change means NOT already-synced",
                  kw=dict(mode_only=True), cmd=["holds", "v2.4.1"], want_rc=1))

# Overlapping edits: git merge-file conflicts, which cannot distinguish
# "we have it, with our edit on top" from "we never got it".
b.append(boundary("overlapping edit is `unknown`, not `missing`",
                  kw=dict(overlap=True), cmd=["unknown", "v2.4.1"],
                  want_out="cfg.ini"))
b.append(boundary("overlapping edit does NOT report missing",
                  kw=dict(overlap=True), cmd=["missing", "v2.4.1"], want_empty=True))
# The pair that was the bug: strict must refuse, permissive must allow.
b.append(boundary("`holds` REFUSES on unknown -> the sync is not skipped",
                  kw=dict(overlap=True), cmd=["holds", "v2.4.1"], want_rc=1))
b.append(boundary("`base-ok` ALLOWS on unknown -> the graft is not lost",
                  kw=dict(overlap=True), cmd=["base-ok", "v2.4.1"], want_rc=0))

# Prereleases must not count as steps in the ancestry walk.
# Two prereleases sit between v2.4.0 and v2.4.1. One step below v2.4.1 must be
# v2.4.0, not v2.4.1-rc2 -- otherwise a four-release window can stay inside one
# release family and the depth guarantee is worth nothing.
b.append(boundary("base_below skips prerelease tags and lands on v2.4.0",
                  kw=dict(prereleases=True), cmd=["base-below", "v2.4.1", "1"],
                  want_v240=True))

# Round 7, Codex P2. Upstream changes ONLY the mode while Helio independently
# edits the blob. All three composite values then differ, so the composite
# comparison added for the mode-only case does not fire, and the text merge --
# handed blob ids with the modes stripped -- sees theirs == base, leaves our
# blob alone and answers `held`. The executable bit is dropped for good and
# `holds` reports the release as already synced.
b.append(boundary("mode change + INDEPENDENT blob edit is reported missing",
                  kw=dict(mode_and_blob=True), cmd=["missing", "v2.4.1"],
                  want_out="tool.sh"))
b.append(boundary("mode change + independent blob edit means NOT already-synced",
                  kw=dict(mode_and_blob=True), cmd=["holds", "v2.4.1"], want_rc=1))

# Round 8, CodeRabbit. Upstream moves the mode one way and Helio moves the SAME
# path a different way (here, to a symlink). All three modes differ, so "we took
# upstream's change and then changed it again" and "we never got it and changed
# it ourselves" are indistinguishable -- the mode equivalent of an overlapping
# hunk. Falling through to the blobs answers `held`, because upstream's blob
# equals the base's; the mode must produce `unknown` instead.
b.append(boundary("upstream and Helio move the mode differently -> unknown",
                  kw=dict(mode_divergent=True), cmd=["unknown", "v2.4.1"],
                  want_out="tool.sh"))
b.append(boundary("divergent modes are NOT reported missing",
                  kw=dict(mode_divergent=True), cmd=["missing", "v2.4.1"],
                  want_empty=True))
b.append(boundary("divergent modes mean NOT already-synced (`holds` refuses)",
                  kw=dict(mode_divergent=True), cmd=["holds", "v2.4.1"], want_rc=1))
b.append(boundary("divergent modes still allow a graft base (`base-ok` tolerates)",
                  kw=dict(mode_divergent=True), cmd=["base-ok", "v2.4.1"], want_rc=0))

# Round 9, #152. Upstream inserts a block, and Helio has a line of its own
# immediately before upstream's insertion anchor. Our tree holds EVERY line of
# upstream's change, but `git merge-file` places the hunk by its position in the
# BASE, misaligns, and cleanly inserts the block a SECOND time. The merge result
# then differs from ours, which the old code read as `absent` -- the DEFINITIVE
# answer, which `base-ok` refuses outright, so a path in this shape disqualifies
# an otherwise-correct graft base. (This did not cause #150's 472 conflicts --
# the ancestry gate did, and it skipped this script altogether; see #158/#160.)
b.append(boundary("superset file (merge duplicates) is NOT reported missing",
                  kw=dict(superset=True), cmd=["missing", "v2.4.1"],
                  want_empty=True))
b.append(boundary("superset file is reported `unknown` instead",
                  kw=dict(superset=True), cmd=["unknown", "v2.4.1"],
                  want_out="widget.hpp"))
# The asymmetry is the whole point of answering `unknown` rather than `held`:
# permissive must now accept the candidate (this is #152's fix), while strict
# must still refuse, because duplication shows presence is POSSIBLE, not that it
# happened. A release must never be skipped on this evidence.
b.append(boundary("`base-ok` ALLOWS the superset candidate -> the graft is kept",
                  kw=dict(superset=True), cmd=["base-ok", "v2.4.1"], want_rc=0))
b.append(boundary("`holds` still REFUSES on a superset -> no release is skipped",
                  kw=dict(superset=True), cmd=["holds", "v2.4.1"], want_rc=1))

# The guard on the above being too broad. Upstream INSERTS a line and Helio
# edits the same file far away, so the merge is clean, adds lines, and removes
# nothing -- the one shape where only the "is every added line already ours?"
# test stands between a real absence and a false `unknown`. It must stay
# `missing`, or the fix for #152 would start dropping upstream work silently.
b.append(boundary("a genuine insertion we never received is still missing",
                  kw=dict(distant=True), cmd=["missing", "v2.4.1"],
                  want_out="cfg.ini"))
b.append(boundary("a genuine insertion is NOT downgraded to unknown",
                  kw=dict(distant=True), cmd=["unknown", "v2.4.1"],
                  want_empty=True))
b.append(boundary("a genuine insertion means NOT already-synced",
                  kw=dict(distant=True), cmd=["holds", "v2.4.1"], want_rc=1))
b.append(boundary("a genuine insertion also disqualifies the graft base",
                  kw=dict(distant=True), cmd=["base-ok", "v2.4.1"], want_rc=1))

# Round 10, Codex P1 on #154. The guard above tests a line upstream never sent
# at all. This tests the harder one: upstream inserts a line that ALREADY
# occurs elsewhere in the same file (`validate();`, present in first(), added
# to second()). A whole-file containment test calls that already-held and lets
# `base-ok` graft the candidate, after which a target retaining the insertion
# merges cleanly without re-adding it -- upstream work dropped silently, no
# conflict raised. Only the insertion's POSITION separates the two cases.
b.append(boundary("a coincidental line match elsewhere is still missing",
                  kw=dict(coincidental=True), cmd=["missing", "v2.4.1"],
                  want_out="calls.c"))
b.append(boundary("a coincidental line match is NOT downgraded to unknown",
                  kw=dict(coincidental=True), cmd=["unknown", "v2.4.1"],
                  want_empty=True))
b.append(boundary("a coincidental line match disqualifies the graft base",
                  kw=dict(coincidental=True), cmd=["base-ok", "v2.4.1"], want_rc=1))
b.append(boundary("a coincidental line match means NOT already-synced",
                  kw=dict(coincidental=True), cmd=["holds", "v2.4.1"], want_rc=1))

# Round 11, CodeRabbit on #154. The hardest shape, and the reason adjacency
# alone is not enough: upstream DELIBERATELY adds a second adjacent copy of a
# line we hold once. The merge appends it right beside ours, so the positional
# test is satisfied -- yet the new copy is real content we never received, and
# grafting this candidate loses it with no conflict raised. Only counting the
# copies in UPSTREAM's blob separates this from the #152 duplication:
# ours 1 : theirs 2 is a real addition, ours 1 : theirs 1 is a merge artefact.
b.append(boundary("upstream's 2nd adjacent copy is still missing",
                  kw=dict(adjacent_repeat=True), cmd=["missing", "v2.4.1"],
                  want_out="loop.c"))
b.append(boundary("upstream's 2nd adjacent copy is NOT downgraded to unknown",
                  kw=dict(adjacent_repeat=True), cmd=["unknown", "v2.4.1"],
                  want_empty=True))
b.append(boundary("upstream's 2nd adjacent copy disqualifies the graft base",
                  kw=dict(adjacent_repeat=True), cmd=["base-ok", "v2.4.1"], want_rc=1))
b.append(boundary("upstream's 2nd adjacent copy means NOT already-synced",
                  kw=dict(adjacent_repeat=True), cmd=["holds", "v2.4.1"], want_rc=1))

# Round 12, Codex P1 on #154 (third finding). The hardest of the set, and why
# a GLOBAL occurrence count is not enough either: upstream adds a second
# adjacent `counter++;` in first(), while OUR fork independently adds one to
# second(). Both blobs then hold two copies, so the totals match and the count
# guard passes, while upstream's adjacent copy is genuinely absent from our
# first(). Totals are not a local property; the run at the insertion site is.
b.append(boundary("a fork-local distant copy does not excuse the insertion",
                  kw=dict(fork_local_copy=True), cmd=["missing", "v2.4.1"],
                  want_out="calls2.c"))
b.append(boundary("fork-local distant copy is NOT downgraded to unknown",
                  kw=dict(fork_local_copy=True), cmd=["unknown", "v2.4.1"],
                  want_empty=True))
b.append(boundary("fork-local distant copy disqualifies the graft base",
                  kw=dict(fork_local_copy=True), cmd=["base-ok", "v2.4.1"], want_rc=1))
b.append(boundary("fork-local distant copy means NOT already-synced",
                  kw=dict(fork_local_copy=True), cmd=["holds", "v2.4.1"], want_rc=1))

# Round 7, Codex P1. `first-held ... strict` must walk PAST a candidate carrying
# undecidable paths, so the graft lands on a base where those paths are still in
# motion and the merge has to present them. The permissive form must still stop
# at the same candidate, because that is what keeps a graft from being lost
# entirely -- the two forms disagreeing here is the whole point.
b.append(boundary("`first-held strict` walks past an undecidable candidate to v2.4.0",
                  kw=dict(overlap=True), cmd=["first-held", "v2.4.1", "strict"],
                  want_v240=True))
b.append(boundary("`first-held` (permissive) still stops at the undecidable candidate",
                  kw=dict(overlap=True), cmd=["first-held", "v2.4.1"],
                  want_rc=0, want_not_v240=True))

r += b


def reinsert_boundary():
    """Drive `_reinsert_only` directly over its decision boundary.

    The repo-level cases above prove the duplication shape is reported
    `unknown` and a genuine insertion stays `missing`, but they exercise one
    input each. This is the function that decides it, and the safety of the
    whole #152 change rests on it never answering `unknown` for content we
    never received -- `base-ok` tolerates `unknown`, so a false one in a graft
    BASE drops upstream work without a conflict to notice. Codex found exactly
    that hole in the first version of this change (#154), which is why the test
    is positional and these cases pin the position, not just the line set.

    Sourced out of the shipped script rather than reimplemented, same as the
    rest of this harness.
    """
    # (label, ours, merged, theirs, want). `theirs` feeds the occurrence-count
    # test; where it is None the harness writes ours, which is the neutral
    # value for that test (upstream holds no more copies than we do), so the
    # case exercises adjacency alone.
    cases = [
        # The #152 shape: the merge re-inserts a block right beside its copy.
        ("block re-inserted beside its copy",      "a\nX\nY\nb\n",    "a\nX\nY\nX\nY\nb\n",     None, "unknown"),
        ("single line dup, adjacent",              "a\nX\nb\n",       "a\nX\nX\nb\n",            None, "unknown"),
        ("two separate adjacent dups",             "X\na\nY\n",       "X\nX\na\nY\nY\n",         None, "unknown"),
        # Codex P1: upstream inserts a line that already occurs ELSEWHERE.
        ("dup line far away (coincidental match)", "X\na\nb\n",       "X\na\nb\nX\n",            None, "absent"),
        ("genuinely new line",                     "a\nb\n",          "a\nb\nzz\n",              None, "absent"),
        ("one adjacent dup AND one new line",      "a\nX\nb\n",       "a\nX\nX\nb\nzz\n",        None, "absent"),
        ("a removal is a rewrite, not a dup",      "a\nb\n",          "a\n",                     None, "absent"),
        ("a changed line (a `c` command)",         "a\nb\n",          "a\nB\n",                  None, "absent"),
        ("empty ours, merge adds a line",          "",                "new\n",                   None, "absent"),
        ("identical files (no diff at all)",       "a\nb\n",          "a\nb\n",                   None, "absent"),
        ("blank line dup adjacent to a blank",     "a\n\nb\n",        "a\n\n\nb\n",               None, "unknown"),
        ("line starting with `-`, adjacent dup",   "a\n-x\nb\n",      "a\n-x\n-x\nb\n",           None, "unknown"),
        ("regex-special line, adjacent dup",       "a\n.*[b]\nc\n",   "a\n.*[b]\n.*[b]\nc\n",     None, "unknown"),
        # Boundaries: only ONE comparison window exists.
        ("dup block at the very start of the file", "X\nY\na\n",       "X\nY\nX\nY\na\n",       None, "unknown"),
        ("dup block at the very end of the file",   "a\nX\nY\n",       "a\nX\nY\nX\nY\n",       None, "unknown"),
        ("new line inserted at line 1",            "a\nb\n",          "zz\na\nb\n",            None, "absent"),
        # Several append hunks: EVERY one must pass, not just one.
        ("3 append hunks, all adjacent dups",       "A\nb\nB\nc\nC\n", "A\nA\nb\nB\nB\nc\nC\nC\n", None, "unknown"),
        ("3 append hunks, one of them not a dup",   "A\nb\nB\nc\nC\n", "A\nA\nb\nB\nB\nc\nC\nC\nzz\n", None, "absent"),
        ("diff contains a delete command",          "a\nb\nc\n",       "a\nc\n",               None, "absent"),
        # Content that LOOKS like a normal-diff command line; it arrives
        # prefixed with "> " and must be read as text, not as a range.
        ("added line that mimics a diff header",    "5a6\nq\n",        "5a6\n5a6\nq\n",         None, "unknown"),
        ("multi-line NaM,P range, adjacent",        "p\nX\nY\nZ\nq\n", "p\nX\nY\nZ\nX\nY\nZ\nq\n", None, "unknown"),

        # ---- the run-length test, which needs a real `theirs` -------------
        # CodeRabbit on #154: upstream deliberately adds a SECOND adjacent
        # copy. Adjacency is satisfied, so only upstream's own run length can
        # tell this from the #152 duplication. site run 2 : theirs run 2.
        ("upstream adds a 2nd adjacent copy",      "a\nX\nb\n",       "a\nX\nX\nb\n",            "a\nX\nX\nb\n", "absent"),
        # The #152 control for it: upstream holds a run of ONE and the merge
        # invented the second. site run 2 : theirs run 1 -> unknown.
        ("merge invented the 2nd copy",            "a\nX\nb\n",       "a\nX\nX\nb\n",            "a\nX\nb\n",    "unknown"),
        # Codex round 3 on #154, and the reason a GLOBAL count is not enough:
        # our fork independently holds the same block somewhere distant, so the
        # totals match (2 each) while upstream's adjacent copy is still absent.
        # Only the run at the insertion site distinguishes them.
        ("fork-local distant copy, totals equal",  "a\nX\nb\nX\n",    "a\nX\nX\nb\nX\n",         "a\nX\nX\nb\n", "absent"),
        # Control: same distant fork-local copy, but upstream holds a run of
        # one, so the adjacent second copy really is the merge's invention.
        ("distant fork copy, merge invented it",   "a\nX\nb\nX\n",    "a\nX\nX\nb\nX\n",         "a\nX\nb\n",    "unknown"),
        # Codex P2: AWK's bare `!=` compares two numeric strings NUMERICALLY,
        # so "01" and "1" test equal and a real insertion reads as a duplicate.
        ("numeric strings `01` beside `1`",        "a\n1\nb\n",       "a\n1\n01\nb\n",           "a\n1\n01\nb\n", "absent"),
        ("numeric strings, genuine duplication",   "a\n1\nb\n",       "a\n1\n1\nb\n",            "a\n1\nb\n",    "unknown"),

        # ---- run arithmetic -----------------------------------------------
        # A block whose own lines repeat, so the run walk steps through
        # ambiguous territory: [a,a] duplicated inside `a a a a`.
        ("internally-repeating block, theirs run 1", "p\na\na\nq\n",   "p\na\na\na\na\nq\n",    "p\na\na\nq\n",   "unknown"),
        ("internally-repeating block, theirs run 2", "p\na\na\nq\n",   "p\na\na\na\na\nq\n",    "p\na\na\na\na\nq\n", "absent"),
        # Two appended blocks of DIFFERENT lengths in one diff; each is
        # measured with its own length, and both must pass.
        ("two hunks of different lengths, both dups", "A\nb\nX\nY\nc\n", "A\nA\nb\nX\nY\nX\nY\nc\n", "A\nb\nX\nY\nc\n", "unknown"),
        ("two hunks of different lengths, one real",  "A\nb\nX\nY\nc\n", "A\nA\nb\nX\nY\nX\nY\nc\n", "A\nA\nb\nX\nY\nc\n", "absent"),
        # Stepping by `len` must not miss or invent a shifted run.
        ("shifted run of a 2-line block",          "a\nb\nz\n",       "a\nb\na\nb\nz\n",        "a\nb\nz\n",     "unknown"),
        ("shifted run that upstream already has",  "a\nb\nz\n",       "a\nb\na\nb\nz\n",        "a\nb\na\nb\nz\n", "absent"),
        # The longest run in theirs is taken from ANYWHERE, which can only make
        # the test refuse more often. Pinning that it errs toward `absent`.
        ("theirs holds a longer run elsewhere",    "p\nX\nq\n",       "p\nX\nX\nq\n",            "X\nX\nX\np\nX\nq\n", "absent"),
    ]
    fn = re.search(r"^_reinsert_only\(\) \{.*?^\}", open(CONTENT_SH).read(),
                   re.M | re.S)
    assert fn, "harness: _reinsert_only not found in upstream_content.sh"
    ok_all = True
    for label, ours, merged, theirs, want in cases:
        d = tempfile.mkdtemp()
        try:
            open(os.path.join(d, "ours"), "w").write(ours)
            open(os.path.join(d, "merged"), "w").write(merged)
            # `_change_state` always writes theirs; the harness must too, or the
            # count test reads an empty upstream blob and never fires.
            open(os.path.join(d, "theirs"), "w").write(
                ours if theirs is None else theirs)
            script = ("set -uo pipefail\n" + fn.group(0)
                      + '\nif _reinsert_only "$1"; then echo unknown;'
                        ' else echo absent; fi\n')
            got = subprocess.run(["bash", "-c", script, "bash", d],
                                 capture_output=True, text=True).stdout.strip()
        finally:
            shutil.rmtree(d, ignore_errors=True)
        full = "_reinsert_only: " + label
        if got == want:
            print("  PASS  " + full)
        else:
            ok_all = False
            print("  FAIL  " + full)
            print("        got %r, wanted %r" % (got, want))
            FAILURES.append(full)
    return ok_all


print("\nupstream_content.sh — the _reinsert_only decision boundary (#152)\n")
r.append(reinsert_boundary())


def classify_cache():
    """The classify cache must answer repeats and miss the moment any input
    changes.

    Poisoning the entry proves the second call really came from the cache
    (determinism alone cannot tell a cache from a recomputation); committing to
    the fork changes HEAD's tree, which is one of the three content ids in the
    key, so the poisoned entry must stop being consulted.
    """
    label = "classify cache: identical inputs reuse the answer, a changed tree recomputes"
    tmp = tempfile.mkdtemp()
    try:
        fork, _ = content_repo(tmp, overlap=True)
        cachedir = os.path.join(tmp, "cache")
        os.makedirs(cachedir)
        env = {"TMPDIR": cachedir}
        cmd = "scripts/helio/upstream_content.sh unknown v2.4.1"
        p1 = sh(cmd, fork, env, check=False)
        p2 = sh(cmd, fork, env, check=False)
        entries = os.listdir(cachedir)
        detail = ["deterministic=%s" % (p1.stdout == p2.stdout),
                  "entries=%d" % len(entries)]
        ok = p1.stdout == p2.stdout and "cfg.ini" in p1.stdout and bool(entries)
        for f in entries:
            open(os.path.join(cachedir, f), "w").write("unknown\tPOISONED\n")
        p3 = sh(cmd, fork, env, check=False)
        detail.append("consulted=%s" % ("POISONED" in p3.stdout))
        ok = ok and "POISONED" in p3.stdout
        open(os.path.join(fork, "unrelated.txt"), "w").write("x\n")
        sh("git add -A && git commit -q -m helio-edit", fork)
        p4 = sh(cmd, fork, env, check=False)
        recomputed = "POISONED" not in p4.stdout and "cfg.ini" in p4.stdout
        detail.append("recomputed=%s" % recomputed)
        ok = ok and recomputed
        print(("  PASS  " if ok else "  FAIL  ") + label)
        print("        " + " | ".join(detail))
        if not ok:
            FAILURES.append(label)
        return ok
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


r.append(classify_cache())

# Round 7, CodeRabbit. Reaches the LAST branch of the graft step's candidate
# loop — every candidate rejected AND no validated base within MAX_WALK steps
# below it. Nothing else in this file got there, which is how a `$MAX_WALK` that
# only ever existed inside upstream_content.sh's own process survived review: in
# the workflow's shell, under `set -u`, it aborts the step instead of warning.
# The value now comes from the step's `env:` block, read out of the workflow by
# step_body, so deleting it there fails this scenario rather than going unseen.
r.append(scenario(
    "CODERABBIT: every graft candidate rejected and no validated base within the"
    " walk -> warn and continue, do not abort the step",
    expect_skip=False, expect_noop=None,
    version="2.4.7", chain="deep", fork_at="v2.4.0", tag_at="v2.4.7",
    target_tag="v2.4.8", no_silent_drop=True,
    expect_graft_warning="no validated older base was found within 6 steps"))

# Round 9 (review of PR #111 itself). The graft loop evaluated candidates in
# RECORD order (version.inc, tag, then target^1 appended last), so a stale
# tracking tag's walk-down could beat a strictly newer candidate that
# validates; and case 3's walk-down was permissive-only, silently grafting a
# base with undecidable paths even when a provably-held one existed below it.
print()
# Since #155 an undecidable base stops the run, so the newer target^1 winning
# now shows as the stop naming v2.4.1 — not the stale tag's walk-down (v2.3.0),
# whose verification merge would conflict on content already on the branch.
r.append(scenario(
    "ROUND 9 / #155: records self-name the target, tag stale at v2.3.2 -> the"
    " newer target^1 candidate must win; it is undecidable, so the run stops"
    " naming it instead of merging",
    expect_skip=False, expect_noop=None,
    expect_stop=("v2.4.1", ["src/cfg.ini"]),
    version="2.4.2", chain="prefer_newer", fork_at="v2.4.2", tag_at="v2.3.2"))
r.append(scenario(
    "ROUND 9: case-3 walk-down prefers a provably-held base (v2.4.0) over a"
    " nearer undecidable one (v2.4.2), so the overlapped path is presented",
    expect_skip=False, expect_noop=None, expect_base_tag="v2.4.0",
    version="2.4.3", chain="case3_strict", fork_at="v2.4.2", no_tag=True,
    target_tag="v2.4.4", no_silent_drop=True))
r.append(scenario(
    "ROUND 9 / #155: case-3 strict walk fails and only an undecidable base"
    " (v2.3.9) is left -> the run stops and lists its paths, no merge",
    expect_skip=False, expect_noop=None,
    expect_stop=("v2.3.9", ["src/cfg.ini"]),
    version="2.4.0", chain="case3_fallback", fork_at="v2.3.9", no_tag=True,
    target_tag="v2.4.1"))


def undecidable_issue_step_gated():
    """#155: the issue step must run only after the graft step stopped the run.

    Nothing else here executes github-script, so pin its gate and position: it
    needs `failure()` (the run is already failed) and must sit before the merge.
    """
    label = "#155: undecidable-base issue step is gated on failure() and precedes the merge"
    steps = yaml.safe_load(open(WF))["jobs"]["sync"]["steps"]
    names = [s.get("name") for s in steps]
    rep = "Report undecidable merge base"
    ok = (rep in names and "Attempt merge" in names
          and names.index("Establish correct merge base (ephemeral graft)")
              < names.index(rep) < names.index("Attempt merge")
          and steps[names.index(rep)].get("if")
              == "failure() && steps.graft.outputs.undecidable == 'true'")
    print(("  PASS  " if ok else "  FAIL  ") + label)
    if not ok:
        FAILURES.append(label)
    return ok


r.append(undecidable_issue_step_gated())


# #158: a release-family jump. v2.4.2 is not an ancestor of v2.5.0 (upstream
# cuts each release branch from main), and the strict-ancestry admission
# refused both records before content was consulted, so the run merged with no
# graft at all — #150 and #160, 472 conflicted files each. The base must be
# v2.4.2 AND the merge must be clean: admitting v2.4.2 but grafting only our
# tip still leaves merge-base(v2.4.2, v2.5.0) = old main, which conflicts on
# x.c here (3901 files on the real pair).
print()
r.append(scenario(
    "#158: release-family jump v2.4.2 -> v2.5.0 (sibling release branches) ->"
    " base is v2.4.2 and the merge applies only upstream's v2.4.2 -> v2.5.0 delta",
    expect_skip=False, expect_noop=False, expect_base_tag="v2.4.2",
    expect_file=["src/new25.c", "helio.c"],
    expect_text=("src/x.c", "main rewrite"),
    version="2.4.2", chain="sibling", fork_at="v2.4.2", target_tag="v2.5.0"))
# The asymmetric rule still holds across the jump: admission is not validation.
# version.inc claims v2.4.2, but the tree never received v2.4.2's x.c fix, so
# content must reject it and fall to v2.4.1, which the tree does hold.
r.append(scenario(
    "#158: release-family jump, version.inc names a v2.4.2 the tree does not"
    " hold -> content still rejects it, base falls to v2.4.1",
    expect_skip=False, expect_noop=False, expect_base_tag="v2.4.1",
    expect_file=["src/new25.c"], expect_text=("src/x.c", "main rewrite"),
    expect_graft_warning="Records do not match the tree",
    version="2.4.2", chain="sibling", fork_at="v2.4.1", target_tag="v2.5.0"))


def sibling_cross_family_is_fallback_only():
    """#158: a cross-family candidate must never outrank one on the target's line.

    The tracking tag still sits on an older release line (it sat at v2.3.2-rc2
    for months), so after #158 it is admissible on EVERY tag-mode run. Here the
    records self-name the target, which offers target^1 — and the ancestry sort
    cannot order a sibling-line commit against it, so if both were candidates
    the stale tag would win on record order and become the base (the ROUND 9
    bug, reopened). Run through the graft step directly: `check` rightly skips
    this tree, so `scenario` would never reach the graft.
    """
    name = ("#158: records self-name v2.5.0, tag stale on the 2.4 line ->"
            " base is target^1, the stale cross-family tag is not used")
    tmp = tempfile.mkdtemp()
    try:
        fork, target, sync_sha = build(tmp, version="2.5.0", chain="sibling",
                                       fork_at="v2.5.0", target_tag="v2.5.0",
                                       tag_at="v2.4.1")
        gp, gout, status, noop = run_graft_and_merge(fork, target, sync_sha)
        want = git(fork, "rev-parse", sync_sha + "^1")
        got = gout.get("prev_upstream", "")
        ok = (gp.returncode == 0 and got == want and status == "clean"
              and noop is True and not gout.get("graft_target"))
        print(("  PASS  " if ok else "  FAIL  ") + name)
        print("        rc=%d base==target^1=%s graft_target=%s merge=%s noop=%s"
              % (gp.returncode, got == want, gout.get("graft_target", ""),
                 status, noop))
        if not ok:
            FAILURES.append(name)
            print(gp.stdout[-1500:])
            print(gp.stderr[-1500:])
        return ok
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


r.append(sibling_cross_family_is_fallback_only())


# ---------------------------------------------------------------------------
# The completion signal for CONFLICT syncs (scripts/helio/sync_completion.sh).
#
# This is the one guard in the workflow that leaves git, because the question it
# answers cannot be answered from content: after a resolved conflict the tree
# legitimately lacks some of upstream's changes, so a tree that never received
# the sync and a tree whose resolver chose Helio's version are identical.
#
# The danger is entirely in the FALSE POSITIVE direction — a wrong "yes" skips a
# release permanently — so most of what follows asserts refusal, not acceptance.
# ---------------------------------------------------------------------------
COMPLETION_SH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             "sync_completion.sh")

SHA = "8500fcdccaa10b5099ac20d252af3a7c560046f1"
OTHER_SHA = "1111111111111111111111111111111111111111"
BASE_BR = "orca-latest-parity-bambu"
BRANCH = "helio-release-candidate-v2.4.2"


def completion(prs, *, sync_sha=SHA, base=BASE_BR, branch=BRANCH):
    """Run the real script against a fixture standing in for the API.

    A string fixture is written VERBATIM, so a case can feed exactly the bytes
    `gh` emits — concatenated pages, truncated output — rather than whatever
    json.dump would round-trip them into.
    """
    tmp = tempfile.mkdtemp()
    try:
        fx = os.path.join(tmp, "prs.json")
        with open(fx, "w") as fh:
            if isinstance(prs, str):
                fh.write(prs)
            else:
                json.dump(prs, fh)
        p = subprocess.run(
            ["bash", COMPLETION_SH, sync_sha, base, branch],
            capture_output=True, text=True,
            env={**os.environ, "HELIO_PR_FIXTURE": fx},
        )
        return p
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def pr(number, *, merged=True, base=BASE_BR, head=BRANCH, body=""):
    return {
        "number": number,
        "merged_at": "2026-08-01T00:00:00Z" if merged else None,
        "base": {"ref": base},
        "head": {"ref": head},
        "body": body,
    }


MARKER = "<!-- helio-sync-target: %s -->" % SHA

c = []


def comp_case(label, prs, *, want_rc, want_pr=None, want_stderr=None, **kw):
    p = completion(prs, **kw)
    ok = (p.returncode == want_rc)
    if ok and want_pr is not None:
        ok = p.stdout.strip() == str(want_pr)
    if ok and want_stderr is not None:
        ok = want_stderr in p.stderr
    print("  %s  %s" % ("PASS" if ok else "FAIL", label))
    if not ok:
        print("        rc=%s (want %s) out=%r err=%r"
              % (p.returncode, want_rc, p.stdout.strip(), p.stderr.strip()))
        FAILURES.append(label)
    return ok


print("\nCompletion signal — a merged PR is the only thing that may skip a conflict sync")

# Accepts: the shape this exists for.
c.append(comp_case("merged PR carrying the sync-target marker is accepted",
                   [pr(96, body="Resolved v2.4.2.\n" + MARKER)],
                   want_rc=0, want_pr=96))

# Refuses: each of these, wrongly accepted, skips a release for ever.
c.append(comp_case("closed-but-UNMERGED PR is refused (the #107 bug in reverse)",
                   [pr(96, merged=False, body=MARKER)],
                   want_rc=1))
c.append(comp_case("merged into a DIFFERENT base is refused",
                   [pr(96, base="main", body=MARKER)],
                   want_rc=1))
c.append(comp_case("marker naming a DIFFERENT sha is refused (upstream force-retag)",
                   [pr(96, body="<!-- helio-sync-target: %s -->" % OTHER_SHA,
                       head="some-other-branch")],
                   want_rc=1))
c.append(comp_case("no PRs at all -> refused",
                   [], want_rc=1))
c.append(comp_case("merged PR for an unrelated branch is refused",
                   [pr(96, head="feature/unrelated", body="no marker here")],
                   want_rc=1))

# The retag case is the subtle one: same branch name, different content. The
# marker is what separates them, so assert the two answers differ on the SAME
# fixture rather than only that each is individually plausible.
retag_fixture = [pr(96, body="Resolved v2.4.2.\n" + MARKER)]
c.append(comp_case("same fixture, retagged target -> refused where the original was accepted",
                   retag_fixture, sync_sha=OTHER_SHA, want_rc=1))

# Branch-name fallback: accepted for pre-marker PRs, but it must SAY so, because
# it is the one path that cannot detect a force-retag.
c.append(comp_case("pre-marker PR matches on branch name and warns that it did",
                   [pr(107, body="opened before the marker existed")],
                   want_rc=0, want_pr=107, want_stderr="matched by BRANCH NAME"))
c.append(comp_case("main-mode branch matches on the short sha it embeds",
                   [pr(88, head="helio-upstream-main-2026-08-10-%s" % SHA[:7],
                       body="")],
                   want_rc=0, want_pr=88, branch=""))
c.append(comp_case("main-mode branch with a DIFFERENT short sha is refused",
                   [pr(88, head="helio-upstream-main-2026-08-10-deadbee", body="")],
                   want_rc=1, branch=""))

# A merged PR must not be found by luck: put the real one behind decoys.
c.append(comp_case("finds the marker PR among unmerged and unrelated ones",
                   [pr(1, merged=False, body=MARKER),
                    pr(2, base="main", body=MARKER),
                    pr(3, head="x", body="nothing"),
                    pr(96, body=MARKER)],
                   want_rc=0, want_pr=96))

# Malformed / unreachable API must read as "cannot tell", never as "synced".
c.append(comp_case("malformed API payload is refused, not treated as proof",
                   "not json at all", want_rc=1))

# `gh --paginate` concatenates pages as back-to-back top-level arrays, which a
# single json.loads rejects — so on a branch with >100 closed PRs the signal
# would permanently degrade to "cannot tell" and the finished sync would be
# re-proposed every Monday, the exact #110 shape this script exists to close.
# The reader must consume concatenated documents, and still refuse real damage.
c.append(comp_case("concatenated pages: marker PR in the SECOND page is accepted",
                   json.dumps([pr(50, merged=False, body="noise"),
                               pr(51, head="unrelated", body="")])
                   + json.dumps([pr(96, body="Resolved v2.4.2.\n" + MARKER)]),
                   want_rc=0, want_pr=96))
c.append(comp_case("concatenated pages with no matching PR anywhere are refused",
                   json.dumps([pr(50, merged=False, body=MARKER)])
                   + json.dumps([pr(51, base="main", body=MARKER)]),
                   want_rc=1))
c.append(comp_case("truncated JSON is still refused as malformed",
                   json.dumps([pr(96, body=MARKER)])[:-20],
                   want_rc=1, want_stderr="MALFORMED"))

r += c

# End-to-end: the real `check` step body must actually skip on that signal.
print("\nCompletion signal — end to end through the real `check` step")


def completion_e2e(label, prs, *, want_skip):
    tmp = tempfile.mkdtemp()
    try:
        # A GENUINELY NEW release: the fork does not hold its content, so every
        # content-based guard above correctly declines and the completion signal
        # is the only thing left that can decide. If this repo already held the
        # target, `holds` would skip first and the scenario would pass without
        # ever reaching the code under test.
        fork, target, sync_sha = build(tmp, version="2.4.2", new_release=True)
        # Rewrite the fixture's marker to the sha this synthetic repo actually
        # produced. Hardcoding SHA here would make the scenario pass for the
        # wrong reason, which has already happened twice on this PR.
        fixed = []
        for p in prs:
            q = dict(p)
            q["body"] = (q.get("body") or "").replace(SHA, sync_sha)
            fixed.append(q)
        fx = os.path.join(tmp, "prs.json")
        with open(fx, "w") as fh:
            json.dump(fixed, fh)
        p, out = run_check(fork, target, sync_sha,
                           extra_env={"HELIO_PR_FIXTURE": fx})
        got = out.get("skip") == "true"
        ok = (got == want_skip) and p.returncode == 0
        print("  %s  %s" % ("PASS" if ok else "FAIL", label))
        if not ok:
            print("        skip=%s (want %s) rc=%s" % (out.get("skip"), want_skip, p.returncode))
            print(p.stdout[-1200:], p.stderr[-800:])
            FAILURES.append(label)
        return ok
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


r.append(completion_e2e(
    "a merged, marker-carrying PR makes the check step skip",
    [pr(96, body=MARKER)], want_skip=True))
r.append(completion_e2e(
    "an unmerged PR does NOT make the check step skip",
    [pr(96, merged=False, body=MARKER)], want_skip=False))


# ---------------------------------------------------------------------------
# Target selection (#170): which tag the sync will actually merge
#
# The two defects this pins are both in one two-line expression, and neither is
# visible to any scenario above — those all take their target as a parameter,
# so nothing exercised the selection itself.
#
#   1. The prerelease exclusion required a literal `-`, so upstream's
#      underscore prereleases (v1.4.0_beta1/_beta2/_beta3 are real) were
#      classified as STABLE. An underscore prerelease that was the newest tag
#      would have been merged into the release branch as a release.
#   2. Enumeration was `git tag -l 'v*'`, the union of upstream's tags and the
#      fork's own. This fork carries four v*-shaped tags (v2.3.0.1-rc1..rc3,
#      v2.3.1-rc1), so a fork-created STABLE v* tag above the baseline would
#      have been selected as the sync target.
#
# Both cases pair the bad tag with a REAL upstream release below it, so a pass
# means the right tag was chosen rather than merely that the wrong one was
# rejected — an assertion that the selection is empty would also be satisfied
# by a step that selected nothing at all.
print("\n\nTarget selection — the tag the sync will merge (#170)\n")


def target_repo(tmp, *, upstream_tags, fork_tags=()):
    """A repo shaped like the fork after the workflow's fetch step.

    Upstream tags go in BOTH refs/tags/ and refs/upstream-tags/, exactly as the
    two fetches leave them; fork tags go only in refs/tags/, which is where
    actions/checkout leaves the fork's own. That split is the whole subject of
    defect 2, so the fixture has to reproduce it rather than assert on a repo
    where the namespaces agree.
    """
    repo = os.path.join(tmp, "repo")
    os.makedirs(repo)
    sh("git init -q -b main && git config user.email a@b && git config user.name A", repo)
    for i, name in enumerate(upstream_tags):
        open(os.path.join(repo, "f.txt"), "a").write(name + "\n")
        sh("git add -A && git commit -q -m %r" % name, repo)
        sh("git tag %s" % name, repo)
        sh("git update-ref refs/upstream-tags/%s HEAD" % name, repo)
    # Fork tags land on a commit of their own, off to the side, as a tag cut on
    # fork work would.
    if fork_tags:
        open(os.path.join(repo, "helio.c"), "w").write("// helio\n")
        sh("git add -A && git commit -q -m 'helio work'", repo)
        for name in fork_tags:
            sh("git tag %s" % name, repo)
    return repo


def run_target(repo, mode="latest-tag"):
    outfile = os.path.join(repo, "..", "ghout-target")
    open(outfile, "w").close()
    p = sh(TARGET, repo, dict(TARGET_ENV, SYNC_MODE_IN=mode,
                              GITHUB_OUTPUT=outfile), check=False)
    out = dict(l.split("=", 1) for l in open(outfile).read().splitlines()
               if "=" in l)
    return p, out


def target_case(label, *, upstream_tags, fork_tags=(), want_ref):
    """Assert WHICH tag was selected, and that its ref is the namespaced one.

    `sync_label` carries the selected tag name and is what these cases are
    about. `sync_ref` is checked alongside it rather than instead of it,
    because the two have different jobs and must not drift: the label names
    the release for display and branch naming, while the ref is what `git
    merge` merges and what the profile checkout reads. Asserting only the
    label would let the ref regress to a bare name — which is exactly the
    divergence `target_divergent_namespaces` exists for.
    """
    tmp = tempfile.mkdtemp()
    try:
        repo = target_repo(tmp, upstream_tags=upstream_tags, fork_tags=fork_tags)
        p, out = run_target(repo)
        got, ref = out.get("sync_label"), out.get("sync_ref")
        want_ns = "refs/upstream-tags/" + want_ref
        ok = p.returncode == 0 and got == want_ref and ref == want_ns
        print(("  PASS  " if ok else "  FAIL  ") + label)
        print("        sync_label=%s (want %s) sync_ref=%s rc=%s"
              % (got, want_ref, ref, p.returncode))
        if not ok:
            print(p.stdout[-800:], p.stderr[-800:])
            FAILURES.append(label)
        return ok
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# Positive control first: with nothing adversarial present the selection must
# still pick the newest stable release, and must prefer it over its own
# prereleases (the original reason this grep exists).
r.append(target_case(
    "positive control: newest stable wins over its own prereleases",
    upstream_tags=["v2.4.2", "v2.5.1-alpha", "v2.5.1-rc2", "v2.5.1"],
    want_ref="v2.5.1"))

r.append(target_case(
    "DEFECT 1: an underscore prerelease above the newest stable is NOT the target",
    upstream_tags=["v2.5.1", "v2.6.0_beta1"],
    want_ref="v2.5.1"))

r.append(target_case(
    "DEFECT 1: upstream's real legacy shape (v1.4.0_beta1..3) is excluded too",
    upstream_tags=["v1.3.3", "v1.4.0_beta1", "v1.4.0_beta2", "v1.4.0_beta3"],
    want_ref="v1.3.3"))

r.append(target_case(
    "DEFECT 1 boundary: a legacy STABLE name is not swept up by the wider class",
    upstream_tags=["v1.0.10.05", "v1.1.0.14-sf"],
    want_ref="v1.1.0.14-sf"))

r.append(target_case(
    "DEFECT 2: a fork-created stable v* tag above the baseline is NOT the target",
    upstream_tags=["v2.4.2", "v2.5.1"], fork_tags=["v9.9.9"],
    want_ref="v2.5.1"))

r.append(target_case(
    "DEFECT 2: the fork's four real v*-shaped tags are invisible to selection",
    upstream_tags=["v2.4.2", "v2.5.1"],
    fork_tags=["v2.3.0.1-rc1", "v2.3.0.1-rc2", "v2.3.0.1-rc3", "v2.3.1-rc1"],
    want_ref="v2.5.1"))

r.append(target_case(
    "both defects at once: fork stable tag AND an underscore prerelease",
    upstream_tags=["v2.4.2", "v2.5.1", "v2.6.0_beta1"], fork_tags=["v9.9.9"],
    want_ref="v2.5.1"))


def target_no_upstream_tags():
    """With the namespace empty the step must FAIL, not fall back to refs/tags.

    This is the failure mode the namespace split introduces: if the fetch were
    ever dropped, enumeration returns nothing. Exiting is the right answer — a
    sync that silently picked a fork tag instead is the bug being fixed.
    """
    label = "namespace empty (fetch dropped) -> the step fails rather than guessing"
    tmp = tempfile.mkdtemp()
    try:
        repo = target_repo(tmp, upstream_tags=[], fork_tags=["v9.9.9"])
        p, out = run_target(repo)
        ok = p.returncode != 0 and not out.get("sync_ref")
        print(("  PASS  " if ok else "  FAIL  ") + label)
        print("        rc=%s sync_ref=%s" % (p.returncode, out.get("sync_ref")))
        if not ok:
            FAILURES.append(label)
        return ok
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


r.append(target_no_upstream_tags())

r.append(target_case(
    "SLASH TAG: a stable upstream tag containing `/` is still enumerated",
    upstream_tags=["v2.5.1", "v2.6.0/final"],
    want_ref="v2.6.0/final"))

r.append(target_case(
    "SLASH TAG: and one that is a prerelease is still excluded",
    upstream_tags=["v2.5.1", "v2.6.0/rc1-beta"],
    want_ref="v2.5.1"))


def points_at_no_v_tag():
    """The `--points-at` lookup must yield empty, not abort the step.

    Codex's slash finding is fixed by enumerating a literal prefix and
    filtering for `v*` afterwards, which adds a `grep` to this pipeline. That
    grep exits 1 when no `v*` tag sits at the commit, and GitHub runs `run:`
    bodies under `bash -e -o pipefail`, so without a guard the failing
    pipeline would abort the whole `check` step rather than leave LAST_SYNCED
    empty for the fallbacks below it.

    No existing scenario reaches this: the fixture always parks the tracking
    tag on a commit that does carry an upstream tag. So the hazard is pinned
    directly, on the line lifted out of the workflow.
    """
    label = "points-at: no v* tag at the commit -> empty, exit 0 (not a pipefail abort)"
    m = re.search(r"^\s*LAST_SYNCED=\$\(git for-each-ref --points-at .*?\)$",
                  CHECK, re.S | re.M)
    if not m:
        print("  FAIL  " + label + " (the points-at lookup was not found in the"
              " extracted check step — it was renamed or restructured)")
        FAILURES.append(label)
        return False
    frag = m.group(0).strip()
    tmp = tempfile.mkdtemp()
    try:
        repo = os.path.join(tmp, "r")
        os.makedirs(repo)
        sh("git init -q -b main . && git config user.email a@b && git config user.name A", repo)
        open(os.path.join(repo, "f"), "w").write("x\n")
        sh("git add -A && git commit -q -m c", repo)
        # A non-`v` upstream tag at the commit, so the grep really does filter
        # everything out rather than the namespace simply being empty.
        sh("git update-ref refs/upstream-tags/nightly-2026-11-23 HEAD", repo)
        p2 = sh('SYNCED_COMMIT=$(git rev-parse HEAD)\n' + frag
                + '\nprintf "[%s]" "$LAST_SYNCED"', repo, check=False)
        ok = p2.returncode == 0 and p2.stdout.strip().endswith("[]")
        print(("  PASS  " if ok else "  FAIL  ") + label)
        print("        rc=%s out=%r" % (p2.returncode, p2.stdout.strip()[-40:]))
        if not ok:
            FAILURES.append(label)
        return ok
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


r.append(points_at_no_v_tag())


def target_main_mode():
    """`main` mode must be untouched by any of this — it never reads a tag."""
    label = "main mode is unaffected: target is upstream/main, not a tag"
    tmp = tempfile.mkdtemp()
    try:
        repo = target_repo(tmp, upstream_tags=["v2.5.1"], fork_tags=["v9.9.9"])
        sh("git update-ref refs/remotes/upstream/main HEAD", repo)
        p, out = run_target(repo, mode="main")
        ok = (p.returncode == 0 and out.get("sync_ref") == "upstream/main"
              and out.get("tracking_tag") == "helio-last-synced-main")
        print(("  PASS  " if ok else "  FAIL  ") + label)
        print("        sync_ref=%s tracking_tag=%s rc=%s"
              % (out.get("sync_ref"), out.get("tracking_tag"), p.returncode))
        if not ok:
            print(p.stdout[-800:], p.stderr[-800:])
            FAILURES.append(label)
        return ok
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


r.append(target_main_mode())


def target_divergent_namespaces():
    """refs/tags/ and refs/upstream-tags/ disagree -> the UPSTREAM commit wins.

    CodeRabbit's finding on #171, and my first answer to it was wrong. I argued
    the two namespaces cannot disagree because the fetch uses `--tags --force`.
    That holds only when upstream's tag of that name EXISTS during that fetch.
    If upstream publishes it in the window between the `--tags --force` fetch
    and the namespace fetch, refs/tags/<name> keeps the FORK's commit while
    refs/upstream-tags/<name> records upstream's.

    The stakes are not just SYNC_SHA: sync_ref is what `git merge` merges and
    what `git checkout "$SYNC_REF" -- resources/profiles` takes profiles from,
    so a bare-name resolution would merge a fork commit and import fork
    profiles under an upstream release name.

    Asserted on BOTH outputs, because fixing only one leaves the other wrong
    and the scenario would still pass.
    """
    label = "divergent namespaces: sync_ref/sync_sha resolve to UPSTREAM, not the fork commit"
    tmp = tempfile.mkdtemp()
    try:
        repo = os.path.join(tmp, "repo")
        os.makedirs(repo)
        sh("git init -q -b main . && git config user.email a@b && git config user.name A", repo)
        open(os.path.join(repo, "f.txt"), "w").write("upstream\n")
        sh("git add -A && git commit -q -m upstream-commit", repo)
        up_sha = git(repo, "rev-parse", "HEAD")
        # Upstream's v2.6.0 is in the namespace only — the shape the fetch
        # window leaves behind.
        sh("git update-ref refs/upstream-tags/v2.6.0 %s" % up_sha, repo)
        # The fork's own v2.6.0, of the same name, on a different commit, in
        # refs/tags only — what actions/checkout left and --force never
        # replaced, because upstream had not published the name yet.
        open(os.path.join(repo, "helio.c"), "w").write("// helio\n")
        sh("git add -A && git commit -q -m fork-commit", repo)
        fork_sha = git(repo, "rev-parse", "HEAD")
        sh("git tag v2.6.0 %s" % fork_sha, repo)
        # A real upstream release below it, so the selection has something to
        # choose and this is not merely asserting an empty answer.
        sh("git update-ref refs/upstream-tags/v2.5.1 %s" % up_sha, repo)

        p2, out = run_target(repo)
        ref, sha = out.get("sync_ref"), out.get("sync_sha")
        ok = (p2.returncode == 0
              and ref == "refs/upstream-tags/v2.6.0"
              and sha == up_sha and sha != fork_sha)
        print(("  PASS  " if ok else "  FAIL  ") + label)
        print("        sync_ref=%s" % ref)
        print("        sync_sha=%s (upstream=%s fork=%s)"
              % ((sha or "")[:12], up_sha[:12], fork_sha[:12]))
        if not ok:
            print(p2.stdout[-600:], p2.stderr[-600:])
            FAILURES.append(label)
        return ok
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


r.append(target_divergent_namespaces())


def sync_ref_is_namespaced():
    """And sync_ref must stay a refs/upstream-tags/ path in the ordinary case.

    The divergence scenario above would also pass if sync_ref were a bare name
    and only sync_sha were namespaced — but then `git merge "$SYNC_REF"` and
    the profile checkout would still take the fork's commit. This pins the ref
    itself on a repo where the two namespaces agree, so the guarantee does not
    depend on constructing the race.
    """
    label = "sync_ref is a refs/upstream-tags/ path, not a bare tag name"
    tmp = tempfile.mkdtemp()
    try:
        repo = target_repo(tmp, upstream_tags=["v2.4.2", "v2.5.1"])
        _, out = run_target(repo)
        ok = out.get("sync_ref") == "refs/upstream-tags/v2.5.1" \
            and out.get("sync_label") == "v2.5.1"
        print(("  PASS  " if ok else "  FAIL  ") + label)
        print("        sync_ref=%s sync_label=%s"
              % (out.get("sync_ref"), out.get("sync_label")))
        if not ok:
            FAILURES.append(label)
        return ok
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


r.append(sync_ref_is_namespaced())


def baseline_resolution_prefers_namespace():
    """The BASELINE name must resolve through the namespace when it lives there.

    CodeRabbit's follow-up on #171: the --points-at lookup gives LAST_SYNCED a
    provenance-correct NAME (stripped from refs/upstream-tags/), and
    `git rev-parse "$LAST_SYNCED^{commit}"` then resolved it as a bare name
    through refs/tags/ — the same split that made SYNC_REF wrong.

    LAST_SYNCED is mixed-provenance, so the fix prefers the namespace rather
    than prefixing unconditionally. Both halves are asserted here: the upstream
    release name must resolve to UPSTREAM's commit even when a fork tag of the
    same name exists, and a name that is NOT in the namespace (the Helio
    tracking tag) must still resolve via the fallback rather than failing.
    """
    label = "baseline resolution: prefers refs/upstream-tags/, falls back for non-upstream names"
    m = re.search(r"^\s*BASELINE_COMMIT=\$\(git rev-parse .*?\|\| true\)$",
                  CHECK, re.S | re.M)
    if not m:
        print("  FAIL  " + label + " (BASELINE_COMMIT resolution not found in the"
              " extracted check step)")
        FAILURES.append(label)
        return False
    frag = "\n".join(ln.strip() for ln in m.group(0).split("\n"))
    tmp = tempfile.mkdtemp()
    try:
        repo = os.path.join(tmp, "r")
        os.makedirs(repo)
        sh("git init -q -b main . && git config user.email a@b && git config user.name A", repo)
        open(os.path.join(repo, "f"), "w").write("upstream\n")
        sh("git add -A && git commit -q -m upstream", repo)
        up = git(repo, "rev-parse", "HEAD")
        sh("git update-ref refs/upstream-tags/v2.5.1 %s" % up, repo)
        # A fork tag of the SAME NAME on a different commit, in refs/tags only.
        open(os.path.join(repo, "helio.c"), "w").write("// helio\n")
        sh("git add -A && git commit -q -m fork", repo)
        fork = git(repo, "rev-parse", "HEAD")
        sh("git tag v2.5.1 %s" % fork, repo)
        # And the Helio tracking tag, which is NOT in the namespace.
        sh("git tag helio-last-synced %s" % fork, repo)

        def resolve(name):
            p2 = sh('LAST_SYNCED="%s"\n' % name + frag
                    + '\nprintf "%s" "$BASELINE_COMMIT"', repo, check=False)
            return p2.returncode, p2.stdout.strip()

        rc1, got1 = resolve("v2.5.1")
        rc2, got2 = resolve("helio-last-synced")
        ok = (rc1 == 0 and got1 == up and got1 != fork
              and rc2 == 0 and got2 == fork)
        print(("  PASS  " if ok else "  FAIL  ") + label)
        print("        v2.5.1            -> %s (upstream=%s fork=%s)"
              % (got1[:12], up[:12], fork[:12]))
        print("        helio-last-synced -> %s (fallback, want fork %s)"
              % (got2[:12], fork[:12]))
        if not ok:
            FAILURES.append(label)
        return ok
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


r.append(baseline_resolution_prefers_namespace())


def last_synced_output_is_a_commit():
    """The check step must emit a resolved COMMIT, not a bare tag name.

    CodeRabbit's round-6 finding, and the other half of the defect fixed one
    commit earlier: BASELINE_COMMIT was made namespace-first while the OUTPUT
    that feeds the changelog kept emitting the bare name. Every consumer uses
    it as a range endpoint — `git log "$LAST".."$LATEST"`, `rev-list --count`,
    `diff --stat` — and none displays it, so a sha is unambiguous where a name
    can be shadowed by a fork tag. Measured consequence of the name: a range
    reporting 0 commits where the resolved range reports 1, i.e. a sync PR
    claiming upstream changed nothing.

    Asserted as "40 hex characters" rather than against a specific sha,
    because the regression to prevent is *emitting a name at all*.
    """
    label = "check output: last_synced_commit is a resolved sha, not a tag name"
    tmp = tempfile.mkdtemp()
    try:
        fork, target, sync_sha = build(tmp, version="2.4.2", new_release=True)
        _, out = run_check(fork, target, sync_sha)
        got = out.get("last_synced_commit", "")
        ok = bool(re.fullmatch(r"[0-9a-f]{40}", got)) and "last_synced" not in (
            set(out) - {"last_synced_commit"})
        print(("  PASS  " if ok else "  FAIL  ") + label)
        print("        last_synced_commit=%s" % (got or "<unset>"))
        if not ok:
            print("        outputs seen: %s" % sorted(out))
            FAILURES.append(label)
        return ok
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


r.append(last_synced_output_is_a_commit())


def no_false_skip_from_divergent_version_inc():
    """A version.inc-derived baseline must never produce skip=true on its own.

    Codex P2 on #171, and a regression the namespace-first BASELINE_COMMIT
    change introduced. The two resolutions disagree:

      VERSION_COMMIT  <- refs/tags/<name>            (fork's commit in the race)
      BASELINE_COMMIT <- refs/upstream-tags/<name>   (upstream's commit)

    so VERSION_MATCHES_TARGET is false while BASELINE_COMMIT == SYNC_SHA, and
    the skip guard `BASELINE_COMMIT = SYNC_SHA && VERSION_MATCHES_TARGET !=
    true` fires. The run then exits skip=true WITHOUT any content check, which
    is a silently dropped release — the one direction CLAUDE.md calls worse
    than everything else.

    The guard exists precisely so a version.inc claim cannot skip on its own
    (#110). Resolving the two sides from different namespaces inverts it.
    """
    label = "NO FALSE SKIP: version.inc baseline + divergent tag refs must not skip"
    tmp = tempfile.mkdtemp()
    try:
        # version="2.4.3" makes version.inc name the TARGET, and no_tag drops the
        # tracking tag so LAST_SYNCED falls through to VERSION_TAG.
        fork, target, sync_sha = build(tmp, version="2.4.3", new_release=True,
                                       no_tag=True)
        # The race: refs/tags/<target> is the fork's own commit, the namespace
        # holds upstream's. build() mirrors both namespaces, so re-point only
        # refs/tags to simulate "upstream published the name between fetches".
        fork_head = git(fork, "rev-parse", "HEAD")
        sh("git update-ref refs/tags/%s %s" % (target, fork_head), fork)
        p2, out = run_check(fork, target, sync_sha)
        skipped = out.get("skip") == "true"
        ok = not skipped
        print(("  PASS  " if ok else "  FAIL  ") + label)
        print("        skip=%s (want false) rc=%s" % (out.get("skip"), p2.returncode))
        if skipped:
            print("        *** a release would be silently dropped ***")
            print(p2.stdout[-700:])
        if not ok:
            FAILURES.append(label)
        return ok
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


r.append(no_false_skip_from_divergent_version_inc())


def base_below_stable_shares_prerelease_commit():
    """#172: a stable tag on the same commit as a prerelease is still a release.

    `git describe` prefers an annotated tag over a lightweight one, so on
    c2 = v2.0 (lightweight) + v2.0-beta1 (annotated) it names the prerelease and
    the walk used to step past c2 to c1 — one release too old. Both separators,
    the reverse asymmetry, and a prerelease-only commit (which must still be
    walked past) are pinned.
    """
    print("\n#172: base_below and a stable + prerelease tag on one commit\n")
    cases = [
        # (label, tags on c2 as (name, annotated), want c2?)
        ("annotated v2.0-beta1 + lightweight v2.0 -> base is that commit",
         [("v2.0-beta1", True), ("v2.0", False)], True),
        ("annotated v2.0_beta1 + lightweight v2.0 -> base is that commit",
         [("v2.0_beta1", True), ("v2.0", False)], True),
        ("annotated v2.0 + lightweight v2.0-beta1 -> base is that commit",
         [("v2.0-beta1", False), ("v2.0", True)], True),
        ("only an annotated prerelease -> the walk still advances to v1.9",
         [("v2.0-beta1", True)], False),
    ]
    oks = []
    for label, tags, want_c2 in cases:
        label = "#172: " + label
        tmp = tempfile.mkdtemp()
        try:
            repo = os.path.join(tmp, "r")
            os.makedirs(repo)
            sh("git init -q", repo)
            install_content_script(repo)
            shas = {}
            for name, tagset in (("c1", [("v1.9", False)]), ("c2", tags),
                                 ("c3", [("v2.1", False)])):
                sh("git commit -q --allow-empty -m %s" % name, repo)
                shas[name] = git(repo, "rev-parse", "HEAD")
                for tag, annotated in tagset:
                    sh("git tag %s %s" % ("-a -m x" if annotated else "", tag), repo)
            got = content(repo, "base-below", "v2.1", "1").stdout.strip()
            want = shas["c2"] if want_c2 else shas["c1"]
            ok = got == want
            print(("  PASS  " if ok else "  FAIL  ") + label)
            print("        got=%s want=%s (c1=%s c2=%s)" % (got[:8], want[:8],
                  shas["c1"][:8], shas["c2"][:8]))
            if not ok:
                FAILURES.append(label)
            oks.append(ok)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    return all(oks)


r.append(base_below_stable_shares_prerelease_commit())


def unresolvable_baseline_aborts():
    """#173: a baseline name that resolves nowhere must stop the check step.

    A bare `git rev-parse` echoes its argument on failure, so the fallback
    turned an unresolvable name into the literal "<name>^{commit}" and the
    "Unable to resolve baseline" error could never fire; the run went on. Same
    shape as the "hardest" no-tag scenarios, minus the bootstrap tag upstream
    really carries.
    """
    label = "#173: unresolvable baseline (no bootstrap tag) -> check step fails loudly"
    tmp = tempfile.mkdtemp()
    try:
        fork, target, sync_sha = build(tmp, version="2.4.2", retag=True,
                                       no_tag=True, bootstrap_tag=False)
        p2, out = run_check(fork, target, sync_sha)
        msg = "Unable to resolve baseline (v2.3.2-rc2)" in p2.stdout
        ok = p2.returncode != 0 and msg and out.get("skip") != "true"
        print(("  PASS  " if ok else "  FAIL  ") + label)
        print("        rc=%d error-printed=%s skip=%s" % (p2.returncode, msg, out.get("skip")))
        if not ok:
            print(p2.stdout[-700:])
            FAILURES.append(label)
        return ok
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


r.append(unresolvable_baseline_aborts())


print("\n%d/%d passed" % (sum(r), len(r)))
if FAILURES:
    # FAILURES was collected and never printed, so a run that failed showed the
    # count but not what to look at.
    print("\nfailed:")
    for f in FAILURES:
        print("  - " + f)
# FAILURES gates the exit as well as `r`: a collected failure that somehow left
# every scenario's own verdict True would otherwise be printed and then ignored.
sys.exit(0 if (all(r) and not FAILURES) else 1)
