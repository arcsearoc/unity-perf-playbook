# Unity UI Performance Optimization Playbook

This playbook targets mobile Unity projects and covers common performance problems across UGUI / NGUI / FairyGUI. All thresholds are empirical reference values — re-verify against the project's target device tier (high/mid/low-end) before adopting.

## 1. UI Performance Metrics and Reference Thresholds

UI performance has no single red line — read it in measure-based groups. The values below are empirical references and **must be re-verified by measurement at the project's device tier (high/mid/low-end)** before becoming project standards.

### 1.1 CPU / DrawCall

| Metric | Reference value | Notes |
|---|---|---|
| UI DrawCall (peak at screen-switch moment) | < 40 (red line) | Mobile measured experience value |
| UI DrawCall (per-screen steady target) | 20–30 | Within 30 usually keeps UI rendering under 3ms |
| Total scene DrawCall | 0–200 reference only (low-end main range 0–150) | Strongly correlates with bottleneck type, not a safe value |
| UI CPU time (SendWillRenderCanvases + BuildBatch etc.) | 0–5ms preferred | Mobile measured range; low-end needs its own cap |
| UI Culling overhead share | 10%–20% | Abnormally high → check UI hierarchy depth and total element count |

**DC measure notes**: when comparing across tools, defer to Frame Debugger / engine Batch statistics; the DrawCall count in the Unity Profiler approximates glDrawElements call count and is not directly convertible to the Batch measure. When locating excess DrawCalls, look at how CanvasBatchIntermediateRenderer.RenderSubBatch splits.

### 1.2 Memory magnitudes

| Metric | Reference value | Notes |
|---|---|---|
| UGUI heap memory (UI module) | ≤ 3MB | Mobile measured healthy sample around 1.3MB scale |
| NGUI heap memory | Total ≤ 30MB (push for 20MB) | Cumulative-allocation measure during testing; NGUI mesh buffers run inherently larger, relax by roughly an order of magnitude |
| Font texture memory | < 10MB | Counter-example: two Chinese font sets at +50MB each; avoid dedicated font atlases for art/impact text |

### 1.3 Structural anchors

- Vertices per Canvas: **< 1000 needs no split** (typical feature-panel level); **2000+ needs a split** (complex multi-page panel level). Calibrate with the project's typical panels by measurement.
- Vertices per text element: **> 300 breaks dynamic batching** (Outline/Shadow multiply vertices; a measured 2→7 DC regression has been seen).

**Reading principle**: every threshold is only a starting point for "locate → Profiler confirmation → frame-level attribution"; the final verdict returns to measurement on the target device.

## 2. Rebuild Mechanics: Rebuild and Dirty Flags

UGUI rebuild cost splits into two phases with different observation measures and different remedies:

- **Rebuild phase** (`Canvas.SendWillRenderCanvases`): per UI element. Changing Color, width/height, Alpha, Enable, or scale all trigger it, and it refreshes the Transform state of all Canvas elements as a side effect. **A pure move does not trigger SendWill.**
- **Rebatch phase** (`Canvas.BuildBatch`): per Canvas. **Any element change (including position moves)** triggers re-merging the whole Canvas mesh, accompanied by SortJob/GeometryJob in the sub-thread era.

Locating: selecting Canvas.BuildBatch in the Profiler shows the list of Canvases rebatched that frame on the right, but *who caused it* is invisible — narrow it down with static/dynamic separation.

### Core concepts

1. **Mesh update ≠ mesh rebuild**: rewriting vertex attributes of a single element is cheap; re-merging the whole Canvas mesh is expensive.
2. **A fully static UI still submits DrawCalls every frame** — DC is a submission measure, not "only on change". This is the theoretical basis of static/dynamic separation.
3. **Rebuild cost is nonlinear**: as meshes inside a Panel grow, rebuild time rises superlinearly — controlling per-Canvas element scale is the first lever.
4. **Sub-thread rebuild wait signature**: `PutGeometryJobFence` + `WaitingForJob` appearing as a pair with high time → UI is waiting on sub-thread rebuild (more obvious on Android); a paired share > 80% is basically attributable to UGUI rebuild.

### Common dirty-flag traps

