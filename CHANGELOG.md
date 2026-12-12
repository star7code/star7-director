# Changelog

## 0.5.0 — 2026-12-12

- 项目素材导入后归档到项目独立目录，删除项目时清理素材副本、缓存和预览，保留外部原件与 output 成品。
- 项目包导出增加是否包含各镜头当前选中视频的选项，导入后恢复视频索引和预览。
- 已生成镜头预加载小尺寸封面，选中镜头后提前缓冲当前视频，并增加视频与关键帧加载重试。
- 生成期间可编辑驱动音频，支持拖入文件和按变速后的音频选区匹配分镜时长。
- 项目状态检查按当前镜头执行，减少切换镜头时的等待。

## 0.4.0 — 2026-12-10

- 镜头历史支持预览和恢复同一镜头先前生成的版本。
- 各镜头可导入驱动音频，在波形上裁切、平移选区、点击定位试听和按百分比变速。音频与关键帧可以同时参与生成。
- 首帧、中间关键帧和尾帧支持独立调整引导强度，也可按这三类批量设置。时间轴支持毫秒显示。
- 更新运动引导的可见尾段取帧、音频对齐及衔接缓存处理。

## 0.3.2 — 2026-11-18

- 修复新版 ComfyUI H3 将条件合并逻辑移入 `_cond_latents` 后，运动引导误报“当前 ComfyUI H3 不支持素材与关键帧同时载入”的问题。
- 兼容原有的内联合并实现，并检查新版辅助函数中视频、音频条件的合并顺序。
- 补充当前原生 H3 条件载入、旧版兼容路径及错误合并顺序的回归检查。更新后重启 ComfyUI。

## 0.3.1 — 2026-10-19

- Correct the v0.3.1 introduction: HD second-pass generation and face repair remain fully available, including LoRA, refinement strength/steps and HD spatial tiling. Only duplicated private hardware chunk/attention backends and their independent selectors were retired; refinement inherits the connected model's optimization patches.
- Add automatic NVIDIA NVENC preference for generated H.264 clips and H.264/HEVC export transcodes, plus explicit GPU/CPU encoding choices. Probe encoder initialization and fall back to CPU in automatic mode when unavailable. Keep software VP9 and CRF-zero behavior, and retain direct copy/merge for existing media with default export settings. NVENC CQ and software CRF are different quality scales; identical values do not guarantee identical output quality.
- Prefer RAM for final RGB buffers; use reclaimable float32 temporary mappings only when the available-memory budget is insufficient or CPU allocation fails. Preserve native H3 temporal/spatial decoding, and select endpoint frames by index during Director encoding instead of duplicating the full clip. Extend the adaptive allocation policy to face decode/resize/compositing and release private executor intermediates immediately. Sampling, decoded pixel values and existing caches remain unchanged; disk fallback requires temporary space and may be slower on slow drives.
- Log the actual video codec and pixel-conversion timing separately from model sampling and VAE decode.
- Remove the duplicated GPU-specific chunk/attention engines from Director. HD and face refinement preserve the connected model backend and patches; native inputs no longer enter private SLA/Sol/SM75 paths through refinement choices or schema discovery.
- Retire independent HD/face attention selectors. Migrate legacy overrides to inheritance without changing other generation parameters, media or the author workflow. Preserve HD spatial tiling, latent upscaling, face repair and chunked VAE decode.
- Clarify that H3 Chunk 2.18.8 fixes an uncovered modulation/gating allocation in its enhanced loader, not a Director-only incompatibility or a universal GPU support guarantee.
- Avoid a bundled Windows x265 SIMD heap-corruption path for HEVC inputs smaller than 64px; keep their dimensions and quality settings unchanged, and include the process exit code in encoder errors.

## 0.3.0 — 2026-10-18

