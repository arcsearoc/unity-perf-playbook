# Animation Optimization Playbook

> Engine-agnostic playbook. All numbers are experience-based reference values; re-validate on target devices before relying on them.
> This file covers mechanisms, decision rules, and optimization patterns only; concrete investigation steps follow the project's toolchain.

## 1. Animation Cost Composition

### 1.1 Cost-type breakdown (see which stage the money goes to)

Per-frame animation CPU/GPU cost splits into at least six stages, each mapping to a different Profiler entry — match them up before investigating:

| Stage | Contents | Cost characteristics |
|---|---|---|
| Sampling/evaluation | Sampling clip curves over time, state machine evaluation, layer blending | Correlates with clip count, bone count, layer count, Animator count; Mecanim can be multithreaded |
| Rebinding | Animator.Initialize / RebuildInternalState: clip loading + internal structure creation | One-off spike at Instantiate / SetActive; frequent instantiation amplifies it into sustained cost |
| Skinning | SkinnedMeshRenderer transforming vertices by bone matrices | Cost ≈ skinned-mesh triangles × bone count — the CPU heavy hitter in "many characters" scenes |
| Constraints | Parent-child constraints, Aim/Constraint solving | One matrix solve per constraint; scales linearly with chain count |
| IK | Foot/hand IK solving | Character count × IK chain count; off-screen characters pay in full unless culled |
| Culling | Animator visibility culling (Cull Update Transforms / Cull Completely) | The culling policy decides whether off-screen characters keep evaluating/skinning |

The two animation systems are listed separately in the Profiler: `Animator.Update` (Mecanim) and `Animation.Update` (Legacy) are different modules — confirm which one the project uses before attributing cost.

### 1.2 What to read and what counts as over budget

- **Four core readings for the animation module** (device Profiler / performance-report convention): peak animation clip count, Animator.Update CPU mean, Animation.Update CPU mean, MeshSkinning.Update CPU mean.
- **Read thresholds off the body range, not the mean**: take 5%–95% body-range values; experience reference is each reading's CPU body-range mean < 3ms. A normal mean doesn't mean no problem — the long tail gets averaged away.
- **Skinning cost responsibility**: MeshSkinning.Update is driven by triangles × bone count; bone count mainly affects ProcessAnimationsJob, while Optimize Game Object (OGO) affects the dirty-object/write-back stage — no necessary correlation between the two; device measurement is the authority, don't infer all animation cost from bone count.
- "Too many skinned meshes" style warnings mainly affect MeshSkinning.Update and Animator.Update; if the animation page's CPU share isn't high, don't worry.

### 1.3 AnimationClip memory metrics (don't grab the wrong ruler)

| Reading | Meaning | Conclusion |
|---|---|---|
| FileSize | On-disk file size | Irrelevant at runtime |
| MemorySize (Profiler) | Runtime memory reading | Under Editor it includes serialization + original file, two copies — **untrustworthy**; on device it approximates BlobSize |
| BlobSize (Inspector Size) | Deserialized binary size | **The trustworthy device-memory reference** |

Rule: re-measure on device before drawing any animation-memory conclusion; under Editor, read the Inspector's displayed size for the device footprint.

**Memory-compression mechanism**: animation compression essentially zeroes out values too close to zero, turning curves into constant curves — not merely reducing decimal places. Therefore:

- Generic animation compression pays off clearly; Humanoid animation info already lives in Muscle space (already trimmed, few near-zero values), so precision reduction pays little — to shrink further, raise the compression Error.
- Experience reference: keyframe reduction + precision compression on FBX-imported animation saves ~80%–90% memory; post-import processing on top of the engine's best compression (stripping scale curves, truncating float precision) saves another ~40%. Hand-built AnimationClips are already small — skip it.
- Rotation compression error is in degrees; Position/Scale compression error is deviation percentage, nominally 1–100 but can be higher in practice and still work. Tuning criterion: smallest size with visually acceptable deviation.

### 1.4 Loading and packaging mechanics

- Unity asset loading = deserialization; the FBX AnimationClip serialization file already contains curve data and loads directly; **standalone .anim files store no curve data and point at the source file**, going through source-file parsing + format conversion on load.
- Consequence (experience reference): under text serialization, standalone .anim loading can cost 50×+ the FBX-embedded case (worse if edited and saved), ~2–3× under binary. It mainly hurts Editor play mode; limited impact after packing.
- Destroying an AnimatorController doesn't release its referenced Clips — you need reference counts to hit zero + UnloadUnusedAssets.
- Animation event timing: events fire after evaluation — an Animator instantiated inside an event callback only evaluates next frame; for same-frame effect call `Animator.Update(0)` on the new Animator.

## 2. Skinning and Many Homogeneous Characters: Three Routes

All routes start from the same formula: skinning cost ≈ skinned-mesh triangles × bone count, plus per-frame Transform hierarchy multiplication and write-back. Optimization splits into two layers: **patch level (CPU skinning optimization — do this first)** and **architecture level (moving skinning and animation evaluation off the regular pipeline)**. All three architecture routes are major reworks, not minimal patches — **prototype and measure before deciding**; don't roll out wholesale.