- **Animator-driven RectTransform.Scale dirties on assignment**: every frame triggers SendWill; Scale=0-style "fake hiding" doesn't save rebuild and actually costs more (see §4) — the only way out is stopping the Animator or the whole GameObject.
- **Rewriting the same value**: writing the same Color/value back to a component every frame still runs the dirty-flag flow — remove the redundant update first.
- **ScrollRect.LateUpdate** triggers SendWill early via EnsureLayoutHasRebuilt — check here first when a scrolling screen's rebuild is high.

### NGUI correspondence

NGUI carries rebuild in four functions: `UIPanel.LateUpdate` (state update + mesh rebuild + DC merging, the main one), `UICamera.Update` (during click detection), `UIRect.Update` (anchor OnUpdate mode), `UIRect.Start` (at instantiation). **High CreateVBO time = NGUI rebuild signal**; non-UI TextMesh rebuilds also show up in CreateVBO.

## 3. Canvas Division and Static/Dynamic Separation

Static/dynamic separation is UGUI optimization's first law (premise: Unity 5.2+), but first get clear on what it governs and what it doesn't.

### What splitting governs: BuildBatch, not Rebuild

- Static/dynamic separation targets **BuildBatch (the Rebatch phase)**: when a dynamic element changes, only elements in the same Canvas re-merge their mesh — isolating dynamic elements shrinks the blast radius.
- **UV/layout recomputation inside SendWillRenderCanvases is not saved by splitting** — only update-frequency control helps (throttling, removing redundant writes).
- **Mesh nonlinearity**: as meshes within a single Canvas grow, rebuild time rises superlinearly — controlling per-Canvas element scale is the primary motive for splitting (anchors in §1.3: < 1000 verts no split, 2000+ split).

### Splitting principles

- Batches are per-Canvas, re-sorted by material + render order; complex screens (multiple tabs, multiple sub-panels) get their own Canvas.
- **Split again by update frequency**: high-frequency elements (countdowns, health bars, animation-driven pieces) get their own Canvas so they don't drag static elements down.
- **Don't over-fragment**: over-splitting → higher DC + harder cross-Canvas occlusion management. When there are many tiny dynamic elements, the endgame is often shader-driven UI (trading GPU/vertex-side computation for CPU rebuild — not always worth it, confirm the bottleneck is on the rebuild side first).
- Scope the split to only the necessary elements; when 3D objects must interleave with UI layers, note that `Image.sortingOrder` gets overridden by UGUI batching — split the Canvas and set sortingOrder on the Canvas instead.

### Locating a dynamic element's blast radius

- With mixed static/dynamic content, any dynamic element change → the whole Canvas rebatches.
- Select `Canvas.BuildBatch` in the Profiler to see the frame's rebatched Canvas list; combine with SceneView wireframe mode + the Profiler UI panel to check vertex counts per Canvas per Batch, narrowing down Canvas by Canvas.

### Vertex color vs TintColor (the trade-off pair for frequent recoloring)

| Recolor method | Rebuild cost | DrawCall cost |
|---|---|---|
| `Image.color` (vertex color) | Triggers Rebuild | No extra DC |
| `Material` Tint Color | No Rebuild | +1 DC per material |

High-frequency changes → vertex color; low-frequency large icons can use Tint.

### Supporting details

- `EventSystem.Update` cost = event triggering + event detection; for detection, attach a dedicated GraphicRaycaster to child Canvases to narrow raycast search, and clear Raycast Target on non-interactive elements.
- ScrollRect with Pixel Perfect also on → OnDimensionChanged keeps SendWill persistently high (details in §7).
- The five laws of static/dynamic separation: Unity ≥ 5.2 / static-dynamic in separate Canvases further split by update frequency / strictly control per-Canvas element count / RectMask2D over Mask / lean textures.

## 4. Show/Hide Strategy Spectrum

There is no free setting for hiding a screen/element — from cheapest to complete is a spectrum: **SetActive → move off-screen → Canvas disable → Layer/Culling Mask hide → dedicated Canvas + Culling Layer full scheme**. Pick a tier by switch frequency and element scale.

