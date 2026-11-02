# ADR-0011: Independent-contribution Program Preview engine

- Status: Accepted architecture; physical performance remains an open gate
- Date: 2026-09-23
- Product: [Preview / Monitoring](../product/PREVIEW_MONITORING_REQUIREMENTS_V0_1.md) `PM-REQ-059`/`061`/`065`/`069`/`078`/`079`/`083`; [Performance](../product/PERFORMANCE_PROXY_CACHE_REQUIREMENTS_V0_1.md) `PPC-REQ-145`-`151`
- Architecture: [Portability Strategy](../architecture/MOVIX_V2_PORTABILITY_STRATEGY.md) section 9.1 and [ADR-0009](0009-local-rust-engine-and-ai-relay-boundary.md)
- Contract: [AV Preview Coordination](../app/AV_PREVIEW_COORDINATION_V0_1.md) section 27
- Supersedes: [ADR-0010](0010-rust-program-preview-video-decode-backend.md) as the proposed first production cutover; does not change the currently running backend before an atomic cutover

## Context

Movix has one canonical Project and Program, not a collection of independently playing A/V clips. At a Program time, the current model selects optional video and zero or more ordered, source-independent audio contributions. Audio may outlive or have no relationship to the visible video. Future transitions can extend the visual side to multiple contributions without pairing it with audio. Preview and Export must agree on contribution identity, source time, order, transition progress, and effect parameters.

The existing PyAV video session and Qt/Python transport are current production code. Same-source lookahead and play-start prefill exist only in an uncommitted, not finally reviewed working-tree change. The Windows Workspace callback baseline identifies avoidable frame-boundary loading, but neither that result nor choosing Rust proves physical present cadence or sound continuity.

ADR-0010 chose a narrower Rust video session behind the existing per-frame RGB24/Python/QImage path. That can be a migration tactic, but it prematurely fixes an interface that does not cover concurrent visual sources, independent audio, compositing, or a future GPU frame lifetime. This ADR replaces that proposed cutover boundary. No MLT, GES, mpv, or other player timeline becomes a second Program owner.

## Decision

1. **Canonical semantics stay singular.** `movix.program` remains the sole current interpreter of Project/Timeline, source mapping, video visibility, and ordered audio contributions. It produces an immutable execution window for a bounded Program-time range. The window describes video and audio independently, with exact rational times and complete source/binding/revision identities. The current video cardinality is zero or one; a later accepted transition model may produce zero or more ordered visual contributions. The executor never scans Track/Clip to derive contributions, link audio to video, or invent transition progress. A later Rust Program migration must atomically replace this compiler and its consumers, not dual-run it.
2. **Bounded means resources, not A/V pairing.** Windows of work, active source sessions, in-flight decodes, frames/bytes, prefetch horizon, audio lead, and temporal-effect neighborhoods have explicit global and per-source limits. A valid Program contribution is never silently omitted to satisfy a limit. Overload follows Product policy: late video may drop, buffering may be explicit, Preview quality may be reduced explicitly, or a fresh proxy/pre-render may be used. Audio time, Program source time, and Export correctness do not change.
3. **One local executor, independent lanes.** The eventual shared Rust executor owns runtime demand scheduling, source-session reuse, cancellation, bounded caches, and video composition. Video and audio are separately sourced and synchronized at the Program-time boundary; audio-only, video-only, gaps, and independent multi-audio are first-class. During staged cutover, the current Python `AVPreviewCoordinator`, shared media mixer, and Qt audio device remain their sole existing owners until each is atomically replaced. Moving the mixer must preserve one shared Preview/Export DSP owner, not introduce a Preview-only mix algorithm.
4. **Presentation is a platform boundary.** The executor's private frame representation may carry owned CPU planes or a platform GPU surface with explicit device, synchronization, and lifetime ownership. Neither format, a Rust decoder handle, nor a borrowed GPU texture becomes Project/Program data or a permanent Python public API. Windows Qt presentation needs a measured device/surface integration proof before choosing a GPU path. An initial CPU path is a legitimate single production implementation, not a claim of zero-copy or a permanent RGB24 cross-language contract.
5. **Codec, render, and device providers remain replaceable within one owner.** FFmpeg is the leading physical decode candidate; `ffmpeg-next` and `rsmpeg` are candidates, not accepted production dependencies. libplacebo/Qt RHI are rendering candidates, not accepted compositor owners. Select provider, linking, DLL-loading, licensing, and frame transport after Windows build/import and real-consumer probes. No silent runtime fallback to the old PyAV Program Preview decoder or parallel product scheduler is allowed.
6. **Preview and Export consume the same Program execution semantics.** Realtime Preview can choose deadlines, bounded prefetch, late-frame drop, and explicit quality policy; offline Export must calculate required frames. Neither may independently choose contributions, source time, layer order, transition progress, or effect parameters. The first implementation does not create unsupported Transition/Effect product behavior ahead of their Product/Program contracts.

## Ownership And Cutover

