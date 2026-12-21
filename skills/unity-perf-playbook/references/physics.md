# Physics Optimization Playbook

> Engine-agnostic playbook. All numbers are experience-based reference values; re-validate on target devices before relying on them.
> This file covers mechanisms, decision rules, and optimization patterns only; concrete investigation steps follow the project's toolchain.

## 1. Physics Cost Factors

### 1.1 Budget and breakdown

- Physics.Simulate CPU: **reference <3ms**, and always read the 5%–95% body range — a normal mean ≠ no problem; the long tail gets averaged away.
- Physics.Processing cost has three factors: ① **Contact count** (most common; each pair of colliding colliders produces one pair — a high count must be pair-verified for plausibility); ② **Rigidbody API usage** (velocity/center movement across many characters is expensive; prefer Transform.position for static presentation); ③ **calls per frame** (see 1.2).
- Pre-check flow: value over budget → split Simulate/Processing time from **call count** → decide "genuinely expensive per call" (Contacts/API/shape) vs "inflated call count" (catch-up amplification) → only then discuss component-level replacement.

### 1.2 Catch-up amplification: physics time is a symptom, not a cause

- Defaults: Fixed Timestep 0.02s (physics + FixedUpdate run every 20ms) + Maximum Allowed Timestep 0.333s (no more physics calls once a frame exceeds 333ms) → up to 17 calls per frame; a 200ms frame triggers physics 10 times.
- Corollary: **the worse the project stutters, the higher the physics cost** — the whole scene stutters first, physics catches up and amplifies. Check per-frame call counts first; don't jump to suspecting the physics engine.
- Timestep tuning: projects with zero physics needs can go 0.05–0.1; light-physics projects try 0.033–0.05 and verify behavior on device.
- **Knock-on warning**: changing Fixed Timestep also changes **FixedUpdate frequency** — audit the project's FixedUpdate dependencies before changing it.

### 1.3 Quantity reference lines (experience-based, verify on device)

| Item | Reference |
|---|---|
| Physics.Simulate CPU mean | <3ms (read the body range) |
| Rigidbody count (mobile) | <50 |
| Static collider count | <100 each, lower is better |
| Dynamic collider count | <100 each, lower is better (static = no Rigidbody, dynamic = with) |
| 100 rigidbodies fully inter-colliding, low-end device | <10 frames; above that is an over-budget signal |

### 1.4 Component and shape selection

- Selection order: **CharacterController > Rigidbody**; Box/Sphere/Capsule > MeshCollider (check Convex when unavoidable); "uneven terrain + gravity presentation" can be carried by NavMesh, bypassing physics computation entirely.
- Query-side shape efficiency order: **Sphere > Capsule > Box >> Convex (GJK) >>>> TriangleMesh (BVH + per-triangle)**; use dedicated simple colliders for queries — don't query with complex collision shapes.
- **Simulation switch**: physics force-enables automatically by default; with zero physics needs, disable autoSimulation (but it **fails to disable when the scene contains Triggers or cloth**), or set Simulation Mode to Script (raycast checks and particle collisions still work). **A static Collider costs time as long as it's in the scene** — a pure-static-box + raycast scene can disable it outright.
- **UI ghost colliders**: UI frameworks often auto-attach BoxColliders (even Rigids) to every UI element for click detection; on-screen UIs colliding with each other makes the physics page spike when a panel opens — turn off UI-layer self-collision in the Layer collision matrix.
- **Distance culling**: objects that are Active + have a Rigidbody/CC + aren't Sleeping **simulate at any distance**; open worlds must control Rigidbody enablement by distance themselves.

### 1.5 Queries, callbacks, and NonAlloc

- Raycast cost ∝ scene triangle count: narrow with maxDistance + LayerMask; a huge AABB object (large terrain/building) sharing the same query structure with small objects slows down every ray.
- **NonAlloc capacity semantics**: the buffer capacity of Raycast/OverlapNonAlloc is the cap — **it silently truncates when full, no error**; the return value is only the actual hit count. Too small a buffer misses hits, too large wastes memory; preallocate at module level, don't new per frame.
- **ContactOffset**: two colliders count as touching when their distance is below the sum of their Offsets (default 0.01); "BoxCast clearly didn't touch but reports contact" is not floating-point error — shrink the value to narrow the boundary.
- **The callback bill**: instantiation and GC allocations inside OnTrigger/OnCollision callbacks all count toward the physics module — "physics data looks fine but cost is high": check the callback code first; 2D managed callbacks have unavoidable system-side wrapper allocations — switch high-frequency contacts to GetContacts pull-style.

## 2. Cloth / Destruction / Vehicles

### 2.1 Cloth and spring bones