| Tier | Method | Notes |
|---|---|---|
| Cheapest (an illusion) | `SetActive(false)` | On hide: OnDisable for all children + same-frame rebuild chain; on show: the whole chain in reverse — "hiding is cheap" is an illusion |
| Move off-screen | Move the RectTransform out of the viewport | A move doesn't trigger SendWill but does trigger Rebatch; and **DC may not drop** — CPU still submits, the GPU side is indifferent |
| Canvas disable | Stop Canvas rendering | Saves rendering but the Profiler stops seeing it, and vertices still count toward the shared mesh — **memory is still on the books** |
| Layer hide | Switch the Culling Mask | Only effective combined with a dedicated Canvas |
| Full scheme | Dedicated Canvas + Culling Layer hide + disable GraphicRaycaster + explicitly stop Animator/Tween | SendWill/BuildBatch genuinely drop after hiding |

### The Scale=0 counter-example

"Scale to 0 as hide" doesn't work: vertices get cleared → the whole block rebuilds when shown again, costing more than staying visible; and if Scale is Animator-driven, the assignment dirties every frame → SendWill every frame, even worse. The only way out is stopping the Animator or the whole GameObject.

### Criteria

- To check whether a hide strategy was chosen right, see whether `SendWillRenderCanvases` / `BuildBatch` drop after switching.
- Pooled UI only sheds overhead when truly SetActive-hidden or layer-switched; disabling the Canvas alone doesn't save memory.
- Moving off-screen only suits the few high-frequency-switching screens (the ongoing cost remains).

### NGUI-side differences

