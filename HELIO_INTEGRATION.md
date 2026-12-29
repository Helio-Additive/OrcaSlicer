# Helio Integration Map

> Generated from diff: `orca-latest-parity-bambu` vs `v2.3.2-rc2` — the baseline at the
> time of generation, which is **older than the release this branch now holds**. Treat the
> file counts and line totals below as a snapshot of that moment, not a current measurement.
> **Git is authoritative, not this map.** This is the starting point for AI agents resolving
> merge conflicts or build fixes — it records what each touchpoint is *for*, which git cannot
> tell you. But it is hand-maintained and it drifts, so where the map and the tree disagree,
> the tree wins — provided the command is run against a verified baseline. See
> **Rule 15** for that command and for the cases where its baseline cannot be trusted.
> Updated for the v2.4.0-beta upstream sync: upstream added `acceleration` and `jerk`
> visualization fields that sit **between** `pressure_advance` and the Helio
> `thermal_index_*` fields in `PathVertex` (libvgcode) and `MoveVertex` (GCodeProcessor).
> All positional aggregate initializers (Rule 5) must keep that order:
> `..., pressure_advance, acceleration, jerk, thermal_index_mean, thermal_index_min, thermal_index_max`.
> The `EViewType` enum likewise orders `Acceleration, Jerk` before `ThermalIndexMean/Min/Max`.
> Also note: v2.4.0 refactored `GCodeViewer.cpp` tooltips into a `properties_rows`
> vector and moved the status-bar text into a `detail_buf` switch in
> `render_position_window()` — the Helio TI rows/cases live there now.

## Stats
- **73 files changed**: 39 new, 34 modified, 0 deleted
  (the release-channel work adds `HelioChannel.hpp`, `version_channel.py` and
  `test_release_channel.py` — see "Experimental channel")
- These counts were last recomputed before the v2.5.0 sync and are approximate.
  v2.5.0 removed one modified file from the set (`GLCanvas3D.hpp`, now
  byte-identical to upstream) and added one that had never been listed
  (`.github/workflows/build_orca.yml`). Always confirm with
  `git diff <baseline> HEAD -- <file>` rather than trusting this list (Rule 15).