The first production milestone must have a real Workspace Program Preview consumer and preserve today's optional video plus independent ordered 0..N audio behavior. It may migrate video execution while retaining the existing audio mixer/device and Program compiler, provided each owner remains singular. A test-only native crate or detached player window is not a completed milestone. Each destructive replacement switches all consumers of the affected owner in one batch and deletes its old Program Preview path; it may not use double decoding, shadow scheduling, or a compatibility fallback to keep tests green.

The immutable window is runtime data, never Project JSON or history. A command/window/result carries the current tab/session identity, Program/project revision, media observation revision, generation, and a distinct request identity as applicable. Seek, scrub, edit refresh, Undo/Redo, relink, tab switch, and close invalidate old work before acceptance. Speculative frames cannot become authoritative merely because their time or value matches; promotion requires exact demand identity and a new authoritative acceptance token. Failure and cancellation do not mutate Project/history/dirty/revision/selection.

The first Windows gate must verify source-independent audio alongside video hard cuts, audio-only/video-only/gap/EOS, exact PTS and strict stream binding, rapid seek/scrub, cancellation/recovery, multi-tab/close, bounded resources, and a real Workspace semantic path. A separate same-fixture physical-console run must report sound, A/V synchronization, present intervals, loading/drop/rebuffer, and peak CPU/GPU/memory; offscreen timings are not physical evidence. Future two-video transitions and effects require their own accepted Program semantics before production support.

## Stage qualification of the physical gate (2026-09-29)

The first-milestone physical-console gate above names `present intervals`. The
current Qt-raster Preview path (`QLabel.setPixmap` → GDI `BitBlt` → DWM)
exposes no Preview-attributable present surface in this configuration, so the
product prototype has explicitly accepted the operator's **option 1**: the
**region-level visible update cadence of a fixed Preview screen rectangle** as
the first milestone's **minimal Preview physical-playback evidence**. The
accepted measurement meaning, boundaries, non-goals and the formal-entry
evidence are owned by
[AV Preview §27.5](../app/AV_PREVIEW_COORDINATION_V0_1.md#275-首个生产闭环集成未完成不得合并或发布).
This section records only how that acceptance qualifies the gate; other
documents link here instead of restating it.

- **Discharged for the first milestone**: continuous, region-specific,
  post-composition visible updates in the fixed Preview rectangle during formal
  `movix` playback, distinguished from a static Preview and from a sampled
  static control; GPU-utilization and process CPU/RSS peaks; sound and
  subjective A/V synchronization.
- **Deferred from the original requirement**: an attributable Preview
  present/surface interval. The proxy is **not** a present interval, Preview
  FPS, DWM cadence or optical scanout; optical scanout is not part of this
  ADR's requirement. Whole-window GDI/ETW and PresentMon DXGI captures exist but
  are not attributable to Preview.
- **Reopen condition**: reopen the strict present requirement only when a
  Preview-attributable present/surface measurement, or an accepted equivalent,
  becomes available; not by re-running the proxy.
- **Milestone vs merge**: this discharges the first milestone's minimal Preview
  physical-playback sub-gate. It does **not** close this ADR's strict physical
  performance gate. The single undecided point is how the parent integration
  review dispositions that strict gate before `main`. The parent branch remained
  "integration incomplete; do not merge or release" until the final integration
  review passed. No other open decision is introduced here.
- **Parent review disposition (2026-11-05)**: the final Program Preview
  integration review accepted this stage qualification as sufficient for the
  first milestone, closed that milestone on semantic/owner/Preview-Export-Save
  consistency evidence, and left the strict present/surface gate open and
  `DEFERRED` under the reopen condition above. Closing the milestone is not a
  strict-gate closure, a performance claim, or release qualification. The
  current-binary physical proxy was not re-sampled in that review; the deferred
  item remains in the cumulative manual list.

## Alternatives And Consequences

- Adopting MLT/GES as the Project timeline or libmpv as the playback truth is rejected: their own timeline/transport semantics would compete with Movix Program. Their scheduling and rendering techniques may inform implementation.
- The ADR-0010 video-only PyO3 RGB24 session cutover is rejected as the long-term engine boundary. Its strict binding, PTS, cancellation, and Windows loading tests remain useful requirements, not a mandated interface.
- A single monolithic Rust migration of Project, Program, audio, video, effects, and Qt is rejected as the first implementation gate because it prevents attribution and atomic consumer verification. The long-term local Rust direction from ADR-0009 remains unchanged.

The cost is a larger execution-window and lifetime design before native production cutover. The benefit is that the first implementation can respect separated media contributions and retain a route to multi-source transitions without establishing a second Timeline or permanently copying each decoded RGB frame through Python.

## Replacement Conditions

Reopen this decision only if a measured Windows integration proves the execution-window boundary cannot meet declared workloads without duplicating Program, or a different single-owner design preserves the same independent-contribution semantics at lower total cost. A crate preference, missing optional GPU optimization, or an offscreen-only timing difference is not sufficient by itself.