### 2.1 CPU skinning optimization (patch level)

| Technique | Mechanism | Reference magnitude |
|---|---|---|
| Transform update optimization | Global Transform reads/writes (recursive local-matrix multiplication, no caching path) can take ~30% of dynamic-bone/skinning frame CPU; cache local matrices, reduce multiplications, merge write-backs | ~30% share means it's an optimization target |
| SIMD matrix batching | Batch-compute bone matrix × BindPose matrix products with SIMD instructions, replacing element-wise multiplication | Saves 40%–50% (device-measured reference) |
| Job-ification + early dispatch | Move the main-thread LateUpdate per-bone loop to Worker threads; the dispatch script uses execution order to dispatch Jobs as early as possible, maximizing worker-thread utilization | Main-thread cost can drop to single-digit percentages of the original |
| Baking and compression | Strip static parts out of dynamic chains; reduce bone count; lower per-vertex bone influence (2 bones suffice on low-end) | Falls linearly with triangles × bone count |

- Vertex-animation alternative: flags/grass/ripple minimal effects can be baked into frame-sequence meshes via BakeMesh (memory for compute); bake time is long so do it during loading; hundreds-of-units × few-hundred-triangles units run smoothly on low-end devices.

### 2.2 GPU animation: three routes (architecture level)

| Dimension | Route A: texture skinning | Route B: Instancing + ComputeBuffer | Route C: DOTS/ECS deformation |
|---|---|---|---|
| Bone-matrix carrier | Whole-frame bone matrices written to a texture (3×4 packing saves bandwidth) | Texture (bone rows / keyframe columns) | ByteAddressBuffer, parsed by the Shader |
| Submission | Shader samples the texture and skins | DrawMeshInstancedIndirect submission | Mixed instanced submission |
| Vertex data | Regular skinned mesh | boneIDs + weights baked into UV2/UV3, only 2 bones per vertex; ComputeBuffer per-instance data on the order of a few dozen bytes per vertex | At most 4 bones per vertex |
| Graphics bar | GLES 2.0 compatible | GLES 3.x Instancing | **SM5 hard requirement** |
| Batching and scale | Bypasses the uniform-array bone-count cap; mid/low-end Android 2600 tris / 24 bones × 300 characters significantly beats Mecanim (device-measured) | Instanced submission; demos reach thousands to tens of thousands of characters | 200+ characters in a single Batch |
| Cost | More GPU bandwidth/fill; animation events and blending need custom work | Custom pipeline | Entire animation system built from scratch (clip format, layers, blending) |

Route notes:

- **Route A**: after writing all frames' bone matrices to a texture, different characters sample different frame ranges — multi-character desync solved naturally; the matrix's last row is always (0,0,0,1), so 3×4 transmission saves bandwidth. Pitfall: extracting rotation from a clip — confirm euler vs quaternion; rotation quaternions must have unit norm.
- **Route B**: per-vertex bone indices and weights baked into UV channels, instance data compressed to a few dozen bytes per vertex; Indirect draws thousands of characters in one call.
- **Route C**: CPU side computes SkinMatrix = (inverse of root bone world matrix × bone LocalToWorld) × BindPose in parallel Burst Jobs, then sends to GPU; layering convention "play only the top layer"; Cross Fade via linear interpolation of old/new curves; Additive unimplemented; no general DOTS Animator component yet — the whole system must be built.

### 2.3 Batching and outfit swapping (adjacent problem)

- Skinned batching precondition = **shared bones + identical material**; SkinnedMesh doesn't support static/dynamic batching — the only way out is rebuilding the mesh.
- Outfit swapping: match by bone name, then CombineMeshes to rebuild the SkinnedMeshRenderer — account for batching gains together with mesh-rebuild cost.
- Overwriting sharedMesh takes effect directly (SkinnedMeshRenderer has no "refresh" function), but triggers an internal renderer rebuild — analyze case by case under heavy high-frequency use.

## 3. Animator State Machines and Blending

### 3.1 Frame-skipping evaluation and bone interpolation

