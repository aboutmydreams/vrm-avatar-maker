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