- Two routes: **bone-chain spring cloth** (bones act as physics hinges; far fewer bones than vertices — the mobile workhorse) vs **vertex cloth** (Cloth component, mass-spring model + constraints, finer but heavier). Load from light to heavy: bone springs < bone cloth < boneless-mesh springs < mesh vertex cloth.
- Cost scale (device reference): vertex cloth at the same effect costs about **4×** the bone chain (mobile-scale relationship); on PC the two are comparable. Plugin/framework routes are not free lunch.
- Bone-chain limits: the component must sit on the **Animator's parent node** to take effect; it can't combine with Optimize Game Object (the C# layer needs bone references); only 1–2 chains show obvious bending — quality depends on chain count.
- **Biggest pitfall: Deactivate doesn't stop it** — disabling the cloth component or GameObject doesn't stop the physics solve (physics continuity); the character must be **removed from the scene** to stop it. Present cloth also defeats manual autoSimulation disabling. Cloth is the canonical "unclosable physics".
- Authoring pitfall: not splitting cloth regions out and simulating the whole mesh — high memory and performance at once.
- Acceleration mode (Jobs approach): a unified scheduler moves physics computation to Worker threads; dispatch Jobs earlier; mark non-physics vertices/bones static to cull them; trade one frame of delay + interpolation prediction for time (cost: slightly lower collision accuracy); increase merge-vertex distance to reduce particles; disable normal/tangent updates when rendering doesn't need them.
- Spring math foundation: explicit exponential / **halflife-parameterized implicit damper** (stable at any dt); of the three damping states, **critical damping** (fastest, no oscillation) is most used in games with the fewest parameters; when multiple springs share parameters, precompute the exp decay terms and batch them.
- Anti-clipping and boundaries: surface penetration, manual colliders, connection-mode merged/split bones, max displacement/rotation limits. But large-amplitude animation (rhythm/dance genres) ultimately needs **design-side** backstops — plan body-region extents, swap multiple outfits by size; springs only cover the general-motion layer.

### 2.2 Destruction and deformation

- **First principle: pre-generate fragments, don't compute at runtime.** Runtime fragment generation produces a visible spike on the trigger frame and also inflates asset-unload time; the pre-placed-fragment version is significantly better on frame rate.
- Splitting mechanism: **Collider vertices are the fracture split points** — optimize Collider vertices first (remove unnecessary ones), saving computation and staying sane; secondary-fracture steps **≤2** (usually 1 suffices); more Extra Points = smaller fragments and more computation.
- Asset bill: fragment transparent rendering costs ~0.5ms more than no fragments (scale reference); script-generated fragments can't be saved as assets — solve the "pre-generation" pipeline cost yourself (pre-place in the scene or rebuild during loading).
- Mesh deformation frameworks: Jobs+Burst CPU-side deformation (Blend/Twist/Bulge style) is fast, but **each deformation instance = one mesh copy** — N on screen = N copies of memory, must be accounted; selection maxim — **for speed use Shaders (vertex/fragment); use a CPU deformation framework only for modularity and ease of use**. The CPU-side ceiling is always the GPU approach.

### 2.3 Vehicles and "character standing on a moving platform"

- Settled pattern: CharacterController + **all displacement in FixedUpdate** (otherwise jitter); no need to parent to the vehicle — record the vehicle's per-frame relative displacement and add it to the character; ground height via a vertical raycast onto the vehicle's top surface, not simulated gravity.
- Three anti-rules for FixedUpdate: Input goes in Update (input events in FixedUpdate repeat or get skipped); during stutter, catch-up runs it multiple times per frame, worsening drops and heat; FixedUpdate can't dynamically lock frame rate — slow-frequency tasks use coroutines/timers, not FixedUpdate.

### 2.4 Physics × netcode: where physics runs in strongly synchronized games

Physics in online/server-authoritative projects is an architecture question; only decision-level conclusions here:

- **Sync model selection**: 100+ player maps (battle-royale style) don't pick lockstep — shooter feel needs instant feedback, full broadcasts breed aimbots/wallhacks, input distribution is data-heavy; **state sync is more realistic** (logic on the server, clients draw from state). Lockstep only becomes viable at MOBA-scale ~10 players.
- **Servers running full PhysX is too expensive → five-option spectrum** (low to high cost): ① simplified 3D math only for hit-critical checks; ② **2D physics replacing 3D** (drop the height axis, planar collision only — high value); ③ client-authoritative + server data validation; ④ client-authoritative + strict anti-cheat (cheat checks can replay offline, making 3D physics viable since it isn't real-time); ⑤ don't do it yet.
- **Main latency counters**: lag compensation + client input prediction (standard in state-sync architectures); a feel compromise — clients show prediction first while authoritative numbers still come from the server.
- **Float precision × lockstep**: 2–4 decimal places for position sync suffice; ×1000 and round before computing fixes cross-endpoint desync (mind overflow limits); fixed-point is safer — float error accumulates to unacceptable levels. Small-team assessment: below top-tier scale, precision is often not the system bottleneck — **logic/presentation separation is the biggest cost**.
- **Performance interpretation hooks**: measure server per-match logic cost in "ms per match", not process frame rate (20ms/match is a common pressure line); reduce server load with vote validation (involved client sends the result + several clients recompute and vote).

## 3. Common Pitfalls Checklist

1. High physics cost is actually catch-up amplification — the worse it stutters, the worse the physics; check per-frame call counts first.
2. UI auto-attaching BoxColliders/Rigids — the physics page spikes when a panel opens.
3. autoSimulation disable fails when the scene contains cloth or Triggers.
4. Deactivate doesn't stop cloth/destruction physics — remove the object from the scene.
5. RaycastNonAlloc buffer silently truncates when full — missed hits, no error.
6. ContactOffset sums cause "no computed contact but reported contact".
7. Huge Colliders sharing a layer query with small objects slow every ray; rays without maxDistance/LayerMask.
8. Multithreaded high-frequency Physics.CheckCapsule crashing PhysX (observed on PhysX 5.3.x; verify against the target engine version) — two CheckSpheres work around it.
9. Instantiation and GC allocations written inside collision/trigger callbacks all count as physics cost.
10. System-side wrapper allocations in 2D collision managed callbacks are unavoidable — switch high-frequency contacts to GetContacts pull-style.
11. Using Collider.bounds for distance culling — it's a world-space AABB that changes with rotation.
12. Faraway Active rigidbodies simulate as usual — missing distance culling.
13. Many characters moved via Rigidbody.velocity — static presentation should use Transform.position.
14. Deformation/destruction effects: N instances = N mesh memory copies.