- 新增自由关键帧模式：按需添加任意数量的关键帧，在镜头时间轴内拖动定位或填写秒数，不再受固定图片槽位限制。支持 K 模式分镜导入，保留稳定图片引用，并在生成前检查越界和采样帧冲突。
- 首尾帧固定底层，其他关键帧向上避让并保持拖动稳定；完整时间范围适配面板，缩短时长保留原图与时间，不把尾帧改成普通关键帧。
- 支持直接上传、预览、替换关键帧；拖入提示词插入真实图片引用，不误触素材入库；高清二采按目标尺寸重新编码原始关键帧。
- 上段尾帧画面和上段尾部视频引导共用最尾帧预览，分别显示模式标记及互斥高亮；视频版本缓存避免重复解码，换图等待不闪回原首帧。运动引导暂停原首帧图片，关闭后可恢复。
- 新增右键复制镜头，副本紧随原镜头插入、独立编辑并支持撤销。关键帧无需加入素材库即可随项目保存与 ZIP 打包，新素材按类别和镜头分类存储。
- 保持两个公开节点及作者示例工作流不变。更新后重启 ComfyUI、刷新页面并保留用户数据；旧关键帧时间轴缺少适配的无损衔接缓存时，按预检提示重新生成上段。

## 0.2.7 — 2026-10-18

- Synchronize embedded H3 chunked MLP carrier reuse and platform-aware preprocessing selection, preserving FP16 compute and the existing /256 SwiGLU contract.
- When a workflow uses MiniMax H3 Enhanced Loader, update its H3 Chunk package to 2.18.8 as well: the loader owns the per-token AdaLN memory fix used by tiled HD refinement. Tile count alone does not bound those indexed temporary tensors.
- Keep exactly two public nodes, the author workflow and project/cache formats unchanged. No local projects, media, models, experimental kernels or development artifacts are included.

## 0.2.6 — 2026-10-17

- Use output-version-bound base/final latent caches for Motion Guide; retain native decode phase and delivery duration, pin the HD reference prefix and validate missing legacy data before sampling.
- Fix the full-canvas model denoise mask remaining uncropped during tiled HD refinement, including shared condition wrappers and exception restoration.
- Remove unnecessary tail-generation padding, speed up CPU finite-value checks without changing precision, and report video/validation/face/audio decode timings separately. No fixed GPU speedup or universal seam-quality claim.
- Rebuild the cache-management layout with per-stage capacity/selection; protect the current project, queued/running projects and imports while preserving materials and finished videos.
- Allow targeted cancellation of active shots, retaining completed first-pass outputs and continuing other executable tasks.
- Synchronize native Run with the selected shot, task state, previews, results and seed updates; reject stale serialized execution scopes.
- Keep exactly two public nodes, the author workflow, dependencies and encoding defaults unchanged. Exclude all local projects, media, models, caches and diagnostic artifacts.

## 0.2.5 — 2026-10-16

- Explicitly include the author workflow directory in Comfy Registry packages, preserving the original Chinese JSON filename and unchanged workflow content.
- Verify the actual Registry archive rather than relying only on the local file manifest.

## 0.2.4 — 2026-10-16

- Add Comfy Registry metadata, an explicit runtime-package exclusion list and a manually triggered publishing workflow.
- Declare the bundled face-refinement scene-detection and smoothing dependencies explicitly; align the detector minimum with the Star7 H3 backend.
- Standardize Director operational events in English, with project/shot IDs, stage names, elapsed time and base-cache save/restore records.
- Report the originating execution failure once, preserving its original exception and traceback instead of relabeling dependent decode/encode steps as additional failures.
- Preserve interruption handling, lazy cache reuse, Chinese interface labels and the author's example workflow.
- Exclude local projects, material files, models, caches, logs and developer tests from the Registry package.

## 0.2.3 — 2026-10-15