- **+13,363 lines added, -195 lines removed** — measured at the v2.4.0-beta sync.
  The support-data catalog work (#95) adds ~1,000 further lines in the four new
  `HelioSupportData` / `HelioRetryPolicy` files, plus the region-change hook in
  `WebGuideDialog.cpp`.

## Architecture

Event-driven cloud slicing pipeline:

```
"Slice with Helio" button (MainFrame)
  → EVT_HELIO_INPUT_DLG
  → HelioInputDialog (mode selection, material/printer matching)
  → on_helio_process() (V2 single-material or V3 multi-material dispatch)
  → HelioBackgroundProcess (GraphQL API polling via HelioDragon)
  → EVT_HELIO_PROCESSING_COMPLETED
  → GCode swap (rename original, copy Helio result)
  → Preview reload with ThermalIndex view
```

Key data flow:
- `HelioQuery` (HelioDragon.hpp) — API client, PAT auth, supported printer/material cache
- `HelioBackgroundProcess` — thread wrapper, polls job status, parses result gcode
- `HelioPlateResult` — per-plate result storage on `PartPlate`
- `HelioCompletionEvent` — carries the thermal preview path, printable path, and quality metrics to the UI thread
- Thermal Index — parsed from `;helioadditive=` gcode comments in `GCodeProcessor`
- Warpage metrics — parsed from the same `;helioadditive=` comments (keys `wr`
  and `whs`; the other keys and the `WARPAGE_*` header tags are ignored)
- The preview result keeps `preview_gcode_path` as its filename because its line offsets belong
  to the annotated file. Export and printer upload resolve `printable_gcode_path` instead
- Optimization artifacts remain separate: the original OrcaSlicer G-code is retained unchanged,
  the annotation-free optimized G-code is the export/upload source, and the annotated optimized
  G-code is used only by the preview

## Helio-Only Files (39 files — NEVER exist upstream, always preserve)

### Core API Client

| File | Purpose |
|-|-|
| `src/slic3r/Utils/HelioDragon.hpp` | API client declarations: `HelioQuery`, `HelioBackgroundProcess`, `HelioPlateResult`, GraphQL types |
| `src/slic3r/Utils/HelioDragon.cpp` | Full API implementation: auth, job dispatch, polling, gcode download, supported data cache |

### Support Data Catalog
Added by #95 (port of BambuStudio #63) — replaces the old thread-unsafe static
vector/bool cache that produced false "Unsupported Materials" errors.

| File | Purpose |
|-|-|
| `src/slic3r/Utils/HelioSupportData.hpp` | `SupportDataCatalogStore` declaration: snapshot-based catalog, `SupportDataLoadState` / `SupportDataAvailability` state machine, generation tagging, pending-refresh handoff |
| `src/slic3r/Utils/HelioSupportData.cpp` | Store implementation: paginated loading with per-page retries, bounded pagination restarts, `invalidate()` revoking in-flight runs, publish/fail guarded by run generation |
| `src/slic3r/Utils/HelioRetryPolicy.hpp` | Retry classification declarations for Helio HTTP/GraphQL responses |
| `src/slic3r/Utils/HelioRetryPolicy.cpp` | `helio_classify_retry` / `helio_classify_graphql_response`: transient vs terminal failure classification |

Readers must go through `HelioQuery::supported_printers_snapshot()` /
`HelioQuery::supported_materials_snapshot()` and gate on
`HelioQuery::supported_data_availability()` — never on a bare "fetched" bool.
Credential and endpoint changes must call
`HelioQuery::invalidate_support_data_for_endpoint_change()` (region) or go
through `HelioQuery::set_helio_pat()` (PAT), both of which bump the credential
generation so work started under the old credential can never land.

### UI Dialogs

| File | Purpose |
|-|-|
| `src/slic3r/GUI/HelioReleaseNote.hpp` | All Helio dialog declarations: `HelioInputDialog`, `HelioResultDialog`, `HelioStatusNotification` |
| `src/slic3r/GUI/HelioReleaseNote.cpp` | Dialog implementations (4334 lines): mode selection, progress, results with TI visualization. `on_confirm()` calls `ShowExpandButton()` to show Helio button immediately after install (mirrors `on_uninstall()` hide logic) |
| `src/slic3r/GUI/HelioHistoryDialog.hpp` | History dialog declaration |
| `src/slic3r/GUI/HelioHistoryDialog.cpp` | History dialog: lists past Helio jobs, re-download results |

### Widgets

| File | Purpose |
|-|-|
| `src/slic3r/GUI/Widgets/LinkLabel.hpp` | Clickable hyperlink label widget declaration |
| `src/slic3r/GUI/Widgets/LinkLabel.cpp` | LinkLabel implementation |

### Resources

| File | Purpose |
|-|-|
| `resources/images/expand_helio.png` | Helio button icon (toolbar) |
| `resources/images/expand_program.svg` | Program expand button icon |
| `resources/images/helio_icon.svg` | Helio brand icon |
| `resources/images/helio_icon_dark.svg` | Dark theme variant |
| `resources/images/helio_icon_disable.svg` | Disabled state icon |
| `resources/images/helio_loading.svg` | Loading spinner |
| `resources/images/helio_advanced_option0.svg` | Advanced option icon (off) |
| `resources/images/helio_advanced_option1.svg` | Advanced option icon (on) |
| `resources/images/helio_copy.svg` | Copy icon |
| `resources/images/helio_dview.svg` | Detail view icon |
| `resources/images/helio_eview.svg` | Expanded view icon |
| `resources/images/helio_feature_check.svg` | Feature check icon |
| `resources/images/helio_feature_shield_check.svg` | Shield check icon |
| `resources/images/helio_feature_speed.svg` | Speed feature icon |
| `resources/images/helio_refesh.svg` | Refresh icon |
| `resources/images/helio_switch_send_mode_tag_on.svg` | Toggle tag icon |
| `resources/web/helio/helio_service_cn.html` | Service terms (Chinese) |
| `resources/web/helio/helio_service_en.html` | Service terms (English) |
| `resources/web/helio/helio_service_snote_cn.html` | Service notes (Chinese) |
| `resources/web/helio/helio_service_snote_en.html` | Service notes (English) |
| `resources/data/helio_hints.ini` | First-time tutorial hint text |

### CI/CD Workflows (Helio-only)

| File | Purpose |
|-|-|
| `src/libslic3r/HelioChannel.hpp` | The release channel (`stable` / `experimental`) and the gate for unfinished features. The only file that differs between the release branch and `helio-experimental` — see "Experimental channel" below |
| `scripts/helio/version_channel.py` | Reads that header, cross-checks it against the branch, and enforces the experimental version rules at release time |
| `scripts/helio/test_release_channel.py` | Regression suite for those rules and for `helio-release.yml`'s tag step |
| `.github/workflows/helio-release.yml` | Release workflow: builds all platforms, creates GitHub Release with Helio-prefixed assets. Triggers on merged PR with `release` label or manual `workflow_dispatch` (from `orca-latest-parity-bambu` or `helio-experimental`) |
| `.github/workflows/helio-upstream-sync.yml` | Upstream sync: merges upstream changes, creates conflict issues (labeled `claude-work`), creates sync PRs |
| `.github/workflows/helio-upstream-watch.yml` | Monitors upstream for new tags/releases, posts the weekly digest on issue #21. New-tag selection is version-order, never ancestry — upstream cuts `release/*` from `main`, so releases are siblings. Tests: `scripts/helio/test_upstream_watch_tags.py` |
| `.github/workflows/helio-workflow-inventory.yml` | Enforces the workflow inventory manifest (see Rule 12) |
| `.github/helio-workflows.yml` | The inventory manifest itself — fork policy for every workflow in the repo |
| `scripts/helio/check_workflow_inventory.py` | Validator behind the inventory workflow |

### CI/CD Workflows (upstream files carrying Helio hunks)

Two inherited workflows are modified rather than Helio-only, which is why #134
happened: a hand-resolved sync conflict took `--ours` wholesale and dropped every
upstream change to **exactly these two files** between v2.4.0-beta and v2.4.2,
while the five inherited `.github/` files with no Helio hunks updated cleanly.
Rule 12 says don't edit inherited workflows; these are the standing exceptions, so
keep the list short and the hunks small.

| File | Helio hunks |
|-|-|
| `.github/workflows/build_all.yml` | `ready-to-build` label gate on the four build jobs (Rule 14); data-only `paths:` entries (`resources/**`, `localization/**`) added to the `pull_request` filter in PR #113 |
| `.github/workflows/build_orca.yml` | `ENABLE_SIGNING` gate on the two macOS signing steps (`Sign app and notary`, `Create DMG without notary`); `orca-test-repo` pinned to a SHA in *Run external slicer regression tests* (#133) |

**`Free disk space` is not a Helio hunk, and must not become one again.** Before
v2.5.0, upstream's line kept `Xcode_15.4.app` *by name*. On `macos-15`, which has no
15.x Xcode, that deletes the selected toolchain. #149 fixed it here when
`helio-release.yml` moved to `macos-15` (#147). Upstream v2.5.0 then shipped the same
fix itself: it keeps whatever `xcode-select -p` resolves to via `pwd -P`, and moved
`build_all.yml` to `macos-15` too. So at the v2.5.0 merge into #149 the Helio hunk was
dropped and upstream's line taken verbatim (Rule 15: don't front-run a fix upstream
already ships). #149 also skipped the deletion when only the Command Line Tools are
selected. Upstream's line does not, but that state does not occur on GitHub-hosted
runners, so it is upstream's to own.

## Modified Files (34 files — conflict risk, detailed per-file guide)

#### `.github/workflows/build_orca.yml` (+2/-2) — **added to this map at the v2.5.0 sync**
Upstream only signs and notarises macOS builds for its own repository:
`github.repository == 'OrcaSlicer/OrcaSlicer' && (main || release/*)`. That is false
on this fork, so without a change here Helio could never ship a signed macOS build.
Helio widens the condition on **two** steps:

- `Sign app and notary` — adds
  `|| (vars.ENABLE_SIGNING == 'true' && (github.event_name != 'pull_request' || github.event.pull_request.merged == true))`
- `Create DMG without notary` — must be the **exact negation** of the above, or a
  signed Helio build also gets an unsigned DMG written over the top of it.

Keep those two conditions in lockstep.

A third hunk (#133): *Run external slicer regression tests* fetches `orca-test-repo` at a
fixed SHA instead of cloning its default branch, which tracks upstream `main`. Keep the pin
at every sync (upstream's line is still the unpinned clone), and move the SHA only on purpose,
after a green run against it. `CLAUDE.md` has always referred to
"macOS signing/notarization gated by `ENABLE_SIGNING`", but the file was absent from
this map, so the v2.5.0 resolution had to rediscover it from `git diff`. That is the
drift Rule 15 warns about: **the map is a faster first look, not the qualifier — git
settles ownership.**

### CRITICAL RISK

#### `src/slic3r/GUI/Plater.cpp` (+2319/-182)
The heaviest modification. Contains the entire Helio processing pipeline.

**Includes added** (after existing includes):
- `#include <thread>`, `#include <boost/nowide/cstdio.hpp>`, `#include <wx/choicdlg.h>`
- `#include "../Utils/HelioDragon.hpp"`, `#include "HelioReleaseNote.hpp"`

**Global/static additions** (after `namespace GUI {`):
- `g_helio_pre_select_optimization` flag + `get_helio_pre_select_optimization_flag()`

**Event definitions** (after `EVT_PRINT_FROM_SDCARD_VIEW`):
- `EVT_HELIO_INPUT_DLG`, `EVT_HELIO_PROCESSING_STARTED`, `EVT_HELIO_PROCESSING_COMPLETED`

**Members added to `Plater::priv`** (after `background_process`):
- `helio_background_process`, `helio_elements_fetched`, `helio_processing_disabled`, `helio_using_reference_material`

**Method declarations added to `Plater::priv`** (after `on_slicing_began()`):
- `on_helio_processing_complete()`, `on_helio_processing_start()`, `on_helio_input_dlg()`
- `on_helio_process()`, `update_helio_background_process()`

**Event bindings** (in `priv::priv()` constructor, after `EVT_ADD_CUSTOM_FILAMENT`):
- `EVT_HELIO_PROCESSING_COMPLETED`, `EVT_HELIO_PROCESSING_STARTED`, `EVT_HELIO_INPUT_DLG`

**Interleaved modifications to `restart_background_process()`**:
- Two insertion points: auto-stop running helio + clear helio result before reslice
- Located at the two `if (this->background_process.start())` blocks

**Modified call in `on_slicing_update()`**:
- `set_slicing_progress_percentage()` gains `evt.status.is_helio` third argument

**Large block insertion after `on_slicing_completed()`** (~1970 lines):
- Replaces/relocates `on_export_began()` and `on_export_finished()`
- All Helio handler implementations: `on_helio_processing_complete()`, `on_helio_processing_start()`, `on_helio_input_dlg()`, `on_helio_process()`
- Helper structs: `FilamentSupportInfo`, matching functions, dialog classes
- Dispatch: `update_helio_background_process()` (multi-material V3, the only path)

**Printer matching** (in order): word-boundary match on
`printer_model` (`strip_nozzle_suffix()`), then on the preset name with its nozzle suffix
stripped (`match_printer_by_preset_name_fallback()`), then token matching, then the
"Unsupported Printer" reference dialog. **The preset-name step is load-bearing — do not
drop it in favour of `printer_model` alone.** A user preset cloned from another vendor's
system printer inherits that printer's `printer_model`: a "Signify Titan" preset carries
"Vzbot 330 AWD". #84 (fixing #83's nozzle-suffix instability) made `printer_model`
replace the preset name outright, which made every such preset "unsupported" from
v2.4.0-beta through v2.5.3 although v2.3.2 matched it by name. The nozzle-stripping
regex alone is what #83 needed; `printer_model` first is kept because it is the stable
identifier for system presets.

**Material matching** has one name rule, `helio_material_name_matches()`, used by both
the V2 single-filament matcher and `check_filament_helio_support()` (V3, and V2's
multi-extruder check); longest supported name wins, then token matching, then the
reference-material dialog. Anything may precede the material name (a colour, with any
separator), but the character after it must not be a letter, digit, `-` or `+`, so
`Bambu PLA-CF` / `Generic PLA+` never fall back silently to the base material. **Keep it
one function.** Until #203 there were two copies: the space-only rule from the original
fuzzy matching (BambuStudio `2140a3bb6d`, copied into `check_filament_helio_support()`
on 7 Jan 2026) and a plain substring rule (`11bbf1753b`, 8 Jan 2026, which loosened only
the V2 copy). Which one ran depended on the experimental multi-material setting, so
"Red-Bambu PLA" matched with it off and failed with it on.

**Multi-material (V3) is the only path.** `on_helio_process()` always dispatches to
`update_helio_background_process()`; the *"Experimental: Enable multi-material support"*
setting (`helio_multimaterial_enabled`), its checkbox in the Helio activation page and
its Preferences toggle were removed when V3 became mainstream.
The V2 single-material path was then deleted (#207): `update_helio_background_process_v2()`,
`HelioMixedFilamentDialog`, the V2 `HelioBackgroundProcess::init()` overload, `filament_id`
and `use_v3`, and `HelioQuery::create_gcode()` (createGcodeV2). So was a second dead entry
point, `on_action_helio_processing()`, bound to `EVT_GLTOOLBAR_ACTION_HELIO` but never
fired, together with the four `Plater` helpers only it used
(`get_helio_{material,printer}_id_for_the_current_selection()`,
`get_{material,printer}_id_from_name()`), which held yet another, exact-match, copy of
the matching rules. That removal also returned `GLToolbar.cpp`/`.hpp` to upstream.

**`materials[].nozzleIndex` comes from the plate's nozzle map.** It is the zero-based
nozzle a filament prints from, and `createGcodeV3` (ms-gcodes) rejects any value
`>= printer.number_of_nozzles` with error 5619, with no lower-bound check. So a
single-nozzle printer (total of `extruder_max_nozzle_count` over the extruders is 1)
always sends 0, since `filament_nozzle_map`'s config default `{1}` would be rejected;
a multi-nozzle printer forwards the current slice's assignment unchanged — the print's
nozzle group result (`get_layered_nozzle_group_result()->get_nozzle_map()`), which is
published in every map mode including by-object printing, with
`PartPlate::get_filament_nozzle_maps()` only as the fallback, since that stored map is not
refreshed in by-object or manual modes and can be stale while still in range —
(H2D 0 left / 1 right; H2C nozzle-group IDs 0-6, not collapsed to 1), and a missing,
negative or out-of-range entry stops the run with a "slice again" message rather than
guessing 0. The original port hard-coded 0 because OrcaSlicer had no
`filament_nozzle_map` until the v2.5.0 sync.

**Residual stress analysis and Mixed colour sublayer are on in every build.** Both were
experimental-only through `v2.5.4-exp02`. The residual stress setting
(`helio_residual_stress_enabled`, default `true`) controls `enableWarpingAnalysis` on
both channels, and `check_helio_mixed_color_sublayer()`, which blocked Helio on those
plates in stable builds, is gone. Nothing but the experimental-build notice in
`GUI_App.cpp` calls `helio_experimental_features_enabled()` now.

**Project filaments sidebar uses a `wxGridSizer(2)` — intentional, keep it** (#186).
Upstream lays the sidebar's filament combos out as two `wxBoxSizer` columns
(`// BBS: filament double columns` in `init_filament_combo`, the removal path, column
rebalancing and row-height code). Helio replaced that with `p->sizer_filaments = new
wxGridSizer(2)`, which keeps rows aligned and keeps the filament numbers and labels in
step when slots are added or removed — fixing the duplicate numbers and uneven row
heights reported in #186. It arrived as `702b8f76` (cherry-picked from `ec168ac7` in
#180, carried into the release branch by #126; `+43/-105` in `Plater.cpp`). No upstream
release uses `wxGridSizer` here, so `upstream_content.sh` reports upstream's ~43
column-layout lines as absent and lists `Plater.cpp` as undecidable (#227). That is this
change, not lost upstream content. **At a sync, keep Helio's grid layout**; if upstream
edits the column code, re-express the change on the grid rather than restoring the
columns. The closing comment on #186 has a quick regression check.

**Destructor and cleanup** (at end of file):
- `Plater::~Plater()` — stops helio background thread
- Clear helio result on gcode load and reslice

#### `src/slic3r/GUI/Plater.hpp` (+30/-1)
- Added `#include <optional>`, forward declaration `class HelioCompletionEvent`
- Event declarations: `EVT_HELIO_INPUT_DLG`, `EVT_HELIO_PROCESSING_STARTED`, `EVT_HELIO_PROCESSING_COMPLETED`
- Changed `~Plater() = default` → `~Plater()`
- Added public methods: `stop_helio_process()`, `feedback_helio_process()`, `get_helio_process_status()`, material/printer getters/setters, `has_helio_simulation_result()`, `show_helio_simulation_summary()`

### HIGH RISK

#### `src/slic3r/GUI/MainFrame.cpp` (+67/-1)
- Added includes: `SwitchButton.hpp`, `HelioReleaseNote.hpp`, `HelioHistoryDialog.hpp`
- **In `create_side_tools()`**: Added `ExpandButtonHolder` with helio button, event binding for `EVT_HELIO_INPUT_DLG`, visibility toggle based on `enable_helio_processing` config, rich tooltip
- **In slice dropdown**: Added "Slice with Helio" `SideButton` (guarded by `enable_helio_processing`)
- **In Help menu**: Added "Helio History" menu item

#### `src/slic3r/GUI/MainFrame.hpp` (+6)
- Added `#include "Widgets/SwitchButton.hpp"`
- Members: `expand_program_id`, `expand_helio_id`, `split_line_icon`, `expand_program_holder`

#### `src/slic3r/GUI/GCodeViewer.cpp` (+45)
- **In view type name function**: 3 new `else if` branches for `ThermalIndexMean/Min/Max`
- **In tooltip render**: TI value display block (3 `append_table_row` calls)
- **In status bar format**: 3 new `case` branches in switch statement

#### `src/slic3r/GUI/GCodeViewer.hpp` (+7)
- Syncs dropdown selection index when view type changes programmatically (prevents dropdown/view desync)

#### `src/slic3r/GUI/LibVGCode/LibVGCodeWrapper.cpp` (+8/-8)
- **4 positional initializer lists modified**: appended `curr.thermal_index_mean, curr.thermal_index_min, curr.thermal_index_max` to `PathVertex` aggregate initializations
- Then appended `curr.warpage_risk, curr.warpage_hull_shrinkage` after those, so each of the
  4 lists now carries **5 trailing floats**
- Very fragile — if upstream changes `PathVertex` fields or reorders initializer, these break
- **The failure is silent, because the values share one type.** All 5 are `float`,
  so dropping one, duplicating one, or getting the order wrong still *compiles*: the values
  simply land in the wrong members and the viewer paints wrong colours. There is no
  compiler error to catch it and no test that would. When resolving a conflict here, check
  the order against `PathVertex.hpp` field-by-field rather than eyeballing the list length

### MEDIUM RISK

#### `src/slic3r/GUI/NotificationManager.cpp` (+56/-2)
- Added `#include <sstream>`
- New method: `push_helio_error_notification()` — rich error formatting with numbered list and URL extraction
- Modified: `set_slicing_progress_began()` and `set_slicing_progress_percentage()` — added `bool is_helio` parameter

#### `src/slic3r/GUI/NotificationManager.hpp` (+8/-2)
- Added `HelioSlicingError` enum value in `NotificationType`
- Added `push_helio_error_notification()` declaration
- Modified signatures: `set_slicing_progress_began(bool is_helio = false)`, `set_slicing_progress_percentage(..., bool is_helio = false)`

#### `src/slic3r/GUI/Preferences.cpp` (+79)
- Added `#include "../Utils/HelioDragon.hpp"`
- **New "Helio" tab** appended to preferences: enable toggle, PAT input (password field), multi-material and warping-analysis toggles, API URL display
- **Warping-analysis compatibility**: `enableWarpingAnalysis` is added to `simulationSettings` only when the experiment is enabled. Keep the field omitted on the default disabled path so clients remain compatible with regional GraphQL schemas that predate the experiment. Each service endpoint must add the optional field to its `simulationSettings` input and start warping analysis when it is `true` before enabling the experiment for users on that endpoint; otherwise GraphQL validation will reject the create-simulation request. No service change is required for users who leave the experiment disabled
- **Toggle listener**: `enable_helio_processing` toggle immediately shows/hides the Helio button in MainFrame via `ShowExpandButton()` + `Layout()` (no restart required)
- **Region combobox**: both region-write paths call `HelioQuery::invalidate_support_data_for_endpoint_change()` — region selects both the Helio endpoint and which regional PAT key is read, so the previous endpoint's catalogs must be dropped

#### `src/slic3r/GUI/GUI_App.cpp` (+28)
- Added `#include "../Utils/HelioDragon.hpp"` and `#include "libslic3r/HelioChannel.hpp"`
- The startup block always requests the Helio supported-data catalogs (no "already loaded" guard)
- New methods: `is_helio_enable()`, `request_helio_pat()`, `request_helio_supported_data(bool force_refresh = false)`,
  `show_helio_experimental_notice()`
- `OnExit()` calls `HelioQuery::shutdown_background_requests()` so support-data
  workers are torn down cleanly — keep this line when upstream reworks `OnExit()`
- **`check_new_version_sf()` — the tag-prefix strip is Helio's and is load-bearing.**
  It turns `helio-v1.2.3` and `helio-exp-v1.2.3-exp01` into versions the update
  check can compare. `VERSION_CHECK_URL` in `AppConfig.cpp` points at *this
  fork's* releases, so dropping this in a merge does not fall back to something
  harmless: every release stops parsing and users are silently never told about
  an update. See "Experimental channel" below
- `show_helio_experimental_notice()` is called immediately after
  `mainframe->Show(true)`. It is a no-op on the stable channel — guarded by a
  `constexpr`, not `#if`, so the stable build still compiles it

#### `src/slic3r/GUI/GUI_App.hpp` (+4)
- 4 method declarations: `is_helio_enable()`, `request_helio_pat()`, `request_helio_supported_data(bool force_refresh = false)`, `show_helio_experimental_notice()`

#### `src/slic3r/GUI/PartPlate.cpp` (+27)
- Added `#include "../Utils/HelioDragon.hpp"`
- New methods appended: `get_helio_result()`, `set_helio_result()`, `clear_helio_result()`, `has_helio_result()`

#### `src/slic3r/GUI/PartPlate.hpp` (+19)
- Added `#include <memory>`, forward declaration `struct HelioPlateResult`
- New members: `m_helio_apply_invalid`, `m_helio_result` (unique_ptr)
- New inline methods: `can_helio_slice()`, `is_helio_apply_result_invalid()`, `update_helio_apply_result_invalid()`
- New declared methods: `get_helio_result()`, `set_helio_result()`, `clear_helio_result()`, `has_helio_result()`

#### `src/slic3r/GUI/BackgroundSlicingProcess.hpp` (+25)
- New class appended: `HelioCompletionEvent` (wxEvent subclass with thermal preview `path`,
  annotation-free `printable_path`, success, and quality metrics)

#### `src/libslic3r/GCode/GCodeProcessor.cpp` (+175/-0 over 16 hunks — the same against both v2.5.2 and v2.5.3)
**The size matters because this entry recorded `+18` for a long time**, which reads as "two
bullets' worth of Helio content in an otherwise upstream file" and invites resolving a conflict
here from the map instead of from the diff. Re-measure rather than trusting the number — it
rots at every sync:

```bash
# $SYNCED is the baseline THIS BRANCH HOLDS, derived with Rule 15's recipe -- never a
# tag typed in by hand, and not simply "whatever version.inc names". version.inc can
# fail to describe the branch's upstream content in EITHER direction, so do not assume
# one: a main-mode sync leaves the tree newer than the release it names, a local
# version bump can name a release whose content has not arrived, and a retag leaves
# the name resolving to a commit we never took. Rule 15 enumerates all three and says
# to compare against the upstream COMMIT the branch holds instead. If you cannot
# establish the baseline, the delta is not measurable and the numbers below are not
# checkable either -- unverified, not merely approximate.
git diff --numstat --ignore-cr-at-eol "$SYNCED" HEAD -- src/libslic3r/GCode/GCodeProcessor.cpp
git diff "$SYNCED" HEAD -- src/libslic3r/GCode/GCodeProcessor.cpp | grep -c '^@@'
```

The delta is **purely additive** in both this file and the header as measured here — no
upstream line is modified or removed. So a deletion in a future measurement is worth stopping
on, but **do not read it as a baseline error**: it has two causes and they want opposite
responses.

| a deletion means | what to do |
|---|---|
| the baseline is **too new** — it names content the branch has not received (the version-bump and retag cases above) | re-derive `$SYNCED` and measure again; nothing is wrong with the tree, the comparison is just against the wrong commit |
| a sync **dropped an upstream line** this file should have received | restore it — this is the `missing`-content direction the sync's own guards exist to catch, and it is the dangerous one |

Note those two produce the *same symptom* for opposite reasons, which is why the baseline has
to be settled first: a too-new baseline renders upstream additions the branch never got as
deletions, and so does a sync that dropped them. The difference is only whether the content
was ever ours to have. (A baseline that is too **old**, the `main`-mode case, fails the other
way — it inflates the *additions* and reads as Helio content.) This is the same asymmetry
`scripts/helio/upstream_content.sh` is built around: it asks what is `missing` rather than what
differs, and `first-held` walks *down* rather than rejecting a candidate outright.

So rule out the dropped-line case before concluding the baseline is too new: attributing every
deletion to the baseline is how a real regression gets dismissed (CodeRabbit, #198).

**Do not borrow that script's answer as `$SYNCED` without reading which form was used.** Its two
modes make different promises, and only one of them is "the content is there":

| call | predicate | promise |
|---|---|---|
| `first-held <ref> strict` | `holds_content` | nothing missing **and** nothing undecidable |
| `first-held <ref>` (the default) | `base_ok` | only *"nothing definitively missing"* — an undecidable path is **tolerated** (`upstream_content.sh:438-446`) |

The sync uses both: `strict` first, then the permissive form — but since #155 a base found only
by the permissive form stops the sync rather than being grafted. The `check` step still takes a
*baseline name* from the permissive form, so the commit it returns may carry content
nobody proved is present, which is precisely the kind of baseline this entry tells you not to
measure against. Both forms also only look back a bounded window (`CONTENT_DEPTH`, default 4
releases, and `MAX_WALK` steps), so neither is a statement about the whole history (Codex, #198).

- **In `process_G1()` (the line-based overload) and `process_G2_G3()`**: thermal index and
  inline warpage parsing blocks extract values from `;helioadditive=` comments. Both reset
  `m_thermal_index_mean/min/max` to `-200.0f` and `m_warpage_fields` to `NAN` **first**, so a
  line without the comment renders grey rather than inheriting the previous move's values.
  `process_G2_G3()` is the arc path and carries its own copy of the block — a resolution that
  restores one and drops the other compiles cleanly and silently loses annotation on every
  **arc** move, which on a curved model is most of the print
  - **Do not read the function name off `git diff`'s hunk header here.** The `process_G2_G3()`
    block is the first thing inside that function, so git's funcname heuristic searches
    backwards and labels the hunk
    `@@ … void GCodeProcessor::process_VG1(const GCodeReader::GCodeLine& line)` — the
    *preceding* function, which contains no Helio content at all (verified: `grep -i helio`
    over its body returns nothing). An earlier revision of this entry named `process_VG1()`
    for exactly that reason, which would have sent a resolver looking for a block that does
    not exist while leaving the real arc touchpoint undocumented. Caught by Codex on #198.
    Confirm the enclosing function with `grep -n '^void GCodeProcessor::process_'` and the
    line number, not with the hunk header
- **In `process_gcode_line()`**: a one-line lookahead. After a move command (`G0/G1/G2/G3`)
  adds a vertex, `m_pending_helio_gcode_id = m_line_id`; on the *next* line a standalone
  `;helioadditive=` comment backfills every vertex sharing that G-code ID. It is keyed on the
  **G-code ID, not a saved vector index**, because `calculate_time()` may insert speed vertices
  while a move is processed, and it skips `Color_change` / `Pause_Print` / `Custom_GCode`
  vertices, which borrow the following move's ID without belonging to it. Omitted fields must
  not overwrite inline values
- **In `store_move_vertex()`**: 5 positional values appended to the `MoveVertex` aggregate —
  3 thermal index, then `m_warpage_fields[0..1]`. Same hazard as Rule 5: all 5 are floats, so
  a wrong order compiles and corrupts the visualisation
- **Which values are present**: `store_move_vertex()` and the standalone-comment backfill in
  `process_gcode_line()` set `has_thermal_index` / `has_warpage` on the result for extrusions.
  The preview menu reads these instead of scanning every move, so a resolution that drops
  either site hides the Helio views without a compiler error
- **File-scope helpers**: `parse_warpage_value()` (rejects non-finite and trailing garbage,
  leaving the previous value intact) and `parse_warpage_fields()` (the `wr,whs`
  key list; the server also writes seven other keys, which the preview ignores, whose **order defines the index of every `m_warpage_fields[]` use above**)
- **Role-time accounting** — Helio's, and easy to mistake for upstream's when resolving, since
  nothing in it says `helio`: `TimeMachine::reset()` clears `roles_time`,
  `TimeMachine::calculate_time()` accumulates into it for non-prepare blocks,
  `get_roles_times()` converts it, and `update_estimated_times_stats()` publishes it as
  `data.roles_times`
- Sets `m_is_helio_gcode` at each parse site

**Three `reset()` sites, and this is the hunk that conflicts.** Helio appends to the end of a
run of scalar resets, which is exactly where upstream appends too, so a conflict here is the
*normal* outcome of a sync rather than a sign of anything wrong — and the resolution is almost
always **keep both sides**, since each line resets a member the other side does not know about:

| function | Helio's lines |
|---|---|
| `GCodeProcessorResult::reset()` | `is_helio_gcode = false;` plus the `has_thermal_index` / `has_warpage` resets |
| `GCodeProcessor::reset()` | `m_is_helio_gcode = false;` and `m_pending_helio_gcode_id.reset();` |
| `GCodeProcessor::TimeMachine::reset()` | `roles_time.fill(0.0f);` |

The v2.5.3 sync (#197) is the worked example, and it was the *only* conflict in that sync:
upstream appended `m_pressure_advance = 0.0f;` to `GCodeProcessor::reset()` where Helio had
appended its two, both members exist in the merged header, so all three lines were kept.
Dropping either side leaves a member unreset between slices — which does not fail to compile,
and shows up as stale annotation or a stale pressure-advance value on the *second* slice of a
session.

#### `src/libslic3r/GCode/GCodeProcessor.hpp` (+34/-0 over 8 hunks; the old `+4` was stale — re-measure as above)
- Added to `GCodeProcessorResult`: `bool is_helio_gcode`, `bool has_thermal_index`,
  `std::array<bool, 2> has_warpage`
- Added to `MoveVertex`: `thermal_index_mean/min/max` floats, then `warpage_risk` and `warpage_hull_shrinkage`
- Added to `PrintEstimatedStatistics`' per-mode struct: `roles_times`, cleared and
  `shrink_to_fit()`-ed in its `reset()`
- Added to `TimeMachine`: `std::array<float, erCount> roles_time`
- Added member variables: `m_thermal_index_mean/min/max`,
  `std::array<float, 2> m_warpage_fields`, `m_is_helio_gcode`,
  `std::optional<unsigned int> m_pending_helio_gcode_id`
- Added method: `get_roles_times(ETimeMode)`
- `#include <cmath>` is Helio's and is load-bearing — the `NAN` initialisers above live in this
  header, so dropping it breaks the build rather than failing quietly
- `MoveVertex`'s members feed the positional initializers in `LibVGCodeWrapper.cpp` and the
  `store_move_vertex()` aggregate — **adding or reordering a field here means updating both**

#### `src/libvgcode/src/ViewerImpl.cpp` (+33)
- **3 switch statements**: Added `ThermalIndexMean/Min/Max` cases in `get_vertex_color()`, `get_range()`, `set_palette()`
- Added size calculation for 3 new `ColorRange` members

#### `src/libvgcode/src/ViewerImpl.hpp` (+2)
- 3 new members: `m_thermal_index_mean_range`, `m_thermal_index_min_range`, `m_thermal_index_max_range`
- Plus `std::array<ColorRange, 2> m_warpage_ranges` — residual stress index, then hull shrinkage
  index, both on a fixed 0..1 scale

#### `src/slic3r/GUI/Widgets/TextInput.hpp` (+63)
- Added `#include <memory>`, `#include <vector>`, forward declaration
- New member: `m_checkers` vector, `SetValCheckers()`, `CheckValid()`
- New class hierarchy appended: `TextInputValChecker` (base), `TextInputValIntMinChecker`, `TextInputValIntRangeChecker`, `TextInputValDoubleMinChecker`, `TextInputValDoubleRangeChecker`

#### `src/slic3r/GUI/Widgets/TextInput.cpp` (+68)
- Added includes: `I18N.hpp`, `MsgDialog.hpp`
- Implementations appended: `TextInputValChecker::Create*()` factory methods, `TextInput::CheckValid()`

### LOW RISK

#### `scripts/flatpak/com.orcaslicer.OrcaSlicer.yml` (+1 word) and `tests/CMakeLists.txt` (+3) — the `libvgcode_tests` suite
Helio adds a test suite upstream does not have, `tests/libvgcode/` (target
`libvgcode_tests`, the warpage-value tests from #126). Registering it takes a hunk in
**two** upstream files, and dropping either one breaks CI in a different way:

- `tests/CMakeLists.txt`: `add_subdirectory(libvgcode)`, guarded by
  `if (TARGET libvgcode)`. Without it the suite is never built or run anywhere.
- The Flatpak manifest's `test-commands:` builds test targets **by name**, and
  `libvgcode_tests` is appended to that list. Without it, both `Flatpak … / Flatpak Unit
  Tests` legs fail with `libvgcode_tests_NOT_BUILT (Not Run)` (3010/3011 passed), because
  ctest still registers the suite from the CMake hunk above. That is how this hunk was
  found on #126.

**This is a permanent hunk, not a backport.** The *Temporary backports* section below
says to take upstream's whole version of this manifest at the next sync. Do that, then
**re-append `libvgcode_tests`** to the target list. If you forget, the Flatpak test legs
fail loudly with the `NOT_BUILT` line above, so this cannot drop silently. Any future
Helio-only test suite needs the same two hunks.

#### `src/libslic3r/AppConfig.cpp` (+25)
- **Appended** defaults block in `set_defaults()`: `helio_api_url`, `enable_helio_processing` (defaults to `false`), `helio_api_china`, `helio_api_other`, `helio_residual_stress_enabled` (defaults to `true`; replaces `helio_warping_analysis_enabled`, which every earlier build wrote as `false` into the shared config, so a changed default on that key would reach fresh installs only), `helio_first_time_tutorial`. `helio_multimaterial_enabled` was removed when V3 became the only path

#### `src/libslic3r/PrintBase.hpp` (+1)
- Added `bool is_helio { false }` to `SlicingStatus` struct

#### `src/libslic3r/PrintConfig.cpp` (+21)
- Appended 3 config definitions: `helio_printer_id` (string), `helio_initial_room_air_temp` (float), `helio_layer_threshold` (float)

#### `src/libvgcode/include/PathVertex.hpp` (+4)
- Appended 3 floats to `PathVertex` struct: `thermal_index_mean/min/max`
- Then appended `warpage_risk` and `warpage_hull_shrinkage` — **5 appended floats in total**.
  The TI three default to `-200.0f` and use a `< -100.0f` sentinel; the two warpage values
  default to `NAN` and use `std::isnan()`. Do not unify these — the TI sentinel is a real value
  in the palette range
- Hull shrinkage deliberately uses the same green-to-red sequential palette as the residual
  stress index. Do not restore the former dark palette during an upstream sync

#### `src/libvgcode/include/Types.hpp` (+2)
- Appended 3 enum values to `EViewType`: `ThermalIndexMean`, `ThermalIndexMin`, `ThermalIndexMax`
- Then `WarpageRisk` and `WarpageHullShrinkage` — **5 in total, all inserted before `Tool`**
- Inserting before `Tool` shifts the numeric value of `Tool` and `COUNT`. That is safe
  today because `EViewType` is never serialized — it appears nowhere in `src/libslic3r/`
  and no `AppConfig` key stores it. If upstream ever starts persisting the view type,
  this becomes a migration concern

#### `src/slic3r/CMakeLists.txt` (+12)
- Appended 12 source file entries (6 hpp + 6 cpp for Helio files), including
  `Utils/HelioSupportData.{cpp,hpp}` and `Utils/HelioRetryPolicy.{cpp,hpp}`

#### `src/slic3r/GUI/WebGuideDialog.cpp` (+7)
- Added `#include "slic3r/Utils/HelioDragon.hpp"`
- `GuideFrame::SaveProfile()` writes `region` directly (a second setter alongside
  Preferences), so it calls `HelioQuery::invalidate_support_data_for_endpoint_change()`
  when the region actually changed — otherwise catalogs from the previous endpoint
  survive a wizard-driven region switch

#### `src/slic3r/GUI/GLCanvas3D.cpp` (+2/-2)
- Null-guard fix: added `get_notification_manager()` null check in existing condition.
  This is now the **only** Helio content in this file.
- **The `force`-flag plate-toolbar workaround was removed at the v2.5.0 sync, because
  upstream wrote a real fix for the same bug.** Kept here as the worked example of
  Rule 15 in the other direction — retiring a Helio patch once upstream supersedes it.

  The bug: `IMToolbar::is_render_finish` is set at the end of every plate-toolbar
  render and was only cleared by `set_enabled(false)` (i.e. when the preview panel is
  left), so a refresh requested while the preview was already showing got dropped.
  The Helio completion path never leaves the preview panel (`select_tab_silent()`
  uses `ChangeSelection`), so plate items stayed stuck with whatever textures they
  had when `on_idle` first built them — none, if that happened before the thumbnails
  were rendered — and the plate preview rendered black forever. Helio's fix added a
  `force` parameter and passed `force = true` from the explicit refresh entry points.

  Upstream v2.5.0 replaced that with a dirty-flag mechanism:
  `Plater::{mark,clear,is}_plate_toolbar_image_dirty()`, marked from `PartPlate.cpp`
  and `Jobs/FillBedJob.cpp` and consumed inside
  `_update_imgui_select_plate_toolbar()`, which now re-renders the thumbnails itself
  when the flag is set. It also deleted both of Helio's call sites —
  `GLCanvas3D::update_plate_thumbnails()` (whose only caller was already commented
  out) and the plate-toolbar block in `on_set_focus()`. Keeping the `force` flag on
  top would have been a divergence front-running a fix upstream already shipped, so
  the sync took upstream's and dropped the parameter.

  Net effect: **`GLCanvas3D.hpp` is now byte-identical to upstream and is no longer a
  touchpoint at all** (it is kept in the list below only as a pointer to this note).
  If the black-plate-preview symptom ever returns, the thing to check is whether the
  Helio completion path marks the toolbar image dirty — not to reinstate `force`.

#### `src/slic3r/GUI/GLToolbar.cpp` / `.hpp` — no longer touchpoints
- Byte-identical to upstream since #207 removed the unused `EVT_GLTOOLBAR_ACTION_HELIO` event.

#### `src/slic3r/GUI/Selection.cpp` (+3/-1)
- Shutdown guard: wrapped `handle_sidebar_focus_event` call in `is_closing()` + null checks.
- v2.5.0: upstream added its own `is_closing()` early return for the same
  use-after-free. The sync took upstream's shape and kept only the extra pointer
  guard, which still covers `plater()` / `canvas3D()` being null outside shutdown.

#### `src/slic3r/GUI/Widgets/SwitchButton.cpp` (+469)
- **Appended** entire `CustomToggleButton` class + `ExpandButtonHolder` class (no upstream entanglement)

#### `src/slic3r/GUI/Widgets/SwitchButton.hpp` (+96)
- **Appended** declarations for `CustomToggleButton`, `ExpandButtonHolder`, `wxEXPAND_LEFT_DOWN` event

#### `localization/i18n/list.txt` (+3) and `localization/i18n/OrcaSlicer.pot` (generated) — #108
- `list.txt` names the sources `scripts/run_gettext.sh` passes to `xgettext`. A file not on it
  contributes nothing to the `.pot`, so its `_L` / `_u8L` strings stay English in every locale.
- Helio adds three lines after `src/slic3r/GUI/ReleaseNote.hpp`: `HelioReleaseNote.cpp`,
  `HelioHistoryDialog.cpp`, `src/slic3r/Utils/HelioDragon.cpp`. Keep them at every sync, and
  add any new Helio source that uses `_L` / `_u8L`.
- `OrcaSlicer.pot` is generated. On a conflict, take upstream's `list.txt`, re-add the three
  lines, and run `./scripts/run_gettext.sh --full` — do not hand-merge the `.pot`.

## Conflict Resolution Rules

### Rule 1: Helio-Only Files
Never touched by upstream. If they appear in conflicts, something went very wrong — flag for human review.

### Rule 2: Appended Code (Low Risk)
Files where Helio code is appended at end: `SwitchButton.cpp/hpp`, `AppConfig.cpp`, `CMakeLists.txt`, `PrintConfig.cpp`, `PartPlate.cpp`, `TextInput.cpp/hpp`, `BackgroundSlicingProcess.hpp`.
- Usually conflict-free
- If upstream reformatted the file, just re-append the Helio block
- If upstream added entries to the same list (e.g., CMakeLists), merge both additions

### Rule 3: Interleaved Code (Critical/High Risk)
Files where Helio code is inserted within upstream functions: `Plater.cpp`, `MainFrame.cpp`.

**Plater.cpp rules:**
- Preserve ALL `EVT_HELIO_*` event definitions and bindings
- Preserve ALL `helio_*` member variables in `Plater::priv`
- The `restart_background_process()` helio insertions are at two specific locations — find the `background_process.start()` calls and re-insert before them
- The large handler block goes after `on_slicing_completed()` — find that function and insert after it
- If upstream renamed `get_slice_result()`, update Helio calls to match
- If upstream added parameters to functions Helio calls, add defaults
- Keep the `wxGridSizer(2)` project-filaments sidebar (`sizer_filaments`); do not restore
  upstream's `// BBS: filament double columns` box-sizer layout (#186, see the Plater.cpp entry)
- `Plater::~Plater` is Helio's and must stay **below** the complete `Plater::priv`
  definition — it stops the Helio background thread and resets `p` before
  `~wxWindow()` runs `DestroyChildren()`. v2.5.0 added an upstream
  `Plater::~Plater() = default;` high up in the file, and the merge kept both with
  no conflict. See Rule 16; `= default` there reintroduces a use-after-free

**MainFrame.cpp rules:**
- `ExpandButtonHolder` creation goes in `create_side_tools()`
- "Slice with Helio" button goes in the slice dropdown creation
- "Helio History" menu item goes in Help menu
- All guarded by `enable_helio_processing` config check

### Rule 4: Switch Statement Cases
Files: `GCodeViewer.cpp`, `ViewerImpl.cpp`.
- Add `ThermalIndexMean/Min/Max` and the 2 `Warpage*` cases alongside upstream's existing cases
- If upstream reordered `EViewType` enum, match new order
- If upstream added new view types, ensure TI and warpage cases don't conflict
- Each simulation view type needs a case in **four** places, and a conflict resolution that
  restores three of them leaves no compiler error: `get_vertex_color()`,
  `get_color_range()`, `set_color_range_palette()` (all `ViewerImpl.cpp`) and the legend
  title switch in `GCodeViewer.cpp::render_legend()`. Grep for one of the view-type names
  and confirm you get all four before calling a resolution done
- **Every range view returns the travel colour for travel moves** —
  `if (v.is_travel()) return get_option_color(move_type_to_option(v.type));` comes *first*,
  before the no-data sentinel test. Omitting it does not fail to compile; travels just
  render `DUMMY_COLOR`, which is also what a data-less extrusion renders, so the two become
  indistinguishable. This was a real defect in the warpage cases, fixed on #126

### Rule 5: Positional Initializer Lists
File: `LibVGCodeWrapper.cpp`.
- 4 `PathVertex` aggregate initializations have `thermal_index_mean/min/max` plus
  `warpage_risk` and `warpage_hull_shrinkage` appended — **5 trailing floats each**
- If upstream changes `PathVertex` struct layout, these MUST be reordered to match
- If upstream switches from aggregate to designated initializers, convert accordingly
- Because all 5 are the same type, a wrong order or a dropped value compiles cleanly and
  corrupts the visualization silently. Verify against `PathVertex.hpp` field-by-field;
  matching the *count* is not enough

### Rule 6: Modified Function Signatures
Files: `NotificationManager.hpp/cpp`.
- `set_slicing_progress_began(bool is_helio = false)` — preserve default parameter
- `set_slicing_progress_percentage(..., bool is_helio = false)` — preserve default parameter
- If upstream adds its own parameters, add `is_helio` after them with default

### Rule 7: Struct Member Additions
Files: `GCodeProcessor.hpp`, `PathVertex.hpp`, `Types.hpp`, `PrintBase.hpp`.
- Members are appended to existing structs — low conflict risk
- If upstream reorders the struct, append Helio members at the end of the new layout

### Rule 8: Include Ordering
Helio includes go after the last upstream include in the same category:
- `#include "../Utils/HelioDragon.hpp"` — after other Utils includes
- `#include "HelioReleaseNote.hpp"` — after other GUI includes
- Standard library includes (`<thread>`, `<sstream>`) — with other standard includes

### Rule 9: Never Remove
Any line containing these identifiers must be preserved:
`helio`, `Helio`, `HELIO`, `thermal_index`, `ThermalIndex`, `HelioPlateResult`, `HelioQuery`, `HelioBackgroundProcess`, `HelioCompletionEvent`, `helioadditive`, `EVT_HELIO`, `EVT_GLTOOLBAR_ACTION_HELIO`, `SupportDataCatalogStore`, `SupportDataAvailability`, `SupportDataLoadState`

### Rule 10: API Renames
If upstream renames functions that Helio calls, update Helio code to use the new name:
- `get_slice_result()` → used in `on_helio_processing_complete()`
- `get_partplate_list()` → used throughout Helio handlers
- `get_notification_manager()` → used for error/progress notifications
- `restart_background_process()` → contains interleaved Helio code
- `set_slicing_progress_percentage()` → signature modified by Helio

### Rule 11: Branding & Distribution Docs (keep `--ours`)
`README.md` is deliberately rebranded for the Helio fork ("Helio Orca Slicer",
downloads point at the **Helio** releases page, assets are `Helio`-prefixed).
Upstream frequently "improves" install docs, but those improvements point at
**upstream's** distribution channels — which do **not** serve Helio:
- Flathub `com.orcaslicer.OrcaSlicer` — Helio is **not** published on Flathub.
- AppImage / release links to `github.com/OrcaSlicer/OrcaSlicer/releases` — Helio
  ships from `github.com/Helio-Additive/OrcaSlicer/releases` with `Helio`-prefixed
  asset names.

So for `README.md` conflicts (and any other branding/distribution/marketing copy),
**keep the Helio side (`--ours`)** unless a change is genuinely branding-neutral.
Do **not** blanket "take upstream" on docs the way you would for upstream-owned
data files (e.g. `resources/profiles/*.json`). If upstream adds a genuinely useful
branding-neutral note, port just that note into the Helio wording by hand.

### Rule 12: Inherited Workflows (classify, don't edit or delete)

Upstream ships **repo infrastructure**, not just slicer code — workflows, bot
integrations, and dependencies on external services (Claude, Statsig, Cloudflare
R2, WinGet). Every sync pulls all of it in. Some of it cannot work here (it needs
credentials only upstream has); some of it should not run here (it targets
**upstream's** distribution channels). Rule 11 is the README-shaped instance of
this; Rule 12 is the general case.

`.github/helio-workflows.yml` records a decision for **every** workflow in the
repo, and `helio-workflow-inventory.yml` fails a PR that introduces one nobody
has classified, or that adds an undeclared dependency on a secret or repo
variable. So a sync that brings in new infrastructure cannot merge silently.

**When a sync adds or changes a workflow:**
1. The inventory check fails with `E1` (unclassified) or `E4` (undeclared
   dependency). That is working as intended — it is asking for a decision.
2. Add or update the entry. Fill in `reason` properly; it is the decision record
   the next person reviewing a sync will read.
3. If the workflow should **not** run here, set `status: disabled` and disable it
   at the repo level via the Actions API. **Do not edit or delete the file.**

**Why not just delete it.** Deleting an upstream-owned file means a
`modify/delete` conflict on every future sync that touches it; editing it means a
content conflict. Disabling via the API leaves the file byte-identical to upstream
forever and carries zero conflict surface. Encode fork policy in Helio-owned
files, never inside files upstream owns.

**Known live hazard — `winget_updater.yml`.** It triggers on
`release: [released]` with **no repository guard** and publishes to
`identifier: SoftFever.OrcaSlicer`, upstream's public WinGet package.
`helio-release.yml` creates stable releases with `draft: false` and
`prerelease: false`, so cutting one fires this workflow and it attempts to push a
Helio build to upstream's WinGet entry under a `helio-v*` tag. The only thing
preventing that today is `WINGET_TOKEN` being unset — which is a reason **not** to
treat "missing secret" as a harmless condition to paper over.

Its manifest entry is `disabled`: Helio does not publish to WinGet, and there is
no configuration of this workflow that is correct on this fork. **That entry
records the intent but does not enforce it** — the Actions-API reconciler does not
exist yet, so the workflow is still enabled at the repo level. Until someone turns
it off under **Settings → Actions**, an unset secret is the only control, and
setting `WINGET_TOKEN` for any unrelated reason would arm the publish path without
a code change. Do this by hand before cutting the next stable release.

**Secret-presence (`W3`) reads names, never values.** The check needs to know
which secrets exist on the repo, and the obvious way to answer that —
`${{ toJSON(secrets) }}` — serialises every secret name *and value* into the
runner environment. On a `pull_request` run that environment belongs to a job
executing the PR's own copy of the validator, so anyone who can open a branch
could rewrite the script to exfiltrate the lot. Instead the workflow splits in
two: the `inventory` job holds no credentials and runs on every event, and a
separate `secret-presence` job — excluded from `pull_request` — reads secret
**names** from the Actions secrets REST API, which never returns values. Apply the
same rule to anything added here later: never hand a credential to a job that
executes pull-request-controlled code.

### Rule 13: Profiles are taken verbatim from upstream (never merged)

`resources/profiles/**` is **upstream data**. Helio has never customised it —
every commit that has ever touched that tree is an upstream sync. So the sync
workflow does not merge profiles at all; after each merge it overwrites the whole
tree with upstream's:

```bash
rm -rf resources/profiles
git checkout "$SYNC_REF" -- resources/profiles
git add -A resources/profiles
```

**Do not hand-resolve a conflict under `resources/profiles/`.** If you are
resolving a sync by hand, run the three lines above instead. A conflict there can
only produce damage, because there is no Helio content to preserve.

**Why, concretely.** Both known profile divergences were created by resolution,
not by intent:

- `Anycubic.json` was hand-resolved and came out with its JSON keys **reordered**.
  The content was semantically identical to upstream — verified by parsing both
  and comparing — but the 2468-line textual diff then conflicted again on *every*
  subsequent sync. It appears in the conflict list of issues #88, #92 and #94:
  three resolutions, each one creating the next.
- A resolution failed to propagate an upstream **deletion**, leaving three
  `Anet A8 Plus` files that Helio shipped and upstream did not — a genuine
  product-level parity break.

Overwriting makes profile conflicts structurally impossible and guarantees
profile parity by construction. It also means upstream's own CI has already
validated the exact tree Helio ships, which is why `check_profiles.yml` is left
inert here rather than being wired to the parity branch (see below).

**The `rm -rf` is load-bearing.** `git checkout <ref> -- <path>` adds and updates
files but never deletes them, which is exactly how the stale Anet files survived
several syncs.

**If Helio ever needs a fork-specific profile**, this step must grow an exception
path first — as written it will silently discard such a change. That is the one
assumption Rule 13 depends on, and it is worth re-checking before adding any
Helio printer or filament definition.

#### Why `check_profiles.yml` / `check_locale.yml` stay inert

Both are upstream workflows whose `pull_request` triggers are filtered to
`branches: [main]`. This fork's base is `orca-latest-parity-bambu`, so **neither
has ever run here** — a branch rename silently disabled them.

They are deliberately left that way. The value of profile validation on a fork is
catching damage introduced *by the merge*; Rule 13 removes the merge, so upstream's
own CI already covers the exact tree. Wiring them up means adding a branch name to
an upstream-owned file, and `build_all.yml` shows what that costs: Helio added its
branch there, and it now appears in the conflict list of **8 of 13** sync issues.

Both still have `workflow_dispatch`, so either can be run by hand against a sync
branch if a specific sync warrants it.

**A second, independent reason not to flip that branch filter.** Rule 13's argument
is about *cost* — editing an upstream-owned file buys a conflict on every future
sync. But `check_profiles.yml` would also simply **fail today** if it were wired up,
on data nobody here wrote. It downloads the **nightly** validator built from upstream
`main`, while this fork is pinned to the v2.4.2 release, so the validator rejects keys
that were valid at v2.4.2 and removed later. Run against the parity branch:

```
error: resources/profiles/Qidi/process/fdm_process_n_common.json contains incorrect keys:
       machine_prepare_compensation_time, which were removed
error: resources/profiles/Qidi/machine/fdm_qidi_x3_common.json contains incorrect keys:
       filament_dev_ams_drying_*, ... which were removed
Validation failed
```

Both key families are absent from this fork's own `PrintConfig.cpp`, and `git log` on
both files shows only upstream-sync commits — this is inherited version skew, not
Helio drift. So enabling it unchanged would red-light every profile PR on day one, on
top of the conflict cost. Pinning the validator to the matching release, or scoping
validation to changed vendors, would have to come first.

`scripts/orca_extra_profile_check.py` **does** pass on the parity branch today
(0 errors, exit 0), so that half could be enabled independently of the validator.

### Rule 14: Inherited CI Trigger Filters (branch & path)

The *reachability* complement to Rule 12: the manifest records whether an inherited
workflow **should** run here, this rule covers whether it **can**.

Upstream workflows are written for **upstream's** branch layout: they gate on
`branches: [main]` (plus `release/*`). This fork's release branch is
`orca-latest-parity-bambu`, so an inherited workflow is **silently inert here**
unless someone adds that branch to its filter. Nothing fails — the workflow simply
never starts, which is far harder to notice than a red check. Rule 13's
`check_profiles.yml` / `check_locale.yml` / `check_profiles_comment.yml` are the
worked example; that inertness was discovered, not chosen.

When a sync adds or edits a workflow with a `pull_request` / `push` trigger, check
both filters:

| filter | failure mode if wrong |
| --- | --- |
| `branches:` | workflow never runs on this fork's PRs at all |
| `paths:` | workflow never runs for the file types you care about |

**`paths:` is evaluated before any job-level `if:`.** This matters for the
`ready-to-build` opt-in on `build_all.yml`: a label cannot start a workflow that the
path filter excluded, so a profile-only PR carrying `ready-to-build` produced no build
at all until `resources/**` and `localization/**` were added to the `pull_request`
`paths:` list (they were already in the `push` list — the asymmetry was the bug).

Note the two rules pull in opposite directions on the same question, and the
difference is **who owns the file**. Rule 12 says don't edit an upstream-owned
workflow to make it reachable, because the edit conflicts on every sync. Rule 14 says
an unreachable workflow is a silent hole. Where both apply, the reachability fix is
worth its conflict cost only when the workflow does something no Helio-owned file
could do instead — `build_all.yml` qualifies (it is the build), `check_profiles.yml`
does not (Rule 13 already guarantees profile parity by construction).

### Rule 15: Upstream code defects are upstream's (do not patch them here)

Rules 11, 12 and 13 each say "upstream owns this, do not diverge" about one asset
class — branding docs, workflows, profiles. **The same answer applies to upstream
source code, and this rule says so explicitly**, because its absence is what let
PR #116 get opened: a two-line patch to `src/libslic3r/Print.hpp`, which is
upstream code carrying an upstream bug that upstream had *already fixed*.

**This fork maintains Helio code.** A defect in a file Helio has never touched is
not ours to fix, however well diagnosed and however small the patch looks.

**The cost is not the two lines, it is the divergence.** Rule 12's argument
applies verbatim: a local edit to an upstream-owned file has to be reconciled at
every future sync, forever. It also silently adds a Helio touchpoint to the map
below that nobody decided to take on. Paying that indefinitely to front-run a fix
upstream has already written — and will deliver on its own with the next sync — is
a bad trade even when the patch is correct.

**The test — ask git, not the map.** The touchpoint map below is a hand-maintained
snapshot and it drifts; treating it as the authority fails in both directions,
and one of them is dangerous (a file Helio has since changed, missing from the
map, gets disowned as upstream's). Ask the tree instead, against the upstream
release this branch is synced to (`version.inc` names it):

```bash
# SoftFever/OrcaSlicer. --force, or a retagged release leaves a stale local tag.
git fetch upstream --tags --force || { echo "tag fetch failed — baseline may be stale" >&2; exit 1; }
VER=$(sed -n 's/.*SoftFever_VERSION[[:space:]]*"\([^"]*\)".*/\1/p' version.inc | head -1)
SYNCED=""
for cand in "v$VER" "$VER"; do                  # upstream tags both forms
  # Must exist upstream *now*: --force updates a moved tag but never removes one
  # upstream deleted, so a local leftover would otherwise answer the question.
  git ls-remote --exit-code --tags upstream "refs/tags/$cand" >/dev/null 2>&1 || continue
  if git rev-parse -q --verify "refs/tags/$cand^{commit}" >/dev/null; then
    SYNCED="refs/tags/$cand"; break          # carry the verified ref, not the name
  fi
done
[ -n "$SYNCED" ] || { echo "no upstream tag for $VER — see the baseline caveats below" >&2; exit 1; }

# --ignore-cr-at-eol is load-bearing, not tidiness. See the caveat below.
git diff --ignore-cr-at-eol --stat "$SYNCED" HEAD -- <file>   # empty? no Helio content*
git diff --ignore-cr-at-eol        "$SYNCED" HEAD -- <file>   # non-empty? read the hunks
# * not byte identity — rerun both without the flag if the symptom could be
#   line-ending-sensitive. See the caveat below.
```

**Line endings defeat this test silently, and `git blame` with it.** Without
`--ignore-cr-at-eol` the diff can report a file Helio has barely touched as
rewritten end to end, which reads as "all of it is ours" — the precise conclusion
Rule 15 exists to prevent. Upstream ships some files CRLF; where a Helio commit
normalised one to LF, **every** line differs. Measured on the branch today:

| `.github/workflows/build_all.yml` vs `v2.4.2` | reported delta |
|---|---|
| `git diff` (the old command above) | 297 insertions, 269 deletions — the whole file |
| `git diff --ignore-cr-at-eol` | 76 insertions, 48 deletions — the real Helio delta |

**Ordinary `git blame` fails the same way, and `-w` only half-repairs it.** The
normalising commit rewrote every line, so plain blame names that commit's author —
a Helio author — for upstream's content:

```bash
$ git blame    -L 133,133 .github/workflows/build_all.yml
aa9c1e368 (Priyesh 2026-03-25 133)   os: ${{ vars.SELF_HOSTED && ... || 'macos-14' }}
$ git blame -w -L 133,133 .github/workflows/build_all.yml   # -w ignores whitespace
^d0e90c94 (Priyesh 2026-03-12 133)   os: ${{ vars.SELF_HOSTED && ... || 'macos-14' }}
```

`-w` does see through the normalisation — it moves off `aa9c1e36` — so "no flag can
recover the attribution" would be wrong. **It still does not answer the ownership
question**, for two reasons that `-w` cannot touch:

- **Blame answers "which commit last touched this line", not "whose content is
  this".** A Helio commit that moves, re-indents or re-wraps an upstream line owns
  the line by blame and owns none of it by Rule 15.
- **The answer depends on clone depth.** In a shallow clone blame bottoms out at the
  graft boundary and attributes everything there — the `^` on `d0e90c94` above marks
  exactly that, in a 51-commit shallow checkout. The same command in a full clone
  returns something else.

So blame is a lead, never the verdict. **Settle ownership with the hunk diff above.**
Worked example, the one this caveat exists for: the `macos-14` runner label at
`:133`/`:144` blames to a Helio commit and is upstream's own line, byte-identical at
`v2.4.2:.github/workflows/build_all.yml` `:110`/`:121`, and present in **no** Helio
hunk once CRs are ignored.

**What `--ignore-cr-at-eol` costs: it also hides a Helio line-ending change, and that
one *is* ours.** The flag ignores carriage returns at end of line, so empty output
means "equivalent apart from trailing CRs" — **not** byte-identical. If the Helio
delta in a file *is* the line endings, this command disowns it, and a line-ending
change is squarely the "caused by a Helio hunk" half of Rule 15 rather than an
upstream defect. It is not hypothetical damage; CRLF in a shebang is unrunnable:

```bash
$ git diff --stat                   HEAD~1 HEAD -- s.sh   # 1 file changed, 2 ins, 2 del
$ git diff --stat --ignore-cr-at-eol HEAD~1 HEAD -- s.sh   # (empty)
$ ./s.sh
./s.sh: cannot execute: required file not found
```

So: `--ignore-cr-at-eol` for the ownership question, and **the unfiltered diff as
well** whenever the symptom could be line-ending-sensitive — a shell or Python
script, a shebang, a file some code parses line by line, a checksum or signature
mismatch, or "works upstream, fails here" with no visible difference.

Scope of the trap, measured rather than assumed: across all 104 files that differ
from `v2.4.2`, `build_all.yml` is the **only** one where the two commands disagree,
and no file is a pure line-ending diff. So this is a single known case today — but
a sync can normalise another file at any time, which is why the flag belongs in the
command and not in a footnote.

**Before concluding "ours", check whether upstream has already fixed it.** Rule 15's
cost argument is about front-running a fix upstream has written, so the cheap check
is whether a release *newer* than our baseline already carries it:

```bash
git show "refs/tags/<newer-release>:<file>" | grep -n "<the line>"
```

Worked example, the one that prompted this caveat: `build_all.yml`'s dead `macos-14`
label (#147) is already `macos-15` upstream in **both** `v2.5.0` and `v2.5.1`. It
needs no patch here at all — it arrives with the sync, which is PR #151. A local fix
would have bought a permanent divergence in an upstream-owned file to deliver a
change already written and already waiting in the queue: #116's mistake exactly.

**Try both tag forms, and verify the tag resolves.** Upstream does not prefix its
tags consistently, so `helio-upstream-sync.yml` resolves its own baseline with a
`for cand in "v$VER" "$VER"` loop — this command mirrors that. Assuming
the `v` prefix makes the check die on an unprefixed release. Bailing out when
neither form exists is the point: a baseline that does not resolve must stop the
check, not silently downgrade it to "everything differs, therefore ours".

**A tag that resolves is still only an expectation.** Tags are mutable pointers,
so `version.inc` naming a release says what we *expect* to hold, never what we *do*
hold. If upstream retags that release onto a commit we never synced, the lookup
succeeds and every upstream change between the two commits reads as a Helio
difference — the rule would authorise exactly the divergence it exists to prevent.
Demonstrated on a synthetic upstream: before a retag the diff reports the one Helio
file; after, two, the extra one purely upstream's. **A retagged release is listed
below with the other cases where the tag is the wrong baseline**, along with the two
records that do preserve the sha the tag has moved away from.

There is no ancestry check available to catch this automatically here, and it is
worth saying why, because the obvious guard looks correct and is not.
`helio-upstream-sync.yml` validates its own candidates with
`git merge-base --is-ancestor`, but it runs that against the *upstream* commit it
is about to merge, not against our branch. Our branch cannot answer it: sync PRs
are squash-merged, which discards upstream ancestry — the very reason the
merge-base graft exists. Measured on `orca-latest-parity-bambu` today: the tree holds
v2.4.2's content, `git merge-base --is-ancestor refs/tags/v2.4.2 HEAD` is **false**,
and an `--is-ancestor` gate would therefore reject every baseline and the check would
never run. Content matches; ancestry does not. Do not add that guard.

A merge base does still **exist** — the two are different claims and conflating them
misleads anyone diagnosing an inflated conflict set. `git merge-base v2.4.2 HEAD`
returns `d6761fedc6` (2026-03-06), an upstream commit from the v2.3.2-rc2 era: the
squash discards the *recent* shared ancestry, so the base falls back past it to the
last commit both sides still agree on. That is the same fallback the graft section
below describes as the cause of the 7,876-file explosion, and it is why the graft is
needed rather than evidence that ancestry is unavailable.

**Beware measuring this in a shallow clone.** A truncated history makes
`git merge-base` return empty, which reads as "no common ancestor" and is an artifact
of the clone, not a property of the repository. Check `git rev-parse
--is-shallow-repository` before trusting a negative answer here; this file previously
asserted "no merge-base" on exactly that mistake.

**Never add `--prune-tags` here.** It is the obvious companion to `--force` — the
flag that *does* remove local tags upstream has deleted — and it would destroy
this fork's own state. `helio-last-synced` and `helio-last-synced-main` exist only
here, never upstream, so a prune deletes them: verified on a synthetic clone where
`--tags --force --prune --prune-tags` left `v1.0` alone and took **both** Helio
tracking tags with it. That is why the deletion case is handled with a read-only
`git ls-remote` check per candidate instead. Same shape as the ancestry guard
above — the reasonable-looking fix is the destructive one.

**Fetch with `--force`, and stop if the fetch fails.** Plain `git fetch --tags`
refuses to move a tag that already exists locally — it reports
`! [rejected] … (would clobber existing tag)` and leaves the old commit in place.
So if upstream retags a release, a repo that fetched the earlier tag keeps
diffing against it, and the ownership verdict is computed from a baseline that no
longer exists upstream. Both `helio-upstream-sync.yml` and `helio-upstream-watch.yml`
already fetch `--tags --force`; this command matches them. The rejection does exit
non-zero, so the guard catches it — without one the script runs on regardless and
answers from whatever stale tags happen to be local, which is the wrong-baseline
failure this rule exists to prevent.

**A `v*` tag is not proof of upstream provenance — enumerate from
`refs/upstream-tags/`.** `git tag -l 'v*'` lists the union of upstream's tags and
this fork's own, and the fork really carries four `v*`-shaped tags
(`v2.3.0.1-rc1`/`rc2`/`rc3`, `v2.3.1-rc1`). The documented fork convention is
`helio-v{version}`, which would not collide — but those four tags *are* the
convention being broken, so it enforces nothing. `helio-upstream-sync.yml`
therefore mirrors `refs/tags/*` into `refs/upstream-tags/*` with a second fetch
and enumerates from the namespace (`helio-upstream-watch.yml` does the same
**once #157 lands** — on the current release branch it still reads `git tag -l`) —
**and resolve the chosen name through the namespace too**, never by bare name
(see the paragraph below; an earlier revision of this one said bare-name
resolution was safe because the two namespaces hold the same tags, and that is
false). Note what the namespace buys and what it does not: it makes
*enumeration* provenance-safe, so a tag that survives it is upstream's. It is
not a substitute for ancestry when the question is "is this commit in upstream's
history" — and conversely, ancestry is not a substitute for it, which is the
constraint #170 hands #158 (#170 → #158: version order cannot tell provenance).

**Resolve a chosen tag through the ref that produced its name.** Selecting from
`refs/upstream-tags/` and then resolving the bare name re-opens the hole the
namespace closes: `git fetch --tags --force` replaces a fork-local tag only when
upstream's tag of that name exists during that fetch, so a name upstream
publishes between the two fetches leaves `refs/tags/<name>` on the **fork's**
commit while the namespace holds upstream's. In `helio-upstream-sync.yml` that
ref is what `git merge` merges and what the Rule 13 profile overwrite
(`git checkout "$SYNC_REF" -- resources/profiles`) reads, so the consequence is a
fork commit merged and fork profiles imported under an upstream release name.
Keep a separate bare-name variable for display, branch naming and commit
messages.

**"Stable" means neither `-` nor `_` before the suffix.** The prerelease
exclusion that separates releases from prereleases accepts `[-_]`, because
upstream's older tags use an underscore (`v1.4.0_beta1`, `_beta2`, `_beta3` are
all real) and a hyphen-only test reads those as *stable*. The same expression
lives in three places with no shared source — the sync's target selection,
`PRERELEASE_RE` in `scripts/helio/upstream_content.sh`, and the watch digest's
stable-tag lookup — and they must change together: the sync's copy picks the
target, `PRERELEASE_RE` keeps `base_below`'s walk inside one release family, and
the watch's copy is what the digest labels **sync target**. `prerelease_re_drift`
in `scripts/helio/test_sync_noop_guards.py` pins the three as byte-identical and
a companion check pins the pattern's behaviour on upstream's real tag shapes,
including that the legacy **stable** names (`v1.1.0.14-sf`, `v1.0.10.05`) are not
swept up by the wider separator class.

**`--stat` answers the first question, the patch answers the real one.** A diffstat
shows *whether* the file differs, which settles the empty case for **content** — no Helio
content in it, so a content defect is not ours, stop. (Not byte identity, and so not the
line-ending case: see the caveat above.) It cannot settle the non-empty case, because ownership
turns on **where** the defect sits, and a file-count tells you nothing about that. Run
the second command and read the hunks. Treating the stat as the whole test is how
"this file differs" quietly becomes "this file is ours", which is the exception this
rule spends a section closing.

**`$SYNCED` carries the verified `refs/tags/` ref, not the bare tag name**, so the
ref that was checked is the ref the diff uses. Verifying `refs/tags/$cand` and then
handing a bare `$cand` to `git diff` makes the verification decorative: git resolves
`refs/` before `refs/tags/`, so a stray `refs/<tag>` answers the ownership question
from a different commit. A same-named *branch* is not the hazard — `refs/tags/`
outranks `refs/heads/` — which is exactly why the bare form looks safe until it
isn't. Same defect as the one fixed in `helio-upstream-watch.yml` (#118).

**Derive the tag, never hardcode it.** `version.inc` names the release this branch
holds, so the command above follows the branch as it advances. A literal tag rots
the moment a sync lands, and it rots in the dangerous direction: compared against
a release older than the one we hold, a file we merely *inherited* from a later
release shows a non-empty diff, reads as Helio-owned, and this rule then waves
through exactly the patch it exists to prevent.

**Empty output means no Helio content in the file** — so a content defect in it is not
ours. It does **not** mean byte-identical: the flag ignores trailing CRs, so a file whose
only Helio delta is its line endings reads as empty here and is still ours (the caveat
above has the shebang demonstration). Non-empty means *something* differs, which
is a prompt to read the diff, **not** by itself proof of Helio ownership: check
whether the hunks are Helio's or upstream changes made after the baseline.

**`version.inc` names a tagged release, so it is the right baseline only for a
tag-mode sync.** Three cases break it, all in the dangerous direction — content we
merely inherited shows as a difference and reads as Helio-owned:

- After a **`main`-mode sync** (`sync_target: main`) the tree holds upstream commits
  newer than any tag, while `version.inc` may still name the last release.
- A **local version bump** landing before the content it names — a case the sync
  workflow already guards against for its own baseline.
- A **retagged release**: upstream moves the tag we synced onto a different commit.
  The name still resolves, so nothing looks wrong, and the whole delta between the
  commit we took and the one the tag now names is attributed to Helio.

When any of these applies, compare against the upstream **commit** the branch
actually holds rather than the tag. Two records may carry that sha — **neither is
immutable**, so check them in this order and treat what you find as evidence rather
than proof:

- **The auto-created `upstream-sync` issue**, whose resolution steps embed the
  literal sha as `git merge <sync_sha>` — and, when a graft was needed, the previous
  upstream commit as well. Issue #98 is the worked example: it names
  `8500fcdccaa10b5099ac20d252af3a7c560046f1` for v2.4.2 (verified to match what
  `refs/tags/v2.4.2` resolves to) and `19db9aa9c…` as that sync's graft base. **The
  best route available today — but conditional, not durable.** The issue is deduped
  by a title built from the tag (`Upstream sync failed: <tag> (merge conflicts)`) and
  a later run that matches that title **overwrites the body** with its own sha. The
  key is the tag, which is precisely what a retag moves: sync `v2.4.2` from A and the
  issue holds A; upstream retags `v2.4.2` to B; the next conflicting run for `v2.4.2`
  finds that same open issue and replaces A with B. In the one scenario this fallback
  exists for, it can erase the answer it was holding. Read it **before** re-running a
  sync for that tag, and copy the sha somewhere immutable if it matters.
- **A clean sync's own commit** — with two caveats that currently make it the weaker
  route. The workflow squashes the sync branch with
  `-m "Squashed single-commit sync of upstream ${SYNC_REF} (${SYNC_SHA})."`, so grep
  with `git log --grep='Squashed single-commit sync'`. But:

  **The sha may not be there.** No sync has yet taken the clean path — every one so
  far hit conflicts and was squashed by hand via step 4 below, whose template carries
  the tag only, and those commits reproduce the same opening sentence *without* the
  sha. `ce472ef4` (v2.4.2) and `eaf3cb948e` (v2.4.1) both match the grep and contain
  no sha at all. A matching subject line is not the record; the sha is.

  **And that commit is not on the release branch.** The workflow's commit lives on
  the sync branch, which is then *squash-merged* — mandated, for the verified-
  signatures rule — producing a fresh commit with the release-branch tip as its only
  parent. `ce472ef4` has exactly one parent for this reason. GitHub's squash normally
  copies a single commit's message into the new one, but the merger can edit it
  freely, so survival is a default rather than a guarantee. Once the sync branch is
  deleted, whatever the squash did not copy is gone. Grep the release branch, and if
  the sha is not in the commit you find, go back to the issue.

Two things do **not** answer this, and both look like they should:

- **The resolver's squash commit.** Step 4 of those same issue instructions squashes
  with `-m "Upstream sync: <tag> into <target-branch> (squashed)"` — tag only. So a
  conflict-resolved sync loses the sha at exactly the step where the clean path keeps
  it, and `ce472ef4` (v2.4.2, conflict-resolved) has no sha in its body. The issue is
  the record there, not the commit.
- **The tracking tags.** `helio-last-synced` points at `v2.3.2-rc2` (2026-03-06)
  while the branch holds v2.4.2 — five months and two releases behind, because the
  workflow's token cannot update it. `helio-last-synced-main` is stale the same way.
  Historical markers, never the current baseline.

**Nothing here is immutable**, which is the honest summary: the issue can be
overwritten or deleted, the release-branch commit carries the sha only if a squash
happened to copy it, and the tracking tags are stale. Recording the sha somewhere
that cannot be rewritten is tracked in #120. Until that lands, if the sync predates
these records or they no longer agree, and you cannot establish the baseline
confidently, treat ownership as unresolved and ask — an unresolved answer is
recoverable, a wrong "this is ours" becomes a permanent divergence.

Use the map as a quick first look and for the *why* (it records what each
touchpoint is for), but let the git comparison settle disagreements — **provided its
baseline is sound.** The comparison cannot drift the way a hand-maintained list does:
nobody forgets to update it. But it is only ever as good as the commit it is run
against, and the cases above — a retagged release, a `main`-mode sync, a version bump
landing early — all produce a *confidently wrong* answer rather than an obviously
broken one. Verify the baseline first; where it cannot be established, neither source
settles anything and ownership stays unresolved.

For #116 both agreed: `Print.hpp` appears zero times in the map, and its
blob is byte-identical to `v2.4.2`. The question was answered before the PR was
opened; nothing had told anyone to ask it.

**"But it is breaking our CI" is not an exception.** That was exactly #116's
reasoning: an upstream defect made a test fail intermittently, the red check
blocked a Helio PR, and fixing upstream's code looked like the direct route to
green. The blocker was real; the conclusion did not follow. When an upstream
defect costs us something:

1. Confirm our diff did not cause it. From the PR's branch:

   ```bash
   git fetch helio refs/heads/orca-latest-parity-bambu || { echo "fetch failed — base unknown" >&2; exit 1; }
   git diff --stat FETCH_HEAD...HEAD          # what this fetch just brought, nothing else
   ```

   **Fail closed, and diff `FETCH_HEAD` — not a named ref.** Both hazards here point
   at "nothing of ours changed", which files a regression we caused as inherited and
   then step 3 says not to fix it, so this step must never answer from anything the
   fetch did not just produce.

   Naming the branch is wrong twice over. `helio/orca-latest-parity-bambu` is a
   shorthand git resolves as `refs/<name>` → `refs/tags/<name>` → `refs/heads/<name>`
   → `refs/remotes/<name>`, so a stray `refs/helio/orca-latest-parity-bambu` outranks
   the remote-tracking ref. Spelling out `refs/remotes/helio/…` fixes that and still
   fails, because **the fetch may never write that ref**: if `remote.helio.fetch` is
   restricted — a clone made with `git remote add -t <branch>`, for instance — then
   `git fetch helio orca-latest-parity-bambu` updates only `FETCH_HEAD` and **exits
   0**, so the guard does not fire and a remote-tracking ref left over from some
   earlier, broader fetch quietly supplies the baseline. Verified: with
   `+refs/heads/feature:refs/remotes/helio/feature` configured, that fetch returned 0
   and `refs/remotes/helio/orca-latest-parity-bambu` did not exist afterwards.

   `FETCH_HEAD` is written by the fetch on the line above, so it is neither
   shadowable nor stale. Simpler than the pinned ref, and correct in cases the
   pinned ref is not.

   **Fetch `refs/heads/…`, not the bare branch name.** `FETCH_HEAD` fixes which ref
   answers *locally*; the fetch's **source** argument is a refspec resolved against
   the remote and is separately ambiguous. Give it a bare name and a same-named tag
   on `helio` wins — so `FETCH_HEAD` holds the tag, and the three-dot diff below
   compares against it. Verified on a synthetic remote carrying both:

   ```
   fetch 'orca-latest-parity-bambu'            -> 7b7daf44c6   (the tag)
   fetch 'refs/heads/orca-latest-parity-bambu' -> 2605974be6   (the branch)
   ```

   Both fetches exit 0, so the guard catches neither. Every ref this rule consumes is
   now fully qualified — `refs/tags/` for the ownership baseline, `refs/heads/` here.

   **List everything the branch changed and read it — do not filter by a path
   list.** An allowlist of "build inputs" is the wrong shape here: miss one entry
   and the command prints nothing, the failure is filed as inherited, and step 3
   then says not to fix it — so a regression we actually caused goes unowned. The
   surface is wider than it looks: `src/`, `tests/`, `deps/`, `deps_src/`,
   `resources/`, `cmake/`, `CMakeLists.txt`, `version.inc`, the `build_*.sh` /
   `build_*.bat` scripts, `.github/workflows/build_*.yml`, and `scripts/` all
   reach the built or tested artifact.

   Inherited means the changed files **cannot** affect the artifact — documentation
   and repo metadata that no build or test step reads. Anything else, assume ours
   until shown otherwise.

   "Assume ours" means **look before concluding inherited**, not block or escalate.
   The look is bounded: does the failing job read any of the changed paths? For a
   PR that touched only an unrelated workflow, answering that takes a minute and
   the answer is usually no. Spending that minute unnecessarily is the cost this
   default deliberately accepts, because the opposite error — filing our own
   regression as upstream's, where step 3 then tells everyone not to fix it — is
   the one that leaves a real bug unowned.

   Use the three-dot form: it diffs from the **merge base**, so a release branch
   that moved on after the branch was cut does not show up as changes this PR
   made. Two-dot answers a different question and can implicate a PR that touched
   nothing.
2. Record it as an issue so the next person does not re-investigate it (#115 is
   the worked example), including the upstream commit that fixes it if there is one.
3. Rebuild, or wait for the sync that carries the fix. Do not patch, and do not
   quarantine a test to make it quiet either.

**Do not report it upstream on Helio's behalf** unless doing so serves Helio.
Filing issues or PRs upstream is a maintenance commitment — follow-up, review
rounds, defending the change — and this fork has not taken that on.

**Where this genuinely is ours:** the defect is in Helio code, the defect is in
Helio-owned CI (`.github/workflows/helio-*.yml`, `scripts/helio/**`), or **the
defect sits in a Helio hunk of a shared file — or is caused by one.**

That last one is deliberately about the *hunk*, not the file, and the distinction
does real work. A Helio touchpoint is usually a handful of lines inside a mostly
upstream file: `src/slic3r/GUI/Plater.cpp` is our heaviest at +2319/-182, and it is
still overwhelmingly upstream code. "The file carries Helio changes, therefore the
defect in it is ours" would hand us every upstream bug in every file we have ever
touched — which is the patch this rule exists to prevent, arriving through its own
exception. It would also contradict the diff test above, which says outright that a
non-empty diff is a prompt to read the hunks, not proof of ownership.

So read the hunks and ask where the defect lives. Inside Helio's lines, or produced
by them (an upstream function misbehaving *because* of what we changed) — ours. In a
region byte-identical to upstream, in a file that happens to carry Helio changes
elsewhere — upstream's, and the fact that we edited another part of the same file
does not alter that.

For the hunk test, **map membership is not the qualifier — the diff above
is.** A file can sit in the map having lost its Helio content, because the change
was reverted or upstream absorbed an equivalent one, and the map is not updated
when that happens. Taking the listing as proof would have someone patching
upstream-identical code on the strength of a stale line in a document, which is
the divergence this rule exists to stop. The map says *where to look and what the
touchpoint was for*; `git diff` against the synced baseline says whether it is
still there.

### Rule 16: A clean merge can still duplicate a definition

Every other rule here is about resolving a conflict. This one is about the
opposite: a merge git reports as **clean** that is nevertheless broken, because
git compares *text at locations*, not *symbols*.

**The shape.** Neither side has a definition at the merge base. Upstream adds
one. Helio independently adds one, in a different place in the same file. Both
additions are insertions into unrelated regions, so there is no textual overlap,
no conflict, and no marker — and the merged file now defines the same symbol
twice.

**The worked example (v2.5.0, `Plater.cpp`).** `Plater::~Plater` was undefined at
`v2.4.2`. Upstream v2.5.0 added `Plater::~Plater() = default;` immediately after
the `Plater::priv` class body. Helio had added a real destructor ~5,700 lines
further down. The merge took both, and the build failed with
`redefinition of '~Plater'`.

Helio's had to win, and that part is not a judgement call — it is load-bearing:

```cpp
Plater::~Plater()
{
    if (p) {                                  // stop the Helio background thread
        p->helio_background_process.stop();
        if (p->helio_background_process.m_thread.joinable())
            p->helio_background_process.m_thread.join();
    }
    p.reset();   // BEFORE base ~wxWindow() runs DestroyChildren()
}
```

`= default` destroys members in declaration order, which reintroduces exactly the
use-after-free the comment guards against: `DestroyChildren()` →
`GLCanvas3D::~GLCanvas3D()` → `Selection::clear()` → `canvas3D()` dereferencing an
already-destroyed `priv`. Note it must also stay *below* the complete `Plater::priv`
definition, so "move it up to where upstream put theirs" is not an option. Leave a
comment at upstream's location saying why nothing lives there, or the next sync
restores it.

**Why none of the usual post-merge checks catch it.** There is no conflict marker
to grep for. No Helio identifier went missing, so the `helio|Helio|thermal_index|
EVT_HELIO` sweep passes. The diff reads as two unrelated additions, which is why
three Codex passes over it said nothing. **Only a compile finds this** — which is
the concrete reason the build-verification step is not optional on a sync.

**How to look for it without a compiler.** `scripts/helio/find_merge_doubled_defs.py`:

```bash
# --ours is the Helio tip as it was BEFORE the merge, not the merge result
scripts/helio/find_merge_doubled_defs.py --upstream v2.5.0 --ours <pre-merge-tip>
```

For each file the sync touched it lists every symbol defined more than once in the
merged tree, then drops any already defined more than once in *either* parent —
those are ordinary overload sets, and they are the overwhelming majority (on
v2.5.0, 466 raw duplicates reduced to 1). Exit status is 1 when it finds
something, so it can gate a sync.

**Validate it before trusting a zero.** Re-run with `--merged` set to a commit you
know carries the bug and check it reports it; a scan that finds nothing is
worthless until you have watched it find something. For v2.5.0, `--merged 71930bc`
returns exactly `Plater::~Plater` and nothing else.

The same shape applies to any one-definition-per-program entity, not just
destructors: a non-inline free function, a static data member's definition, an
explicit template specialisation. It cannot happen for a *declaration* in a
header, which merely re-declares, but it can for a default argument or an
in-class initialiser, which also may appear only once.

## Experimental channel

Helio ships unfinished features on a second release channel. The design goal is
that an experimental build is **impossible to mistake for a finished one**, and
that graduating a feature to stable costs nothing.

### The shape

**Experimental code lives on the release branch**, behind
`helio_experimental_features_enabled()` in `src/libslic3r/HelioChannel.hpp`. It
is present in the source and absent from a stable build. `helio-experimental` is
a **two-line branch** — that header and the version in `version.inc` — re-cut
from the release branch whenever a build is wanted.

That is the opposite of the obvious arrangement (feature branch holds the code),
and the reason is graduation. Code on a branch has to be *ported* to stable: a
merge, a re-review, a re-test of something that has already been tested. Code on
the release branch graduates by deleting its gate, and what stable ships is
byte-identical to what the testers ran.

The channel comes from checked-out content rather than a build flag because the
compile is done by upstream-owned `build_orca.yml`, which builds the ref as-is.
Teaching it a "build with feature X" input means editing an upstream file, and so
a conflict on every future sync. A two-line branch costs nothing and cannot
disagree with what was actually compiled.

Gates are `constexpr`, never `#if`, so both sides of every channel-dependent path
are compiled on both channels. A typo in experimental-only code then fails the
stable build instead of surviving until an experimental release is cut.

### Experimental builds are offered to stable users on purpose

This is a product decision and it is easy to mistake for a bug, so it is written
down here. The in-app update check reads **this fork's own releases**
(`VERSION_CHECK_URL` in `AppConfig.cpp`), and `check_stable_update_only`
**defaults to false**. A GitHub prerelease is therefore offered to every user who
has not ticked that box — which is the intended behaviour: users should know the
experimental build exists and be able to try it.

What keeps it honest:

- the release is a **prerelease**, so it is not "Latest release" and a user who
  has ticked *Check for stable updates only* is never shown it;
- the update dialog carries that checkbox next to Skip / Cancel, so the opt-out
  is one click away at the moment it matters;
- the dialog renders the **release body verbatim**, and `helio-release.yml`
  makes that body lead with what the build is, that it replaces the existing
  install, and how to stop being offered them;
- the app says it again on first launch of each experimental version, and marks
  experimental features where they appear.

### The version rule (the part that is easy to get backwards)

An experimental version must be exactly `X.Y.Z-expNN`, must sort **above the
newest stable release**, and must sort **below the stable release it
anticipates**: `2.4.3-exp01` against a `2.4.2` stable.

| version | result |
|-|-|
| `2.4.3-exp01` | correct — offered to 2.4.2 users, superseded when 2.4.3 ships |
| `2.4.2-exp01` | **publishes, looks healthy, is offered to nobody** — the update check skips any release not newer than what the user runs |
| `2.4.3` (no marker) | replaces the stable release in the prompt instead of being a preview; testers are never moved back onto stable |
| `2.4.3-exp.1` | **invalid to every released build** — see below |
| `2.4.3-exp1` | parses, but `exp9` sorts *above* `exp10`, so the tenth build of a version looks older than the ninth |

**Why the format is this rigid — and why the C++ cannot fix it.** `get_version()`
applies its regex with `std::regex_match`, so the *whole* version string must
match, and the prerelease group is `(-[A-Za-z0-9]+)?` — no dot. A dotted
prerelease parses as invalid, and `consider_release()` drops that release
without a word: published, listed on the Releases page, offered to nobody.

The instinct is to widen the parser. It does not work. The clients that have to
read an experimental release are the **stable builds already installed on users'
machines**, and their copy of that regex was fixed when they were compiled.
Widening it today would only help builds that do not exist yet, so the published
*version format* is the only side of this that can be changed. `version_channel.py`
therefore carries the deployed regex verbatim as `DEPLOYED_MATCHER` and refuses
anything it would reject — for both channels.

The zero-padding is the other half: prerelease identifiers that are not purely
numeric compare as strings. Both facts were verified against the shipped matcher
and against `deps_src/semver`, the library the app actually links.

**The same constraint governs the tag, not just the version** — and that is the
easier half to forget, because `consider_release()` takes the offered version
from the **tag**, never from the binary's own `SoftFever_VERSION`. A tag can
therefore misrepresent the build it points at, so `version_channel.py check-tag`
validates the final tag on every path that can produce one:

| tag | why it fails |
|-|-|
| `helio-exp-v2.4.3-exp01-<sha>` | a second `-` component; the deployed matcher rejects it and the rebuild reaches nobody |
| `helio-v2.4.2-<sha>` | parses, but sorts *below* the 2.4.2 it re-cuts, so it is offered to nobody |
| `helio-exp-v9.9.9` | right prefix, wrong version: a 2.4.3-exp01 binary would advertise itself as 9.9.9 for ever, and no later stable release would supersede it |

So a collision is disambiguated with semver **build metadata** (`+<sha>`), which
the matcher accepts and which has equal precedence — the right meaning for
re-cutting a version that already shipped. A `tag_override` must likewise be the
computed tag, optionally with build metadata.

`scripts/helio/version_channel.py` enforces all of this at release time and
refuses to publish otherwise; `scripts/helio/test_release_channel.py` pins the
rules, including the silent case, and runs in `helio-sync-guard-tests.yml`.

### The bridge release

**No experimental release can reach anyone until a stable release containing the
new tag parser has shipped.** The builds users already have installed decide what
to offer, and every build released before the experimental channel existed strips
only `helio-v` or a leading `v` from a tag. A `helio-exp-v…` tag reaches their
version matcher unstripped, fails it, and `consider_release()` drops it silently:

```cpp
// check_new_version_sf() as compiled into helio-v2.4.2 and every earlier build
if (tag starts with "helio-v")  tag.erase(0, 7);   // "helio-exp-v…": no match
else if (tag.front() == 'v')    tag.erase(0, 1);   // "h…": no match
Semver tag_version = get_version(tag, matcher);    // regex_match fails
if (!tag_version.valid()) return;                  // release dropped, no message
```

Two fixes were possible, and **the chosen one is the bridge**:

- *(rejected)* Tag previews `helio-v2.5.1-exp01`, which old builds already read.
  It reaches them immediately, but the tag prefix stops separating the channels.
- **(chosen)** Keep `helio-exp-v`, and ship one ordinary stable release that
  contains the new parser first. That release is the **bridge**. Anyone who
  installs it can see previews from then on, and anyone still on an older build
  cannot, which is the same reach any stable release has.

`helio-release.yml` enforces it. For an experimental release, the `check` job
lists **published** GitHub releases (not drafts, not prereleases, not ones with no assets) through the
API, keeps the final-shaped ones (`helio-v<X.Y.Z>`, optional `+metadata`), and
looks for one whose own tagged `src/slic3r/GUI/GUI_App.cpp` references
`HELIO_EXPERIMENTAL_TAG_PREFIX`. That tag is passed as `--bridge-release`, and
`version_channel.py` refuses an experimental release when there is none.

- **Readable by installed builds.** The bridge is itself an update those builds
  must be offered, so its whole tag, build metadata included, must pass the
  matcher they shipped with (`version_channel.py deployed-readable`).
  `helio-v2.5.1+bridge.1` is valid semver and a valid tag, but released builds
  reject the dot, so it does not count (Codex, #130).
- **Releases, not tags.** A tag proves nothing about what users could
  download: it can be pushed before its release, or outlive a release that was
  deleted or turned back into a draft (Codex, #130).
- **Source, not a version number.** Reading the tagged tree means the check
  cannot drift from what actually shipped.
- **Fails closed.** If the API call fails, or a published release's tag cannot
  be inspected, there is no bridge. An experimental release is then refused,
  and a stable release is unaffected.
- **CI uses `--tree-only`.** `helio-sync-guard-tests.yml`'s "Check this tree's
  own channel" step checks a branch's consistency, not what has been published,
  so it skips this rule. The flag is opt-in, and a release never passes it.

`test_release_channel.py` runs the real step against real tags, with the
release list served through the step's own `--jq` filter. It covers: refused
before any bridge; an unpublished tag, a draft, a prerelease, a release with no assets, an uninspectable
release and an API failure all refused; accepted once a final release is
published on a tree with the parser.

**In practice:** the first stable release cut after this lands (planned:
`helio-v2.5.1`) is the bridge. Previews can start after it is published.

### Cutting an experimental release

0. **A bridge release must already be published** (see above). The release
   workflow refuses otherwise.
1. Re-create the branch from the release branch:
   `git checkout -B helio-experimental orca-latest-parity-bambu`
2. In `src/libslic3r/HelioChannel.hpp`, set `HELIO_EXPERIMENTAL_BUILD` to `1` and
   `HELIO_RELEASE_CHANNEL` to `"experimental"`. **Both lines** — the release
   workflow refuses a header that contradicts itself.
3. In `version.inc`, set `SoftFever_VERSION` to the next patch with an `-expNN`
   marker (`2.4.3-exp01`) — two digits, zero-padded, no dot.
4. Push, then dispatch `helio-release.yml` from that branch.

The graduation step, when a feature is ready, is to delete its
`helio_experimental_features_enabled()` call. Nothing moves between branches.

## Upstream Sync: squash merges & the merge-base graft

**Why upstream-sync PRs are squash-merged.** The release branch enforces a
"commits must have verified signatures" rule. Upstream (SoftFever) commits are
unsigned, so a real merge — which drags hundreds of unsigned commits into the
branch — is rejected. Squash-merging collapses the whole sync into **one
GitHub-signed commit**, which satisfies the rule. So: **upstream-sync PRs must be
squash-merged** (normal Helio feature PRs are unaffected).

**The side effect.** A squash keeps the *file contents* of the upstream release
but discards its *ancestry*. Git no longer knows those files came from upstream.
On the **next** sync, git's merge-base falls all the way back to the last commit
we still share with upstream, and every upstream change since then re-surfaces as
a conflict. Real example: a `v2.4.0-beta → v2.4.1` delta of **~5 files** exploded
to **7,876** because the base fell back to `v2.3.2`.

**The fix (automated in `helio-upstream-sync.yml`).** Before merging, the
workflow ephemerally grafts the upstream commit our content is based on onto the
branch tip. For tag-release syncs that commit is derived from `version.inc` (it
names the synced release) provided it is older than the sync target and not the
target itself — see the rules below for why that qualifier matters; for `main` syncs it comes from
the `upstream-commit:` record on the previous sync commit, falling back to the
`helio-last-synced-main` tracking tag (`version.inc` would name an older release
there and must not be used):

```bash
git replace --graft <release_tip> $(git rev-parse <release_tip>^@) <prev_upstream_commit>
# Only when <prev_upstream_commit> is from an older release family (not an ancestor
# of the target — upstream cuts each release/x.y from main, #158):
git replace --graft <target_commit> $(git rev-parse <target_commit>^@) <prev_upstream_commit>
git merge <new_upstream_tag>      # now only the true delta conflicts
git replace -d <release_tip> [<target_commit>]   # remove overlays BEFORE any push
```

`git replace --graft` is a **local-only** overlay (`refs/replace/*`) that is never
pushed — it only corrects git's merge-base computation. It is removed before any
push, so nothing unsigned reaches a protected branch. When resolving a conflict
issue by hand, run the exact `git replace --graft` command from the issue body
first, or you will face the full (inflated) conflict set instead of the real delta.

**In a shallow clone the graft silently does nothing**: `.git/shallow` overrides
`git replace` for commits on the shallow boundary, so the merge stops with "refusing to
merge unrelated histories" (seen on the v2.5.4 sync). Stand-in commits give the same
three-way merge without any history:

```bash
A=$(git commit-tree <prev_upstream>^{tree} -m base)
H=$(git commit-tree <release_tip>^{tree} -p $A -m ours)
C=$(git commit-tree <new_upstream>^{tree} -p $A -m theirs)
git checkout -B tmp-sync $H && git merge --no-commit --no-ff $C
```

Commit the result with `git commit-tree <tree> -p <release_tip>`, so the stand-ins are
never pushed.

**Never** merge an upstream-sync PR with "Create a merge commit" — it both
violates the signature rule and re-flattens on the following sync. Always squash.

**The other side effect: "already synced" becomes hard to detect.** Every cheap
test for "have we got this release already?" reasons about **ancestry** — is the
target an ancestor of `HEAD`, does a trial merge apply cleanly — and ancestry is
precisely what the squash destroyed. In August 2026 that produced #107: an empty
PR re-proposing `v2.4.2` three and a half hours after #96 merged it, which would
have recurred every Monday (#110). The workflow now answers the question with
**four** guards, cheapest first. Two of them still reason about ancestry and are
kept only as cheap early exits; the authoritative one does not:

| guard | when | basis | can it skip on its own? |
| --- | --- | --- | --- |
| `version.inc` equals the target | before any merge | a version *string* — sets an expectation only | **no** |
| tracking tag equals the target | before any merge | a commit id, only ever written after content was validated | yes |
| ancestor check / trial merge | before the graft | **ancestry-dependent** — only meaningful when history was not flattened, which after a squash it always is | yes |
| **merged tree == target-branch tree** | after the grafted merge | content: "did this change anything?" | yes — **this is the authority** |

The last one is the backstop and cannot be fooled: if the merge produces a tree
identical to the release branch's, there is nothing to propose, whatever the
history says. It skips the PR, records why in the job summary, and advances the
tracking tag.

**`version.inc` deliberately cannot skip a run by itself.** It is a version string
in a file, and the release it names can stop describing the tree without the file
changing — upstream force-retagging a release we already synced, or a local version
bump landing before the content. Either way the string equals the sync target while
the target's content is absent, and skipping there would **silently drop upstream
work**, with every later run reaching the same wrong conclusion. That failure is
invisible; the empty PR of #107 was merely noisy. So `version.inc` selects the
baseline and sets an expectation, and the merged-tree comparison decides.

### The `upstream-commit:` baseline record

The squash step writes two lines as the **final paragraph** of every sync commit:

```text
upstream-commit: <40-hex upstream sha>
upstream-sync-mode: tag|main
```

**Why it exists, given `version.inc` and the tracking tag.** It is for `main` mode.
There `version.inc` is deliberately excluded — it names a *release*, and a `main`
sync is ahead of it — so the only other candidate is `helio-last-synced-main`, a tag
that is mutable and, **with the workflow's current `GITHUB_TOKEN`, cannot be
written**: pushing it makes upstream's `.github/workflows/**` reachable, and a
GitHub App token may not introduce workflow content without the `workflows`
permission — which a workflow's `permissions:` block cannot grant. That is a
property of the credential, not of the repository: a PAT with `workflows` scope
could write it, at the cost of a long-lived credential able to rewrite workflow
files. See "Why the push is refused" below for the full diagnosis and the three
options, none of which has been chosen. So as things stand a `main` sync has no
durable baseline. A trailer on the commit is immutable, travels with the branch,
and needs no permission beyond committing.

It only **adds a candidate**. It is content-validated alongside every other one, so
a record that disagrees with the tree loses to one that matches it.

Four properties are load-bearing; changing any of them breaks it silently:

- **The two lines must be adjacent**, and the mode must match. That is what stops a
  message quoting an older record from being spliced onto a newer one.
- **The last such pair in a message wins** — a commit's own record is written below
  anything it quotes.
- **Read the full message, not `%(trailers:…)`.** Git parses trailers only from the
  last paragraph, and GitHub appends `Co-authored-by:` in a paragraph of its own
  when it squash-merges a PR with more than one commit author, which drops the
  record.
- **`git log --grep` is a candidate filter, not the answer.** It matches when both
  patterns appear anywhere, including non-adjacently, so parsing only the newest
  match lets one malformed commit **shadow every valid record beneath it**. Walk
  candidates newest-first and take the first that yields an adjacent pair.
- **The repository's squash-merge message setting must stay "PR title and commit
  details."** The record lives in the sync commit's message, and only that setting
  copies commit messages into the squash commit. Under *PR title and description*
  the squash body comes from the PR description instead, and under *PR title only*
  there is no body at all — under either, the record is dropped at merge and every
  later sync silently falls back to `version.inc` or the tracking tag. Nothing in
  this repository can detect that; it is a toggle in **Settings → General → Pull
  Requests** that any admin can flip.

  It is currently correct, established from merged commits rather than from the
  settings page: `3c3dec5e` (#113, a multi-commit branch) carries GitHub's
  `*`-bulleted concatenation of that branch's commit messages, and `ce472ef4`
  (#96, a single-commit branch) carries its commit message verbatim. Both are
  `COMMIT_MESSAGES` behaviour — under *PR title and description* the first would
  have opened with that PR's `# Description` template instead. **If you ever need
  to re-check this, that is how**: look at the shape of a recent squash commit's
  body, not at anything in the tree.

  This is also why the record is not additionally copied into the generated PR
  body. A second copy would survive a setting change, but it can drift from the
  first — this PR shipped exactly that bug once (`7e0d05bf`, a reused PR whose
  body kept the previous SHA). One record plus this note beats two records that
  can disagree.

When resolving a sync by hand, carry the record into your commit — the same two
lines, adjacent, as the final paragraph, naming **the commit you actually merged**.

Three further rules keep the baseline honest, and all of them are load-bearing:

1. **Every write of the tracking tag must be backed by content** — an ancestry hit,
   a clean no-diff trial merge, the tree-level content test, a merged resolution
   PR for the exact target commit, or an identical merged tree. That is what lets
   the tag (unlike `version.inc`) skip a run on its own.

   "A sync PR was opened" is **not** such evidence, and the workflow used to treat
   it as if it were: the tag advanced as soon as the PR was created. That made the
   tag a record of intent while the rest of the workflow read it as a record of
   content, and two silent drops followed. A PR closed unmerged left the tag at a
   release the branch never received, so the `check` step skipped it for good; and
   while the PR merely sat open, the next release grafted that unreceived commit as
   the merge base. The tag now moves only once the content is on the target branch —
   the first run after the sync PR merges takes one of the paths above and
   advances it there. Until then each run redoes the merge and refreshes the same
   PR, which is the honest description of the state: not synced yet.
2. **The graft base must be a *strict* ancestor of the sync target.**
   `git merge-base --is-ancestor` is true for a commit and itself, so a `version.inc`
   naming the target would otherwise graft the target onto the branch tip, making the
   merge-base the target — the merge is then a no-op *by construction* and the tree
   comparison "confirms" a release that was never merged. The one content-based guard
   becomes a rubber stamp. The `check` step's refusal to skip on `version.inc` alone
   only works together with this.

   When the records *do* name the target itself, the base becomes the target's
   **first parent** — which is what "our content is based on this release" actually
   means, so the merge applies that release's own delta and the tree comparison
   still decides. Rejecting the candidate outright instead left no graft at all,
   and the merge then ran against the ancient pre-squash ancestor and conflicted,
   turning a run that should quietly do nothing into a weekly conflict issue.

   "Strict ancestor" was too narrow as the *admission* test (#158): upstream cuts
   each `release/x.y` from `main`, so on a release-family jump (v2.4.2 → v2.5.0)
   the release we hold is a sibling of the target, not an ancestor. Every candidate
   was refused before rule 3 ever ran, and the merge had no graft (#150, #160: 472
   files). In tag mode a non-ancestor is now admitted when a `refs/upstream-tags/`
   tag points at it, that tag's name sorts below the target's, and it is not a
   descendant of the target, and only when no ancestor of the target was
   admitted (a stale tag must not outrank a newer base). Rule 3 still decides; such a base is then grafted
   under the target too, or the merge base stays an old `main` commit.

3. **Every graft candidate must be content-validated, for its *inherited*
   content — not just its own delta.** Choosing the graft base is **asymmetric**:
   too old is merely expensive (more delta recomputed, conflict set inflated),
   while too new **silently drops upstream work** — git reads the content between
   the real base and the claimed one as deliberate local reversions and never
   re-applies it. The merge succeeds, the PR opens, and it claims a release whose
   content is only partly present.

   Strictness alone does not catch this. If the tree holds v2.4.1, `version.inc`
   says v2.4.2 and the target is v2.4.3, then v2.4.2 *is* a strict ancestor of the
   target — so it passes rule 2 and grafts, and only `v2.4.2..v2.4.3` is applied.

   Validating the candidate's **own delta** does not catch it either, and that is
   the subtle part. Grafting the candidate's first parent and trial-merging it
   proves the candidate's last step is present and *assumes* everything under it.
   When the gap sits below a small step, the assumption is exactly what is false:
   tree at v2.4.0, `version.inc` says v2.4.2, v2.4.1 added a file, and v2.4.2 only
   bumped the version string — which the fork already carries, so the trial passes
   and v2.4.1's file is dropped. The same hole reached through the tracking tag,
   which was not validated at all.

   So validation asks about inherited content, and it compares **trees**. The
   work lives in `scripts/helio/upstream_content.sh`, shared with the `check`
   step so that "does this branch hold release X?" has one implementation; it was
   inline in the graft step before, which is precisely why `check` could not use
   it and went on trusting the tracking tag.

   A path upstream changed between a base four releases below the candidate and
   the candidate itself, which our tree still holds at exactly the base version,
   is a change we never applied. Comparing changed path **names** is not enough:
   if upstream edits one hunk of a file and Helio independently edits another
   hunk, the path appears on both sides and a name-level set difference cancels
   it out while upstream's hunk is genuinely absent. So blob ids are compared —
   two `git diff --raw` calls give every id on both sides — and for the remainder
   where our blob matches neither side, a three-way merge decides:

   | our blob + mode | verdict |
   | --- | --- |
   | equals the candidate's | held |
   | equals the base's | **missing** |
   | neither, merge is clean and leaves ours alone | held |
   | neither, merge is clean but only re-inserts a block we already hold | **unknown** |
   | neither, merge is clean and changes ours otherwise | **missing** |
   | neither, merge conflicts | **unknown** |

   The second of those rows is the correction that #152 bought. (An earlier
   version of this paragraph said it was "worth a 472-file conflict set to
   learn" — that attribution was wrong: #150's 472 conflicts came from the
   ancestry gate, which skipped this script entirely. See #158, and #160 for
   the same failure recurring on v2.5.1.) `git merge-file` places upstream's hunk by
   its position in the **base**, not by where that content ended up in our copy.
   When Helio has appended to the same file — the ordinary shape for a touchpoint
   — our copy of upstream's lines can sit at a different offset than the merge
   wants to insert them, so the merge cleanly inserts the block a **second**
   time. The result then differs from ours while our blob holds every line of
   upstream's change, and reading that difference as *missing* is a definitive
   "never received" for content that is plainly present.

   Measured on the path that caused it, `src/slic3r/GUI/Widgets/TextInput.hpp`:
   merging v2.2.0 → v2.4.2 onto our blob duplicates `static_tips`,
   `static_tips_size` and `static_tips_icon`, all three already there.

   The verdict is **`unknown`, not `held`**, and that asymmetry is the whole
   point. Duplication shows presence is *possible*, not that it happened — the
   lines could coincide — so `base-ok` tolerates it (which is what rescues the
   graft, and the actual fix for #152) while `holds` still refuses (so no release
   is ever skipped on this evidence). Answering `held` here, as the issue
   originally proposed, would have opened the one direction that drops upstream
   work silently and permanently. **Two tests decide it, and the review of
   #154 is why there are two.** Both guard the same direction: `base-ok`
   tolerates `unknown`, so a false `unknown` in a graft base drops upstream work
   with no conflict to notice.

   **1. Adjacency.** The appended block must equal the block immediately before
   or after it in the merged file. This must not be weakened to "every added
   line appears somewhere in ours". That weaker form
   was the first version of this fix and Codex rejected it on #154: upstream
   adding `    validate();` to `second()` when `first()` already contains that
   line produces a clean merge whose added line *is* present elsewhere in our
   blob, while `second()` genuinely never received it. Since `base-ok` tolerates
   `unknown`, such a path can be grafted as a base — and a sync target that
   still carries the insertion then merges cleanly without re-adding it,
   dropping upstream work with no conflict to notice. Position is the only thing
   separating "the merge duplicated what we hold" from "we never got it", so the
   comparison is against the neighbouring lines, never the whole file.

   **2. Run length at the insertion site, against the longest run upstream
   has.** Adjacency alone is still not
   enough, and CodeRabbit produced the case on #154: upstream *deliberately*
   adds a second adjacent `counter++;` where we hold one. The merge appends it
   right beside ours, so the positional test is satisfied — yet the new copy is
   real content we never received. Counting separates the two cleanly, because
   it asks about upstream's blob rather than only about the merge:

   A **global occurrence count** does not settle it either — that was the
   second version of the test, and Codex broke it as well: if *our* fork
   independently adds the same block somewhere distant, both blobs hold two
   copies, the totals match, and upstream's adjacent one is still absent.
   Totals are not a local property, and this question is local.

   So compare **runs of consecutive copies**. Duplication by the merge produces
   a run longer than upstream has anywhere; a genuine upstream addition does
   not, because upstream is where the run came from:

   | run at the site, in merged | longest run in theirs | verdict |
   | --- | --- | --- |
   | 2 | 1 | the merge invented a copy → `unknown` |
   | 2 | 2 | upstream holds that run → **`missing`** |

   Taking the longest run *anywhere* in theirs, rather than at a matched
   location, is deliberate: it can only make the test refuse more often, and
   refusing is the safe direction — a wrong `missing` costs conflict volume, a
   wrong `unknown` costs upstream content.

   Narrow in two further ways: the diff must consist only of **append** commands
   (a removal or a change means the merge genuinely rewrites our content), and
   **every** appended block must pass **both** tests, so one real insertion
   sitting beside a duplicate still answers `missing`.

   One `awk` detail that is a correctness matter, not style: the line
   comparisons force string context with `x ""`. A bare `!=` on two numeric
   strings compares them as **numbers**, so `01` and `1` test equal and a
   genuinely new line reads as a duplicate of its neighbour (Codex, #154).

   Mode is part of the comparison, not just the blob, and it is decided **before**
   the three-way merge rather than inside it. A path whose only change is
   `100644` → `100755` has identical blob ids on both sides, so a blob-only test
   reports nothing and the executable bit is dropped from the sync for good.
   Comparing blob-and-mode together closes that case but not the next one: if
   upstream changes only the mode while Helio independently edits the blob, the
   composite values differ for a reason unrelated to the mode, and the text merge
   — which is handed blob ids and cannot see modes at all — finds upstream's blob
   equal to the base's, leaves ours alone and answers *held*. So the rule is
   applied first and separately: upstream moved the mode and we are still at the
   base's mode, therefore we never received it, whatever the blobs then say.

   **`unknown` is a third answer, and the two callers lean opposite ways on it.**
   A conflict cannot distinguish "we have upstream's change with our edit on top"
   from "we never received it", because both produce overlapping hunks. So:

   | question | caller | `unknown` means |
   | --- | --- | --- |
   | is the sync already done? | `holds`, in `check` | **not** done — do not skip |
   | is this safe as a merge base? | `base-ok`, in `graft` | tolerated by `base-ok`, but a base that needs it stops the sync (#155) |

   Guessing *yes* on the first skips a release silently. Guessing *no* on the
   second leaves no graft, and the merge then runs against the ancient
   pre-squash ancestor and conflicts every week. Collapsing the two was a real
   bug: the conflict case was reasoned about for the graft base, then the same
   function was reused for the skip decision, where the safe direction inverts.

   **Tolerated is not the same as preferred**, and that distinction was itself a
   bug for two rounds. The argument above is sound about *rejecting* an
   undecidable candidate and unsound about *accepting* one, because an
   undecidable path in the **base** is the single shape that drops upstream work
   with no conflict at all: if the base already carries upstream's value for that
   path and the sync target has not moved it since, the merge sees
   `theirs == base`, keeps ours, and nothing is reported. So `graft` takes a
   candidate outright only when `holds` passes. A candidate that is merely
   `base-ok` sends the run looking for a provably-held base *below* it
   (`first-held … strict`), where the same paths are still in motion and the
   merge must therefore present them — as a change applied or as a conflict,
   either way visible. Only when no such base exists within `MAX_WALK` steps is
   the undecidable candidate used, and then the run says so and names the paths.
   Preferring an older base costs conflict volume, which is the direction this
   whole mechanism chooses everywhere else.

   `MAX_WALK` is set in the `check` and `graft` steps' own `env:` blocks, not
   only inside `upstream_content.sh`. The script runs as a separate process, so
   a value defined only there is invisible to the workflow's shell — and the
   graft step interpolates `$MAX_WALK` into its rejection warnings under
   `set -u`, where an unset variable aborts the step instead of warning and
   carrying on. `CONTENT_DEPTH` deliberately has no such duplication: no step
   body expands it, so it lives only in the script, whose
   `CONTENT_DEPTH="${CONTENT_DEPTH:-4}"` default is the single source — both
   steps call the same script and therefore always validate at the same depth.

   The candidate records themselves are evaluated **newest-first by ancestry,
   with fall-through**: strictly-held on any candidate beats degraded
   acceptance on any, and the walk below a candidate begins only after every
   newer candidate has failed. Record preference — version.inc, then the
   tracking tag, then (when the records self-name the target) the target's
   first parent, appended last — is *not* ancestry order, and evaluating in
   record order let a stale tracking tag's walk-down defeat a strictly newer
   candidate that validates: with the tree fully holding the target and the
   tag stale at v2.3.2, the tag was base-ok-with-unknowns, its strict walk
   grafted v2.3.0, and the expected-no-op verification merge conflicted on
   content already on the branch — the weekly treadmill of #110 for an
   already-merged release.

   Within the walk, releases are ordered by **ancestry** (`git describe` on
   each successive parent), not by tag date — tags sharing a timestamp sort
   arbitrarily, and a base one release too new is the very thing being
   rejected. `describe` prefers an annotated tag, so when it names a
   prerelease the walk still stops there if a stable `v*` tag points at the
   same commit (#172).

   A candidate that fails is not simply dropped: the run walks down to the newest
   commit whose content *is* present and grafts that, warning loudly and naming
   the files that were never applied. The walk takes only a provably-held base.
   If the strict walk exhausts `MAX_WALK` and only a merely base-ok base is left
   (it carries undecidable paths by construction), or a base-ok candidate has no
   provably-held base below it, the run **stops** (#155): no graft, no merge, and
   an `upstream-sync` issue lists the undecidable paths for a person to check.
   Rejecting outright leaves no graft, and the merge then runs against
   the ancient pre-squash ancestor and conflicts — the weekly treadmill rule 2
   already had to undo once.

   The window is four releases. Any finite window has a floor — a change older
   than the base is outside the diff and invisible — so this is a depth/cost
   trade rather than a proof.


`scripts/helio/test_sync_noop_guards.py` pins all of this. It extracts the real
`check` and `graft` step bodies from the workflow rather than transcribing them,
and runs them against synthetic repositories whose content is held by a squashed
commit with no upstream ancestry. Add a row there before changing any of the three
rules above — every one of them was added in response to a failure that the
then-current tests did not catch.

**The tracking tag is a convenience, not a source of truth.** `helio-last-synced`
is only advanced by a successful push at the end of a run, so an out-of-band merge
— or a run whose tag push was refused — leaves it behind while the tree moves on.
It sat at `v2.3.2-rc2` through three releases that way. Two consequences are baked
into the workflow: for tag-release syncs `version.inc` is preferred over the tag
as the baseline whenever it names a **strictly newer** release, and a **refused tag
push warns rather than failing the run**. If you see that warning, a maintainer can
heal it with:

```bash
git push helio +<upstream_commit>:refs/tags/helio-last-synced
```

**Why the push is refused — it is not what it looked like.** This was recorded for
months as "the token cannot *always* force-update tags (`HTTP 403`)", which implied
an intermittent permission gap or a tag-protection rule. Neither is true. The real
message, from run `32014594574`:

```text
! [remote rejected] helio-last-synced -> helio-last-synced
  (refusing to allow a GitHub App to create or update workflow
   `.github/workflows/build_all.yml` without `workflows` permission)
```

The tracking tag points at an **upstream** commit. Creating that ref makes
upstream's `.github/workflows/**` newly reachable from a ref in this repository,
and GitHub refuses to let any GitHub App token — `GITHUB_TOKEN` included — create
a ref that introduces workflow content without the `workflows` permission. That
permission is **not** one of the scopes a workflow's `permissions:` block can
grant, so this cannot be fixed by editing the workflow: it fails on every run, and
always will. That, not bad luck, is why the tag stuck at `v2.3.2-rc2` across three
releases and let the ancestry problem compound into #107.

Three ways out, none yet chosen:

| option | cost |
| --- | --- |
| PAT with `workflows` scope, stored as a **repo secret** | a long-lived credential able to rewrite workflow files, held to solve a bookkeeping problem |
| drop the tag entirely | every decision already has a content-backed fallback, so this is mostly deletion |
| point the tag at the **Helio** commit, upstream sha in the annotated tag message | needs no new permission (the commit is already reachable), but every reader of the tag has to change |

Do **not** attempt to fix this by adding `workflows:` to the workflow's
`permissions:` block. It is not a valid key there, and a run will not tell you so —
it will just keep failing the same way.

Note the remote. The workflow's own pushes use `origin` because `actions/checkout`
configures origin as *this fork*; you are running this in your own clone, where
`origin` is upstream OrcaSlicer and `helio` is the fork (see "Git Workflow" in
`CLAUDE.md`). Every maintainer-facing command the workflow prints says `helio` for
that reason — pushing a Helio tracking tag to `origin` would aim it at upstream.

**Squash the sync branch *before* the PR is opened, too.** GitHub auto-subscribes
the author of every commit in a PR to that PR's notification thread. A sync branch
that still carries upstream's hundreds of individual commits therefore subscribes
~100+ external upstream contributors, who then get emailed on every bot/reviewer
comment on the fork's sync PR ("why am I on this email chain"). The workflow now
collapses a clean merge into a single internally-authored commit before pushing
(`git commit-tree <merge-tree> -p <target-tip>`), and the conflict-resolution issue
instructs resolvers to do the same. The squashed commit's tree is byte-identical to
the merge result, so nothing is lost. See CLAUDE.md → "Upstream Sync" for the
one-liner.

## Build Verification

### Linux (CI — cheapest, catches 95%+ of issues)
```bash
# Deps (cached)
cmake -S deps -B deps/build -G Ninja -DDEP_WX_GTK3=ON
cmake --build deps/build

# Slicer
cmake -S . -B build -G Ninja -DCMAKE_PREFIX_PATH=$(pwd)/deps/build/destdir/usr/local
cmake --build build
```

### macOS (local dev)
```bash
cmake --build build/arm64 --config RelWithDebInfo --target all
```

### Quick Compile Check (header-only changes)
```bash
# Just rebuild the slic3r target to catch include errors
cmake --build build --target OrcaSlicer
```

## High-Conflict-Risk Files (checked during upstream sync)

These are upstream-owned files with Helio modifications — the sync workflow specifically monitors these for upstream changes:

1. `src/slic3r/GUI/Plater.cpp` — Critical
2. `src/slic3r/GUI/Plater.hpp` — Critical
3. `src/slic3r/GUI/MainFrame.cpp` — High
4. `src/slic3r/GUI/MainFrame.hpp` — High
5. `src/slic3r/GUI/GCodeViewer.cpp` — High
6. `src/slic3r/GUI/LibVGCode/LibVGCodeWrapper.cpp` — High
7. `src/slic3r/GUI/NotificationManager.cpp` — Medium
8. `src/slic3r/GUI/NotificationManager.hpp` — Medium
9. `src/slic3r/GUI/PartPlate.hpp` — Medium
10. `src/slic3r/GUI/PartPlate.cpp` — Medium
11. `src/slic3r/GUI/GUI_App.cpp` — Medium
12. `src/slic3r/GUI/GUI_App.hpp` — Medium
13. `src/slic3r/GUI/Preferences.cpp` — Medium
14. `src/slic3r/GUI/BackgroundSlicingProcess.hpp` — Medium
15. `src/slic3r/GUI/Widgets/SwitchButton.cpp` — Low
16. `src/slic3r/GUI/Widgets/SwitchButton.hpp` — Low
17. `src/slic3r/GUI/Widgets/TextInput.cpp` — Low
18. `src/slic3r/GUI/Widgets/TextInput.hpp` — Low
19. `src/slic3r/CMakeLists.txt` — Low
20. `src/libslic3r/AppConfig.cpp` — Low
21. `src/libslic3r/PrintBase.hpp` — Low
22. `src/libslic3r/PrintConfig.cpp` — Low
23. `src/libslic3r/GCode/GCodeProcessor.cpp` — **High** (+175 over 16 hunks; its `reset()` hunk conflicts most syncs)
24. `src/libslic3r/GCode/GCodeProcessor.hpp` — Medium
25. `src/libvgcode/include/PathVertex.hpp` — Medium
26. `src/libvgcode/include/Types.hpp` — Low
27. `src/libvgcode/src/ViewerImpl.cpp` — Medium
28. `src/libvgcode/src/ViewerImpl.hpp` — Low
29. `src/slic3r/GUI/GLCanvas3D.cpp` — Low
30. `src/slic3r/GUI/Selection.cpp` — Low