- The Panel is NGUI's rebuild unit: moving a standalone UIPanel doesn't rebuild it, so "hide by moving" works.
- Hiding is at UIPanel granularity (child elements' Layer is force-followed to the Panel at runtime), combined with moving off-screen as "swap the Panel's Layer".
- But `UIPanel.LateUpdate`'s ongoing cost remains — again, high-frequency-switching screens only.

## 5. Atlases and Texture Formats

### The SpritePacker shell mechanism

- **A Sprite is a shell; the Atlas is what enters the package**: two AssetBundles each referencing one Sprite with the same Packing Tag → each builds its own Atlas (a main cause of AB redundancy). The anti-redundancy rule: source textures sharing a Packing Tag go into the same AB name.
- Only sprites with the same Packing Tag pack together; Packer Mode decides the merge timing (merge at pack time / Editor runtime merge).
- **Include in Build semantics**: checked, the atlas goes into the app package (not the AB); when the atlas is already managed by an AB, **don't check it**, or the asset exists twice.
- SpriteAtlas late bind: checking Include in Build removes manual binding but pairs with Bundle redundancy issues; the `atlasRequested` callback enables async binding.
- Screens using few sprites can use standalone textures directly (no atlas); split atlases by convention only when many sprites share a screen.

### Division and size conventions

1. Atlases must be square with power-of-two sizes (PVRTC hard requirement, see below).
2. Don't mix ETC2 with ETC1 (mixing co-exists two formats for transparent/opaque).
3. Standardize image naming; planners assign atlas ownership via config tables so artists don't have to care.
4. Tier common atlases + per-feature atlases; screens carry an atlas reference index; limit usage scope.
5. Size tiers: persistent common atlases 2048/4096; per-feature atlases ≤ 1024; upgrade to 2048 only after accumulating 3×1024.
6. Cost-effectiveness of moving small sprites into a dynamic atlas: worth it only when it kills 20+ DCs; not below 10 (10–20 is a judgment-call gray zone).
7. MeshType: **Full Rect** (Tight's outline detection can cost extra memory); Clamp sampling + transparent padding pixels at atlas edges to prevent bleed.

### Texture format decision chain

- **iOS PVRTC**: must be square + power of two. Bad transparency distortion is a decode-side issue → can split the Alpha channel (load a separate alpha atlas at runtime, or write Sprite.alphaTexture in pack-time preprocessing — the latter is consistent across platforms and preferred). PVRTC RGB and RGBA have identical memory — splitting channels trades decode quality for distortion; account both sides as "distortion vs memory".
- **Android**: ETC1 has no alpha; transparent images can use 2×ETC1 (RGB + Alpha separated) ≈ 1/4 the memory of RGBA32. When a device lacks ETC2, fall back to RGBA32 (~4×); ASTC needs GLES 3.2, older devices fall back to ETC2.
- **Dither565 downscale**: Floyd-Steinberg error diffusion from 32-bit to RGB565, near-invisible distortion; the pipeline is triggered by file-name conventions for post-processing, **a missing name = silently skipped**; finish by compressing to RGB565.
- **Verification standard**: trust the final format shown in the compression preview panel, not the import settings (different Unity versions' compression toolchains have fallback pitfalls).
- If a bitmap font's AB references an Atlas it causes redundancy — fix by setting AssetBundleName explicitly.

## 6. Text and Fonts

Text is one of UI's three hotspots (a cost on each of CPU, GC, and memory).

### GC: the instantiation chain and the refresh chain

- **OnEnable mesh arrays**: instantiating a Prefab containing Text often peaks GC in text mesh array allocation — for high-frequency creation, pool objects / reuse via SetActive instead of Instantiate.
- **Zero-GC refresh chain**: three allocation sources = string concatenation / number-to-string / format boxing. Use TMP's `SetText(StringBuilder / char[] / numeric overloads)` to bypass string, reworking formatting logic to write directly into a reusable buffer. Note: **the Editor often leaves debug code blocks allocating** — judge zero-GC on device.
- Refresh principle: update only when the displayed value actually changed — strip redundant same-value write-backs first.

### Memory: FontTexture expansion

- A single text mesh cache taking > 2s (`Font.CacheFontForText`) = a FontTexture expansion in progress.
- Many font sets and wide glyph coverage → font texture bloat; two Chinese font sets at +50MB each is a measured counter-example, target < 10MB (see §1.2). Avoid dedicated font atlases for art/impact text — prefer baked images.
- Two causes of NGUI font corruption: expanding too many characters at once (a large FontTexture from the start) and clashing with multithreaded rendering.

### Vertices and effects

- **More than 300 vertices per text element breaks dynamic batching**; Outline/Shadow multiply vertices (a measured 2 → 7 DC regression).
- Four-step outline downgrade: confirm necessity → switch to a static font with baked outline → lower update frequency → swap to Shadow on low-end.
- **TMP variant loss**: outline/shadow missing in a build is usually an uncollected shader_feature keyword — add to Always Included Shaders or collect via IPreprocessShaders.
- The bold truth: bold on dynamic fonts = stretched glyphs simulated from missing ones; true bold requires shipping the bold weight.
- Two causes of blur: unaligned pixels/texture scaling, and Canvas Scaler global scaling forcing non-integer sampling on dynamic fonts.

### Image text and HUD text

- Large titles/impact text at scale → use **image text**: render images per language/content, with per-language-loaded Textures for language variants; convention in design that image text stays out of atlases.
- World-space TextMesh overhead names cost 1 DC per name → compute the screen position and fold them into a HUD Canvas for unified rendering.

## 7. ScrollRect and Virtual Lists

### Three sources of jank

1. **Many moving elements in one frame** → the whole Canvas rebatches.
2. **Pixel Perfect** → OnDimensionChanged keeps SendWill persistently high.
3. **Mask** → per-element stencil DCs (switch to RectMask2D, see §8).

### Reuse (virtual list) essentials

- Exact cell sizing is the core: ContentSizeFitter/LayoutElement must include padding — inaccurate sizes cause jitter or jumps.
- Add/remove entries by visible-area + buffer threshold; **after head insertions/removals, correct content.anchoredPosition to prevent jumps**.
- Object pool + refresh data/selection state via index callbacks on reuse; in extreme cases call `Canvas.ForceUpdateCanvases()` after add/remove.
- Don't mutate element properties mid-Canvas-rebuild.
- Re-test points: first-open time, frame-time p95 during continuous scrolling, per-frame allocations; fast scroll-back, tap-to-select, and position stability under dynamic insert/remove.

### Time anchors

When cells carry Animator animations, **scrolling state and idle state are two separate accounts**: mobile measurements show ~1.9ms `Animators.Update` + ~1.6ms `SendWillRenderCanvases` while scrolling vs only 0.3ms / < 0.05ms idle — several times apart. Use this anchor to tell "jank while scrolling" from "resident jank" first; Animator-driven cells only suit scenes with plenty of CPU headroom — keep state machines simple.

### Solution spectrum

- Basic LoopScrollRect-style patches: clone a ScrollRect and patch it for looped reuse.
- Component-based solutions (e.g. FancyScrollView-style libraries): Cells provide content/position update phases, a Scroller drives totals and value fetching, with Loop and snapping support.
- NGUI loop-list pit: don't rely on selectedIndex for positioning (modulo misalignment).
- Three moves for overhead-name-style high-frequency small lists: strip Outline/Effect vertex inflation → split Canvas groups → throttle updates by movement-distance threshold.

## 8. Mask and Clipping

A Mask has three accounts: **DC** (two-pass stencil), **rebuild** (the reach of clipping-region changes), and **implementation** (real Mask / RectMask2D / faked shape / Shader).

### RectMask2D first

RectMask2D over Mask is cross-scene consensus (it recurs in the static/dynamic separation laws, ScrollRect optimization, and scrolling-list advice): no stencil, cheaper in both DC and rebuild. Trade-offs:

- Mask hits every masked element's DC; with many elements the rebuild impact is also large — choose by screen shape.
- RectMask2D only supports rectangular clipping; circles and other regular shapes → approximate with **Filled/polygon fakes** (many vertices, must sit in a static Panel).
- A custom UI Shader under RectMask2D doesn't clip automatically — add `UnityGet2DClipping` manually.

### Inverse masking

"The area outside the mask is visible" — two approaches: copy UI-Default.shader and change the Stencil `Comp` to `NotEqual`; or derive an Image subclass and override `GetModifiedMaterial` to set CompareFunction to NotEqual.

### UI over particles

Three methods: frame-sequence pure-UI-ization / RenderTexture + camera rendering / stencil Shader + SortingLayer.

### Material pitfalls

- Assigning a custom material directly to an Image inside a Mask gets overridden by the Mask's material — the material approach must mesh with the stencil technique.
- Transparent blending + Clamp sampling + transparent padding pixels at atlas edges to prevent bleed.

## 9. FairyGUI / NGUI Essentials and Troubleshooting

### FairyGUI

Positioning: a "dynamic post-optimization" with automatic runtime batching (lay out freely in the editor, re-sort batches at runtime), complementary to UGUI's "high authoring discipline, disaster without optimization".

- **Selection criteria**: with a built-in render pipeline both work; FairyGUI has higher dev/refactor efficiency (a clear advantage under frequent UI refactors); **on URP without a dedicated UI optimization team, choose UGUI** — SRP batching's sort rules differ from dynamic batching's and are hard to tune; unbatched, it can perform worse than UGUI. Costs: an extra editor, components aren't MonoBehaviours (debugging is one layer indirect), and built-in caching can create a "memory-leak illusion".
- **Rebatch re-trigger surface** (the FairyBatching invalidation list): adding/removing child nodes, visibility, blend-mode changes, an Image swapping Texture, animation playback, clipping/masking, draw modes, etc. — on batch anomalies, walk this list first.
- **Troubleshooting chain**: image + text batching failure → check the editor stage first (placeholder/region spec residue) → effects interleaving is a known unsolvable case → Frame Debugger hints "over 300 verts, no dynamic batching" → check Shadow/Outline vertex doubling; if you need all the effects, accept it.
- Pitfalls: loop lists shouldn't use selectedIndex (modulo misalignment); a COLOR_FILTER on every Image generates new materials that destroy batching; layered batching can split title/bg/icon into multiple synchronized List scrolls with only one layer receiving touches.

### NGUI

- **Rebuild division across four functions**: see §2 "NGUI correspondence" — `UIPanel.LateUpdate` is the main one; high `Mesh.CreateVBO` time = rebuild signal (non-UI TextMesh rebuilds show up here too).
- **DC is per Panel**: sprites from the same Atlas on different Panels don't merge; a Panel's mesh growth makes rebuild cost rise nonlinearly — Panel grouping is the first lever.
- **Heap-reduction direction**: pool vertex buffers, use unmanaged lists for dynamic IndexBuffers, pre-allocate List.capacity; measured heap can drop from 23.5MB to the 9.7MB scale.
- **Multi-resolution**: UIRoot Scaling Style + anchors + background images with crop margins; three fixes for skewed UI = Flexible scaling, sprites sized above the target resolution, Mipmaps.
- **Editor illusion**: UICamera GC in the Editor Profiler (MissingComponent proxy allocations) doesn't exist on device — a classic Editor-vs-device sample.
- Safe-area adaptation (notches): prefer RectTransform anchor adjustments with native SafeArea reads; changing the camera ViewPort or overall scale via Tween/switch has pitfalls.

## 10. 3D UI and Shader-Driven UI: The Endgame of Static/Dynamic Separation

Splitting tiny dynamic elements into Canvases eventually backfires (higher DC + hard cross-Canvas occlusion) — the endgame then is swapping high-frequency animations from "UI mesh + rebuild" to **material/shader-driven**, trading GPU and vertex-side computation for CPU rebuild. Confirm the bottleneck is on the rebuild side first (flagged in §3).

- **Minimap Mask → RawImage + UV offset**: do the UV offset inside the vertex shader for viewport movement (zero rebuild); merging the frame into the same material saves more DC.
- **Rotation animation → vs UV rotation matrix**: use fmod on `_Time.y` to prevent precision drift; note worldPosition is Canvas-local (compute the center via ScreenPointToLocalPointInRectangle).
- **Progress bar → PS alpha cutoff**: bar/ring (atan2) switched by macro; Clamp sampling + transparent edge padding to prevent bleed.
- **Supporting costs**: shader-driven UI walks its own render path, accounted separately from the UGUI batching system; vertex-channel usage like `mesh.uv2 = null` directly affects Batch counts (see the §11 pit list); custom shaders under RectMask2D need 2DClipping added.
- **Reading**: record a "rebuild time + DC" before/after pair — the payoff should show as SendWill/BuildBatch dropping with a slight GPU uptick; a noticeable GPU rise means on-screen coverage got out of hand — rein in granularity and coverage.

## 11. Common Pitfalls Checklist

Quick lookup by "symptom → root cause":

**Rebuild / CPU**

- Static and dynamic mixed in one Canvas: one animation drags a large rebuild → split Canvases by update frequency.
- Same Color/value written back every frame → dirty flags for nothing; strip redundant updates first.
- Animator driving RectTransform.Scale: assignment dirties, SendWill every frame.
- ScrollRect + Pixel Perfect: SendWill persistently high; disable Pixel Perfect for now.
- `PutGeometryJobFence` + `WaitingForJob` paired and high: UI waiting on sub-thread rebuild (more obvious on Android) — attribute to UGUI rebuild.
- Checking SendWill but not BuildBatch: an unclear measure means the wrong remedy direction (splitting vs throttling).

**Show/hide**

- Scale=0 as hide: the full-block rebuild on restore costs more.
- Assuming moving off-screen lowers DC: CPU still submits, DC doesn't drop.
- Assuming Canvas disable saves memory: vertices still count toward the shared mesh.
- The SetActive full chain: OnEnable + same-frame rebuild chain — "hiding is cheap" is an illusion.

**DrawCall / batching**

- A text element over 300 vertices breaks dynamic batching; Outline/Shadow double the vertices.
- `Image.sortingOrder` overridden by batching — set the layer on the Canvas instead.
- Frequent recoloring via Material Tint: +1 DC per material — switch to vertex color.
- Custom material on an Image inside a Mask silently fails; a custom shader under RectMask2D missing 2DClipping.
- FairyGUI COLOR_FILTER on every Image generating new materials.
- In shader-ization experiments `mesh.uv2 = null` even dropped a Batch — mind vertex-channel usage.

**Atlases / memory**

- Two ABs each referencing a same-Tag Sprite → duplicate Atlas redundancy.
- An AB-managed atlas also checked Include in Build → assets duplicated.
- ETC2 mixed with ETC1 → two format sets coexist; missing Dither naming → silently unprocessed.
- A common-atlas AB frequently Load/Unload'd → two copies of orphaned assets.
- Five checks for UI memory not releasing: unresolved reference chains (a persistently rising Destroyed count is an early warning) / wrong HideFlags / the atlas's AB not fully unloaded / RenderTexture not Released / high-frequency byte[] allocation fragmentation.
- Two Chinese font sets at +50MB each: font texture sets uncontrolled.

**Lists / text**

- Virtual list head insert/remove forgetting to fix anchoredPosition → jumps.
- NGUI/loop lists positioning via selectedIndex → modulo misalignment.
- High-frequency Instantiate of Text-containing Prefabs → mesh-array GC spikes; switch to reuse.
- TMP losing outline/shadow in a build → uncollected shader_feature keyword.
- Zero-GC failing only in the Editor → check for leftover debug code blocks first.