- Add an opt-in image-description injection switch for character, scene and prop cards; preserve text and the switch across projects and material/project packages.
- Keep explicit voice references unchanged except for media-label substitution. When a bound voice is omitted from the prompt, add its actual audio label after the character image label without guessing speaker IDs.
- Update exported material-outline Skills and examples with explicit voice definitions, audio retention markers and independent speaker numbering.
- Allow standalone HD/face processing to reuse the exact displayed base cache when only motion-guide drift settings changed. Successful postprocessing acknowledges that choice without rewriting original base provenance; recover older completed process records by exact output/task match.
- Clear stale parameter notices after a valid unchanged status response and provide a direct link from drift details to its existing settings. Keep experimental motion-guide drift control disabled by default.
- Add a no-LoRA refinement option on a cloned model; correctly report zero refinement and separate upscale/refine timing.
- Raise minimum typography to 17px, body text to 18px and headings to 20px; remove the header tagline and align material-description controls.
- Keep only learned model upscaling and migrate retired interpolation-test settings without changing refinement parameters. No new image-upscale model or external node plugin is installed.
- Correct current-shot export documentation. Keep the author-provided workflow byte-for-byte unchanged; exclude local projects, materials, models, logs, caches and generated media.
- GPU quality and runtime improvements are not claimed; high-resolution tiled refinement remains workload-dependent.


## 0.2.2 — 2026-10-15

- Add project-package import at the top of project management and export for each saved project, preserving that project's own workflow and materials.
- Add global custom prompt text with an enable checkbox; disabling retains text, omits it from generation and does not treat inactive text edits as shot changes.
- Preserve custom prompt text and its switch through project/workflow/package saves and imports; include enabled content in prompt previews and explicit parameter-change details.
- Unify typography: minimum text 15px, controls 15px, body 16px and section headings 18px; improve secondary-text contrast and control spacing.
- Keep the author's example workflow unchanged and exclude local projects, materials, caches, models and generated media.

## 0.2.1 — 2026-10-15

- Fix film assembly when clips have different audio rates, channel counts or missing audio; preserve compatible video without re-generation.
- Preserve native model audio rate when encoding new clips.
- Show all segmented exports with a compact playlist and preview navigation.
- Save all exported clips or their ZIP package to a selected directory, with collision-safe names and cancellation handling.
- Use the modern Windows folder picker for local downloads; avoid Electron's stuck browser picker and repeated submissions.
- Export the current shot directly to the selected directory without an extra permanent output copy.
- Keep the author's example workflow unchanged; exclude all local projects, media and caches.

## 0.2.0 — 2026-10-14

- Author-provided Star7导演台.json replaces old unapproved examples; original layout and settings preserved.
- Exactly two public Director nodes; private bundled H3 implementation and native encoding, without VHS.
- Fix workflow tab removal, panel reattachment and delayed-state isolation; export history keeps the real canvas.
- Explicit shot-parameter comparison and revert detection; external model/LoRA changes do not dirty all shots.
- Right-click shot insertion, segmented export and separate timestamped export folders.
- Export-only format/FPS/quality/bitrate/audio settings; defaults preserve existing clips.
- Select project caches for manual deletion while retaining videos and materials.
- Detail preset uses eight steps; storyboard R and exported Skills use Motion Guide.
- Extended CPU, native video and isolated browser regressions.


## 0.1.0 — 2026-10-14

First public preview of Star7 Director for ComfyUI and MiniMax H3.

- Canvas director desk, material library and stable prompt references.
- Storyboard import/export, project packages and per-project local storage.
- Sequential background generation, selectable batches and queue inspection/cancellation.
- First-pass previews, HD refinement, face refinement and explicit displayed-result stages.
- Independent shots, continuity references and deferred previous-tail keyframes.
- Parameter-change details, reference-change notices and conservative result reuse.
- Reusable continuous preview, individual exports and merged-film export.
- Folded-star SVG branding and CPU regression tests. The old development workflow examples were withdrawn from main before v0.2.0.

Release source excludes all local projects, caches, logs, media, weights and generated outputs.