- Animation evaluation cost = sampling + hierarchy multiplication — essentially independent of render frame count. An engine-level optimization pattern (mature practice in external engines' animation modules): run evaluation at a fixed low frequency (e.g. 30Hz), and have the render side do **LerpBoneTransforms frame-skipping interpolation** on bone transforms, decoupling the state machine's four-state combinations from evaluation frequency — evaluation CPU no longer grows proportionally with render frame count.
- Transferable conclusion: on Unity high-frame-rate devices (60/120fps), the animation-side gains are mainly in skinning/Transform; evaluation can be down-clocked and amortized; when building a custom animation framework, design evaluation frequency and submission frequency as separate knobs.

### 3.2 State machine simplification = memory savings + dynamic loading

- One giant Controller carrying every Clip: memory-resident, slow initialization (Initialize/RebuildInternalState). Split pattern: keep only a small core set of Clips in the state machine; peripheral action Clips load/replace dynamically on demand — **state machine simplification is itself a memory and initialization optimization**.
- **Runtime replacement endgame**: per-item `override[name]=clip` cost grows with the Controller's Clip count (50ms scale on device at 70+ clips); `ApplyOverrides` is no silver bullet — still slow and producing heap allocations. Endgame = **pre-build N finished AnimatorOverrideControllers and swap the runtimeAnimatorController reference wholesale at runtime**, dodging the double cost of per-item override + ApplyOverrides.
- Timing rule: dynamic AddClip / replacement happens at scene switches, not frequently in combat.
- NPC-scene memory: Humanoid retargeting lets multiple characters share one set of Clips (common idle/wave etc.), reducing the maintained animation volume from "characters × actions" to "actions".

### 3.3 Blending and state machine behavior pitfalls

- **BlendTree weight** = weighted average over time-normalized Clips; blending **variable-length Clips** makes output duration drift with parameters — logic depending on animation events or reading Duration must watch out.
- **UI open/close animations**: do-nothing empty state + OnStateExit disabling components; pitfall = re-entry still goes through the empty state, and **Write Defaults is checked by default → animated properties don't restore**; first-frame flash → save the Prefab in the fully-open state.
- **Off-screen update check**: Cull Update Transforms / Cull Completely decide whether off-screen characters keep evaluating/skinning; **Cull Completely freezes RootMotion characters off-screen** — any culling policy must verify "off-screen → back in view" behavior; updateWhenOffscreen also affects per-frame SMR Bounds updates.
- Tooling side: when batch-editing Transitions via UnityEditor.Animations API, sub-state-machines and BlendTrees need recursive traversal.

## 4. Particles

### 4.1 Cost breakdown by metric

| Stage | Contents | Cost characteristics |
|---|---|---|
| Emission | rate × lifetime, startCount, Burst | The source of particle counts; watch Burst single-frame peaks separately |
| Simulation | Per-particle updates + modules (color/size/UV/collision response) | CPU side, linear with on-screen particle count; module count stacks |
| Collision | World collision / particle-particle collision | Expensive — enable on demand, not all on by default |
| Screen coverage | Large alpha-transparent particles overlapping | The GPU fill heavy hitter, often more painful than simulation |
| Rendering | Particle count × materials/textures | Every material and every mesh particle is a Batch candidate |

### 4.2 Decision rules

- **Off-screen pause**: off-camera particles should pause/stop to save CPU; but **there's a spike the moment they re-enter view** — simulation resumption, catch-up, and Batch rebuilds concentrate in one or two frames. Validating a pause policy requires recording the frame-rate curve across "off-screen duration → return"; steady state alone isn't enough.
- **On-screen particle count reference caps**: experience reference values — total active particles on screen ≤400, particle system count peak ≤600 (low-end) / ≤1000 (mid-high-end), single emitter ≤50 (same metric basis as thresholds.md §2/4 particle rows); beyond that, split emitters and batch fade-in/out. On device, read the 5%–95% body range, not instantaneous peaks.
- **Interaction with Overdraw**: smaller particles, softer edges, and fade-out curves reduce screen coverage — often bigger gains than cutting particle counts. First tell whether the particle page is high on CPU (simulation) or GPU (fill/batching); don't mix the two metrics.
- **GC in callbacks**: ParticleSystem callback/event APIs returning arrays by default produce heap allocations — use the NonAlloc overloads.
- **Pooling parent/child split**: components on the parent node, ParticleSystem on children; Activate/Deactivate operates on children only, the parent uses component Enable/Disable — hiding via Scale=0 keeps particles running and wastes CPU.

## 5. Common Pitfalls Checklist

1. Taking the Profiler's AnimationClip MemorySize as a device value under Editor (serialization doubles it, untrustworthy) — device conclusions read the Inspector's displayed size.
2. Standalone .anim files load far slower than FBX-embedded (source-file parsing + format conversion); mainly hurts Editor play mode.
3. Destroying an AnimatorController doesn't release its Clips — need reference counts at zero + UnloadUnusedAssets.
4. Animation events fire after evaluation: an Animator instantiated in an event callback evaluates next frame; for same-frame effect call `Animator.Update(0)`.
5. Cull Completely + RootMotion characters freeze off-screen; any culling-policy change must verify off-screen → back-in-view behavior.
6. BlendTree blending variable-length Clips — output duration drifts with parameters.
7. UI animation re-entry through the empty state + Write Defaults checked by default: properties don't restore; first-frame flash needs the Prefab saved fully open.
8. Pure vertex-animation meshes falsely frustum-culled — fix bounds manually.
9. Bones are billed by setting: 40 configured but 30 used still costs as 40.
10. Rotation quaternions extracted on GPU skinning routes with norm ≠ 1 error out directly; low-end tex2Dlod sampling adaptation needs measurement.
11. Overwriting SkinnedMeshRenderer.sharedMesh has no refresh function — takes effect directly but triggers an internal rebuild.