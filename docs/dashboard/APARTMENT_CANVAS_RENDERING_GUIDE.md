# Apartment Canvas 3D rendering guide

Use this guide to build a recognizable room, compare it with reality and carry the result into an interactive HomeHub view. **Judge the whole image at its intended size first.** A better shadow or more accurate pixel value can still produce a less believable room.

| Start here | Authority |
| --- | --- |
| What to do next | [Current decisions and evidence in #217](https://github.com/agatte/home-hub/issues/217) |
| What goes where | [Physical evidence and measurements in #192](https://github.com/agatte/home-hub/issues/192) |
| How it should feel | [Design language](APARTMENT_CANVAS_DESIGN_LANGUAGE.md) and the September 1 reference reviewed in its approved context |
| How it moves | [Director board](APARTMENT_CANVAS_DIRECTOR_BOARD.md) and the current owner direction on #217 |
| How controls behave | [Live state in #184](https://github.com/agatte/home-hub/issues/184) |
| Where work may run | [Storage and job runbook](APARTMENT_CANVAS_RUNBOOK.md) |

This is a production method. It does not approve a renderer, a physical measurement, a visual candidate or deployment. Keep real photos, identifiable scene files, camera paths, scans, logs and renders in approved private storage. GitHub gets methods, decisions, aggregate findings and links to project records. Keep the original scene and an independent rollback copy. Use a new study for experiments.

**Quick links** · [Next test](#next-test) · [Lessons](#lessons-from-the-living-room) · [Capture](#capture-only-what-is-missing) · [Camera](#match-the-camera) · [Light](#light-the-room) · [Surfaces](#build-surfaces-that-hold-up) · [Troubleshooting](#diagnose-before-rebuilding) · [Motion](#carry-the-look-into-motion) · [Tool choices](#tool-choices) · [Review](#review-and-handoff)

## Next test

Keep Living 26 as the working baseline. Treat the contrast study as a diagnostic. The owner found the lighting somewhat more realistic and the **overall image much more computer-generated**. Reject that look as a preset. Keep the ability to rebalance lights cheaply.

1. Choose a morning photograph with visible window, floor, sofa and table. Record differences in layout, switches, time and lens. Use an older image for stable features. Keep the current plant arrangement. Reserve a second angle for verification.
2. Match the camera and compare an overlay of fixed edges before adjusting appearance. If the camera changes, render a fresh control and light layers together. Old screen-space layers apply only to their original view.
3. Save linear light groups, unfiltered beauty (the complete image), denoising guides and object masks. Fix the exposure, view transform, resolution, samples, seed and denoiser. Reconstruct the original balance and verify it against the unfiltered beauty.
4. From that same data compare the original and revised balance **through the identical processing chain**. Separately toggle denoising on a single mix. Inspect rug weave, pillow edges, table reflection and the boundary under the sofa. This separates a lighting failure from a filtering failure.
5. Keep a candidate only if the whole room improves at dashboard size and survives the second view. If it still looks synthetic, inspect the light paths and material response below. Do not reopen every prop.

Show the owner one matched comparison and the recommended result. Keep technical variants available behind it. If neither wins, preserve the baseline and state what failed.

## Lessons from the living room

| Study | What happened | What carries forward |
| --- | --- | --- |
| Through 16 | Camera and lighting changes could hide or exaggerate furniture differences. A camera jump and choppy playback hurt the experience. | Preserve the room evidence, use continuous motion and measure playback separately. [Earlier decisions](https://github.com/agatte/home-hub/issues/217#issuecomment-7780922065) |
| 17–19 | Daylight improved some surfaces but weakened the blind pattern. An added weave looked striped. Seat deformation produced a seam artifact. | Change one cause at a time. Inspect silhouettes, material scale and seam contact in separate controls. |
| 20–22 | Photo-derived fabric, physical piping, carved wood, pillows and throw improved close shots. | Keep useful assets. Require a visible benefit at room distance before another detail pass. |
| 23–26 | Placement, floor, blinds, grow light, soil and plant shapes evolved. A review light passed through a canopy. Softer highlights and irregular openings improved the monstera. | Keep the provisionally accepted plant. Check light geometry as well as mesh collisions. Record review-only lighting separately from saved scene lights. |
| 27 | Four reusable lighting layers worked. Stronger window fixtures lifted the seat. A brighter sky and lower fill improved window contrast but darkened the rug and lost surface detail. | Keep the method. Reject the result. Match viewpoint and processing before attributing the cause. |

### How to read the contrast experiment

A single 896 × 560, 14-sample Cycles test took about 21 seconds. A later recomposition took about half a second without tracing the room again. These are local observations at preview quality. The light groups summed to the raw result within a relative absolute error of roughly 6 × 10⁻⁸. That verifies the arithmetic only.

| Displayed brightness, approximate 0–255 | Window | Seat | Rug |
| --- | ---: | ---: | ---: |
| Older morning photo | 227 | 39 | 177 |
| Study control | 186 | 92 | 150 |
| Raised window fixtures | 179 | 110 | 164 |
| Contrast experiment | 240 | 35 | 86 |

The numbers are medians of small manually selected patches using weighted display RGB. The photograph used a different viewpoint, lens, furnishings and camera processing. These values are neither lux nor physical reflectance. The new mix brought two readings closer while losing much of the illuminated floor. It also used different denoising. A single score would reward the wrong outcome.

## Capture only what is missing

| Question | Smallest useful evidence | Limitation |
| --- | --- | --- |
| Does the room read correctly? | Existing wide photo and a second angle. If stale, take a landscape 1× view from the kitchen, a front view near the TV and a side step under unchanged blinds and switches. | A single view hides depth and camera errors. |
| Is an object the wrong size? | Verified product variant or one measured span with visible endpoints. | Nominal plans and scan estimates must be reconciled with #192. |
| Do walls and openings disagree across views? | Optional local [RoomPlan scan](https://developer.apple.com/documentation/roomplan) on a supported LiDAR device. Check an independent dimension and joins between rooms. | Recognized furniture is approximate. Depth alone cannot recover fabric or lighting. |
| Is a shape difficult to model? | A short overlapping arc around it, a second height and a separate check view. Move sideways, retain texture in frame, avoid motion blur and changing zoom. | Glass, mirrors, blank walls and moving leaves can break tracking. |
| Is a material wrong? | A broad face under soft light plus an oblique close-up with a scale cue. | Hard shadows and reflections in the source can become permanent false lighting. |

Use originals where available. Keep lens metadata, crop and orientation. Avoid mixing edited phone images into a solve without recording the processing. Never ask for a complete rescan to solve an isolated lighting problem.

The couch video yielded a connected [COLMAP](https://github.com/colmap/colmap/blob/main/doc/tutorial.rst) reconstruction across 176 sampled views with 20,014 sparse points. Repeat views still disagreed by about 80 pixels near one arm. Registration supports overlap. Scale remains unverified. Check loop closure by comparing landmarks on the return trip. Tie scale to independent measurements, inspect drift and exclude weak regions before projecting textures.

## Match the camera

- Start with the original image dimensions, crop, horizon and lens. Distinguish 35 mm equivalent focal length from physical lens length. Account for phone stabilization and lens correction. Avoid correcting distortion twice.
- Use the door frame, window corners, wall junctions and floor edges. Spread points across the image and across depths. Keep some landmarks out of the fit. Avoid soft furnishings and objects that moved.
- For a rough alignment, use vanishing lines and a [fixed camera overlay](https://80.lv/articles/creating-a-watchmaker-s-house-in-substance-ue4). For known 3D points, use [OpenCV camera pose estimation](https://github.com/opencv/opencv/blob/4.x/modules/calib3d/doc/solvePnP.markdown) with camera intrinsics and distortion. Convert world-to-camera pose to the renderer’s camera convention, including axis signs. Project the points back into the final crop.
- Record median and worst errors on held-out landmarks in pixels and relative to image width. Inspect the overlay. A common shift suggests framing. Growing edge errors suggest distortion or lens mismatch. One bad object across views suggests a geometry question for #192.
- Lock the approved pose, field of view, lens shift and aspect ratio. Compare photos and renders with a wipe only after alignment. Otherwise show side by side and name the mismatch.

A fixed reference camera helps diagnosis. The finished experience still needs free exploration.

## Light the room

1. Begin with the exterior, actual openings and blind angles. Inspect a neutral material preview for direction, occlusion and bounce. Use real sun streaks only when the orientation and time support them.
2. Check where daylight lands. Follow it from the window onto the table and floor, under the chair and into the far corner. Check the exterior through the glass separately from the light illuminating the furniture.
3. Add practical lamps and grow lights with their actual positions and switching states. Inspect emitter size, direction and clearance. If a hard line cuts through a leaf or cushion, check the emitter plane before editing the surface.
4. Record artistic fill lights and their purpose. Disable one group at a time to catch duplicate bounce, a wall hotspot or a flattened room. Preserve shadow detail beneath furniture. A black contact outline is a poor substitute for physical contact.
5. Choose a single color-management path. Record exposure, white balance, view transform and look. Avoid applying tone mapping twice. Assess bright windows, neutral walls and deep upholstery together.

### Reuse one render

Use [Cycles light groups](https://docs.blender.org/manual/en/5.0/render/layers/passes.html#light-groups). Assign the world and all contributing emitters deliberately. For this room, separate sky, window fixtures, interior lights and grow light. Isolate a specific interior fixture only if it needs independent adjustment.

- Save floating-point, scene-linear EXR layers and the raw combined output. Keep diffuse, glossy, normal, albedo and depth passes when they answer a specific question. Use masks to inspect regions without cutting out their shadows.
- Sum each group times its gain in linear space. Start with all gains at one. Compare the sum to the raw output before filtering. Investigate residuals, missing emitters, alpha, backgrounds and clipping before tuning.
- Reuse layers for intensity or color changes at fixed geometry and view. Apply the same denoise settings to both sums and then the same display transform. Save the gains and control identity.
- Re-render for a changed camera, source position or size, blind angle, surface response or geometry. Rebalancing a layer cannot cast a new shadow or reveal a hidden surface.
- For missing texture, compare a native crop before and after filtering. Try the [Blender denoise node](https://docs.blender.org/manual/en/5.1/compositing/types/filter/denoise.html) with matching albedo and normal guides. If detail is missing in the raw view too, check texture resolution, UV scale, focus, samples and filtering first.

## Build surfaces that hold up

Model from large to small. Verify silhouette, thickness, gravity, support and collisions in a neutral view before adding texture. Look at an oblique angle to reveal floating objects and razor edges. Budget detail by how much of the final view it occupies.

| Surface | Construction and response | Common failure |
| --- | --- | --- |
| Sofa, pillows and throw | Shape compression and folds first. Use geometry for seams and fringe that break the silhouette. Vary pile direction and roughness at real scale. | Painted creases, hovering trim, uniform inflation or visible repeating weave |
| Wood and floor | Align grain with boards and carved pieces. Use small bevels and restrained roughness variation. Check a grazing reflection. | Printed-on grain, mirror finish or uniformly dark floor |
| Foliage and soil | Vary curvature, leaf thickness cues, transmission and vein direction. Shape holes around veins. Recess soil and give larger fragments physical relief. | Cutout leaves, identical openings, plastic highlights and flat soil disks |
| Glass and metal | Check thickness, normals, rim highlights, the reflected environment and physically plausible roughness. | Invisible glass, white outlines or reflections with no source |
| Walls, blinds and rug | Check scale, slat depth, diffuse bounce and subtle surface response. Inspect both window and floor at room size. | Perfectly even fill, excessive bump or texture erased by denoising |

In a physically based material, base color describes pigment, roughness spreads highlights, normal maps alter apparent surface direction and displacement changes the surface. Use color management appropriate to the file. Roughness, normal and height maps are data. Check normal orientation on export. Remove captured highlights and shadows where feasible before relighting a photo texture, as in [Quixel’s asset processing](https://dev.epicgames.com/community/learning/courses/y73/unreal-engine-realityscan-asset-processing-by-quixel/zrwq/unreal-engine-realityscan-processing-steps). Keep useful irregularity rather than applying uniform noise.

## Diagnose before rebuilding

| Symptom | First isolation test | Change only if confirmed |
| --- | --- | --- |
| Correct objects but a synthetic room | Compare full-frame silhouettes and light direction at dashboard size, then a neutral render | Camera, bounce or physical relationships |
| Brighter window setting makes the sofa brighter | Inspect sky and window-fixture passes independently | Separate visible background and indoor illumination |
| Better contrast but lifeless textures | Same raw image with and without denoising, then same filter on both lighting mixes | Sampling, denoising guides, light distribution or roughness according to the result |
| Floor stays dark while wall glows | Inspect diffuse versus glossy passes, blind obstruction and source placement | Window direction or floor reflectance before raising all lights |
| Repeated or stamped appearance | Inspect grazing view, silhouettes and texture tiling | Vary shape, orientation and material scale within real limits |
| Excellent still, poor motion | Slow walk with stops, view changes and a high cutaway | Missing backs, texture shimmer, camera jumps, shader compilation or loading stalls |
| Desktop looks right but browser looks wrong | Compare a fixed glTF view with the same environment, exposure and color transform | Exported normals, material channels, texture color space or environment lighting |

If repeated changes fail at the same scale, stop. Restore the control, name what the last test ruled out and change the hypothesis before spending another full render.

## Carry the look into motion

Retain one editable scene with stable object identities and real units. Derive a lighter interactive representation. Keep the offline reference as a visual benchmark, as in [Epic’s path-tracing workflow](https://dev.epicgames.com/documentation/en-us/unreal-engine/path-tracer-in-unreal-engine).

- Bake stable indirect illumination where appropriate. Leave switchable devices and varying daylight separately controllable. Check the off state for stale baked pools of light. Check reflections and shadows while moving.
- Use [Three.js material maps](https://threejs.org/docs/pages/MeshStandardMaterial.html) supported by the actual viewer. Inspect UVs, tangents, material extensions and fallback appearance. Reduce hidden cost with instancing, sensible texture sizes and distance-based detail. Keep backs visible from required cutaway views.
- Compare the same camera in the reference and viewer. Run a continuous approach, turn, stop, overhead cutaway and return. Avoid projection snaps. Check that controls remain accessible and motion can be reduced or skipped.
- Measure on the intended device. Record resolution, render scale, load time, memory if available, frame-time median and slow frames during movement. Separate cold start from warm playback. A preview screenshot, renderer stub or software callback count cannot establish smooth physical playback.
- A public scan test looked convincing near capture viewpoints but broke down overhead. The older apartment viewer used earlier geometry and lacked verified live performance. Neither establishes current room performance.

### Private Home motion package

Build the data package locally from reviewed frame-packs, the Studio projector geometry, and the lossless fire textures. The builder deduplicates exact JPEG bytes and keeps the accepted projector plates and camera timing. Run it with the same Python environment used for the offline renderer.

```powershell
python scripts/build_apartment_motion_package.py --base $basePacks --startup $startupPacks --bare $barePacks --replacement-startup $revisedPacks --webp $fireWebp --png $firePng --renderer $studioRenderer --output $privatePackage
```

Point `HOME_HUB_APARTMENT_MOTION_FILE` at the absolute path of the finished SQLite file outside the checkout and static build. For an update, build to a new file and keep the previous one for rollback. An empty setting leaves the standard Home layout available. The inspection walkthrough has a separate setting.

Only direct owner sessions can request the package. Home holds original frame bytes in bounded page memory, clears them when the tab is hidden, and reauthorizes when it becomes visible. Verified display readings take priority. When none are available, Home illustrates activity without reporting device power. Two consecutive polls select Desk for a fresh, unopposed desktop face at the desk, or Cinema for accepted Latitude Watching with a current positive report within 30 seconds. Desktop video alone cannot select Cinema. The camera finishes its turn before following the latest confirmed scene. Other activity and privacy holds select Rest. The screen lighting and fireplace in this illustration are artwork. **Appearance & details → Preview bedroom animation** runs the illustrative sequence without device requests. Exit returns to the reported state. Reduced motion uses stills.

Review the actual Home layout on desktop and phone at the intended size. Compare Rest, Desk and Cinema and check lighting access, ignition through the first continuous frame, and exit or lock during playback. Check a second run separately from cold loading. When an original frame arrives late, Home holds the previous plate and resumes the camera clock when the next frame is ready. The seven-second camera timing applies with the frames available. A fireplace that is already powered keeps its own phase through buffered turns.

## Tool choices

Reuse working local tools first. The following projects are candidates or references. No alternative below has demonstrated a better complete HomeHub room. Check license, active maintenance, dependency and device compatibility before adopting a particular version. Pin the tested revision and keep a rollback route.

| Project | Use when | Trial and reason to stop |
| --- | --- | --- |
| [OpenCV](https://github.com/opencv/opencv) and [COLMAP](https://github.com/colmap/colmap) | Existing local route for camera alignment and overlapping imagery | Compare held-out edges and return views. Reject a drifting solve even if all images register. |
| [fSpy](https://fspy.io/) and [Blender PnP Solver](https://github.com/giancarlov93/blender-pnp-solver) | A perspective starting point or a UI for known landmarks | Compare against a manual overlay. The PnP add-on needs dependencies. Check Blender compatibility before installation. Use existing OpenCV when it suffices. |
| [Open Image Denoise](https://github.com/RenderKit/oidn) | Fine fabric vanishes in low-sample images | Use Blender’s existing integration first. Compare guided and unfiltered crops against a higher-sample region. Reject smeared pile or false edges. |
| [BlenderProc](https://github.com/DLR-RM/BlenderProc) | Repeated camera, depth and segmentation exports become a maintenance burden | Reproduce one pose and mask. Keep the existing Blender scripts if the framework adds setup without reducing repeated work. |
| [glTF Validator](https://github.com/KhronosGroup/glTF-Validator) and [Sample Renderer](https://github.com/KhronosGroup/glTF-Sample-Renderer) | Isolating export errors from application shading | Run locally on a small representative asset. A clean validation report does not certify a visual match. |
| [Three.js GPU path tracer](https://github.com/gkjohnson/three-gpu-pathtracer) | Comparing a stationary browser view to the offline image | Test motion, accumulation reset and target GPU support. Review the [announced WebGL transition](https://github.com/gkjohnson/three-gpu-pathtracer/issues/779) before committing to a backend. |
| [Brush](https://github.com/ArthurBrussee/brush) and [PlayCanvas relighting](https://developer.playcanvas.com/user-manual/gaussian-splatting/building/relighting/) | A photo-based reference for a hard static area | Test one small scene locally. Relighting uses proxy geometry. Reject missing backs, bad overhead views or unreliable switching. AMD support does not guarantee adequate performance. |

A new engine earns a trial only when an identified viewer limitation persists with a validated asset. Compare one representative room on the same device and route. Include setup, conversion, controls and ongoing maintenance in the decision. Never upload private scenes to public validators or hosted generators.

## Review and handoff

The scene lead owns the common camera, source version and final assembly. Each specialist changes one agreed component and checks it against the same control. Return defects to the component owner. An independent reviewer can compare the room blind to variant names before seeing technical scores.

1. **Whole room.** At actual display size, does it feel more like the home? Check visual hierarchy, depth, believable materials and placement. If the overall image regresses, reject it even if a numerical measure improves.
2. **Evidence.** Compare against the actual room for physical likeness and side by side with the September 1 reference for artistic quality. If unavailable, mark that comparison pending. Preserve disagreements rather than changing measured geometry to match an illustration.
3. **Second view.** Confirm the improvement survives another angle and relevant light states. Use native detail crops to diagnose visible flaws. Verify contacts, unchanged objects, texture availability and a clean reopen of the saved copy.
4. **Interactive delivery.** Verify the route, cutaway, lighting controls, performance and target device separately. Keep visual acceptance, physical verification, software checks and production rollout distinct.

### Reusable study record

Copy this into the private study record. Summarize only the durable decision and next check on the owning issue.

```text
Room / date / owner / working baseline / rollback copy
Question and visible problem at intended viewing size
Physical reference / artistic reference / differences or missing evidence
Camera / lens / crop / held-out landmarks / overlay result
Fixed settings / variable under test / predicted improvement
Renderer / version / samples / seed / resolution / lights / exposure / filtering
Control / candidate / raw passes / comparison / second angle
Observed gains / regressions / uncertainty / time and cost
Decision and reason / owner feedback / what remains unapproved
Next smallest test / responsible person / stop condition
```

Keep version history and current priorities on [#217](https://github.com/agatte/home-hub/issues/217). Amend this guide when a repeatable technique or decision rule changes. Avoid duplicating each experiment here.
