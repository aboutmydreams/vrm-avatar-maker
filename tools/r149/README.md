# R149 600 人数据工厂（M4 / Studio）

复用 Real4D R132 的固定机位、RGBA/深度/法线/部件图、原生头/手裁框和带骨骼 GLB，输出协议可被现有 data2 读者直接读取。不弹窗口、不接日常 Chrome、无网络素材上传、无软件 WebGL 退路。这里不重做现有渲染器，只加 600 人可验证的数据编排。

## 一条采集命令

前提：在此 PR 的工作目录，准备一个 **独立** 的 maker 素材 checkout（例如 `$D/maker-pinned`，`git switch --detach 1435345c66da752e0e7a3b6cbae2c09bb1766c98`），以及含固定提交 `913656c09d9cf09fa1248aa0c79f320cbfc2e8d7` 的 Real4D 工作目录。后者的 R132 `run.py`、`capture.js`、`pose.mjs` 必须与该提交一致。当前 PR 仓库只存包装脚本，不用将其自身 checkout 切回素材提交。Python 3.11+ 环境装 `Pillow playwright`，并用本机 Google Chrome。

```sh
D="$HOME/real4d-private/R149"
caffeinate -i "$D/venv/bin/python" tools/r149/capture600.py \
  "$D/maker-pinned" "$HOME/real4d" "$D/data600"
```

同一命令后加 `--plan-only` 可先预检全部 600 个 recipe 与覆盖、不会打开浏览器；改为 `--smoke` 则各抓 train/val/test 的第一例，随后去掉选项续跑，不会重新分配 ID。勿同时运行同一输出。捕获失败写入 `failures.jsonl`，不会进入 manifest；设备、磁盘等故障按 R132 立即停止。只有 `r149-complete.json` 与当次 `manifest.jsonl` 对应且全量 600 才能交给 B，不得拿 smoke 目录部分启动训练。机器 keep-awake 可按本机需要保留或移除。

- 固定 seed 149600；V0001–V0480 / V0481–V0540 / V0541–V0600。ID 只在本批次唯一，**不能与 data2 依据 V 编号直接合并**。服装与发型族两轴各自互斥；鞋 ID 也分离。训练涵盖短发/波波头/长发 × 休闲/裙装/英雄装；验证 afro/碎发 × 正装/工装；测试绑发/卷发 × 袍服/科技装。每 split 内按 3 体型 × 4 肤色均衡，覆盖 108 / 48 / 48 格。相同人物的角度、姿势与衍生风格属于同一个 split。T/A/自然/轻转姿态沿用 R132。风格 B1 使用训练时同步增强，不在这轮重复渲染。
- CC0 限于固定版本上游审核表：有效载荷只用 R132 交叉校验过的内置资产；拒绝脏 web、未跟踪/忽略 web 文件、外部 recipe、外部贴图与数据。素材审核表不是第二次检查原始 MakeHuman 每个头文件；共享底模不代表独立 3D 资产家族或现实域验证。
- 600×8 可出 4,200 对正面→非正面；600×8×3 = 14,400 个部件取景（可能遮挡，不能当作全部可用）。沿用现有 1024² PNG 协议。按先前小样本估 19.8–25.2 GB 原始载荷；建议至少预留 35 GB，先看 smoke 的真实耗时和每人字节。私有输出含每人 `receipt.json`、`manifest.jsonl`、`device.json`、带渲染代码与资产账本 hash 的计划收据，**都不进 Git**。

## R169：从已有 data600 只补拍双手

使用本仓库当前 checkout（不是 maker-pinned），沿用 R149 的 Python/Playwright/Pillow 和本机 Google Chrome。无需重跑 R149、编辑器或全身相机。先拍与 Real4D val20 完全相同的 V0481–V0500：

```sh
D="$HOME/real4d-private/R149"
caffeinate -i "$D/venv/bin/python" tools/r149/hands169.py "$D/data600" "$D/hands169" --val20
```

- 加 `--check-only` 只读核对源，不启动浏览器。删掉 `--val20` 则扩到全部 600 人；已完成身份核对 SHA-256 后复用，断点从下一个身份继续。不要在测试集上调参。非空旧版本目录若校验失败，请改用新目录。数据和产物均不要进 Git。
- 要求 r149-complete.json 与 plan/manifest 摘要一致、每个输入都是计划内 CC0 身份，GLB 是内嵌纹理、带已摆好姿势的原始 avatar.glb。源目录只读，输出独立并加锁。硬件 WebGL2、无头、仅本地载入 vendored Three 和单个 GLB；没有软件渲染回退。每人用暂存目录，成功才发布 receipt 和数据。若校验/渲染失败，整批以非零状态停止。
- 每人 2 手 × 3 机位 × 4 文件（val20 共 120 个视图，600 人共 3600 个）。`hands169/V0481/{left_hand,right_hand}/{front,back,side}/{rgba.png,parts.png,depth.png,camera.json}`。均直接 512² 渲染，透明背景，不缩放原有侧视图。每人 receipt.json 的 schema 为 `r169-hands-v1`，包含 id、avatar_sha256、相对路径到 SHA-256 的 files、每个机位的覆盖与皮肤像素数。
- 这里是**掌面、手背、拇指侧**，不是全身 000/180/090。用腕到中指根为上方向、食指根与小指根之差定义桡侧，以中指根为中心，三机位共用覆盖手部所有三角形的尺度。保留手本身的遮挡，按 R132 三角形骨权重投票隔离该手，去掉身体和另一只手；手套仍用服装标签，不冒充手皮肤。皮肤标签左 4、右 5，在 parts.png 红通道。覆盖为零的皮肤不表示手几何不存在；数据为独立观察，不保证在代理上可见或贴图通过。
- 与 body/000 同一世界坐标（米），相机朝向看 center，eye 距离 4 米，像素中心为 `(0.5 + dot(P-center,right)/span, 0.5 - dot(P-center,up)/span)*512 - 0.5`。view/projection 为 Three 列主序。depth 的 256×R+G 为距相机平面的毫米深度，背景为 0。
- CPU 核验：`python tools/r149/test_hands169.py` 检查 CLI、收据、断点续拍/篡改及模拟输出；`node tools/r149/test-hands169.mjs` 用真实基础网格、骨骼与蒙皮权重检查选面、朝向、姿态等变和投影。实际 WebGL 与 data600 需要在采集机上另验。
