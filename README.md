# muse-mijia

![CI](https://github.com/2993262905/muse-mijia/actions/workflows/ci.yml/badge.svg)
![Skill Catalog](https://img.shields.io/badge/Muse%20Gadget%20SDK-community%20skill%20catalog-brightgreen)
![License](https://img.shields.io/badge/license-GPL--3.0-blue)

> Let Meta Muse control Xiaomi Mijia (Mi Home) devices through the Mijia cloud — with hardware-style safety limits enforced in code, not left to AI discretion.

- Listed in Meta's **Muse Gadget SDK community skill catalog** ([CATALOG.md](https://github.com/meta/muse-gadget-sdk/blob/main/skills/CATALOG.md), reviewed and merged in [meta/muse-gadget-sdk#632](https://github.com/meta/muse-gadget-sdk/pull/632))
- Cloud-only QR login (no LAN, no manual token extraction); all commands output structured JSON
- **53 automated tests passing** in CI; hard safety caps (30-minute cumulative limits, per-device risk tiers, confirmation codes, locks status-only, cameras refused)

[English](#english) · [中文](#中文)

## English

Control Xiaomi Mijia (Mi Home) devices from Meta Muse through the Mijia cloud.

✅ Listed in the [Muse Gadget SDK community skill catalog](https://github.com/meta/muse-gadget-sdk/blob/main/skills/CATALOG.md) as [Xiaomi Mijia cloud devices](https://github.com/meta/muse-gadget-sdk/blob/main/skills/gadget-xiaomi-mijia-cloud-devices/SKILL.md) (PR [#632](https://github.com/meta/muse-gadget-sdk/pull/632), merged).

- QR login that works without a terminal: Muse sends you the QR image, you scan it in the Mi Home app
- List devices with room, type and online state
- Read and write properties, validated against the MIoT spec, with readback after every write
- Run device actions and scenes
- Change limits enforced by the CLI: power once per 30 minutes, AC temperature 1 degree, fan level 1 step; anything more returns a single-use confirm code
- Risk tiers: plugs, heaters, valves and openers always need your confirmation; locks are status-only (locked or not), cameras are refused

Install on a Linux host Muse can run commands on (Python 3.10+):

```sh
pipx install git+https://github.com/2993262905/muse-mijia@v0.1.2
```

Then give your Muse the copy of the skill catalogued in the Muse Gadget SDK community catalog (meta/muse-gadget-sdk, under `skills/`); an identical copy lives in this repo under `skill/`. Every command prints one JSON object. Licensed GPL-3.0. Not affiliated with Xiaomi or Meta.

---

## 中文

让 Meta Muse 控制米家设备。

扫码登录米家账号后，Muse 可以查看家里的设备和房间，开关灯、调亮度、调空调、跑场景。走米家云端，不需要设备在同一个局域网，也不需要抓 token。

✅ 已收录进 [Muse Gadget SDK 社区技能目录](https://github.com/meta/muse-gadget-sdk/blob/main/skills/CATALOG.md)（Gateways and firmware families 栏，技能名 [Xiaomi Mijia cloud devices](https://github.com/meta/muse-gadget-sdk/blob/main/skills/gadget-xiaomi-mijia-cloud-devices/SKILL.md)），PR [#632](https://github.com/meta/muse-gadget-sdk/pull/632) 已合并。

[English](#english)

## 为什么做这个

Muse Gadget SDK 的社区技能目录里有涂鸦、飞利浦 Hue、Google Home，原来没有米家。Muse Home Link 只在美国发放。国内大部分智能家居是米家，这个项目补上这一块，现已收录进社区技能目录。

## 它能做什么

- 扫码登录：在终端外也能完成，Muse 把二维码图片发给你，用米家 APP 扫一下就行
- 列出设备：名称、房间、类型、在线状态
- 读写属性：按 MIoT 规格校验取值范围和步长，写入后自动回读确认
- 执行动作和场景
- 限制自作主张：灯和空调的开关自己只能动一次，空调温度自己最多改 1 度，风速最多改 1 档，超出就先问你
- 安全分级：插座、加热器、热水器、阀门、开门器等每次都要你确认；门锁只能看有没有锁住，摄像头直接拒绝

## 安装

需要一台 Muse 能执行命令的 Linux 机器，比如装了 Muse Gadget Linux SDK 的树莓派或旧电脑，Python 3.10 以上。

```sh
pipx install git+https://github.com/2993262905/muse-mijia@v0.1.2
```

技能文件用 Muse Gadget SDK 社区技能目录里的那份（[meta/muse-gadget-sdk](https://github.com/meta/muse-gadget-sdk/blob/main/skills/gadget-xiaomi-mijia-cloud-devices/SKILL.md)），本仓库 `skill/` 目录下也有一份相同的。

## 命令

```sh
muse-mijia login start            # 返回二维码图片链接
muse-mijia login wait             # 等待扫码完成
muse-mijia login status
muse-mijia devices [--room 卧室]
muse-mijia spec <did>
muse-mijia get <did> [属性 ...]
muse-mijia set <did> <属性> <值>
muse-mijia action <did> <动作> [--params '[1]']
muse-mijia scenes
muse-mijia scene <scene_id>
muse-mijia confirm <确认码>
muse-mijia limits                 # 查看当前限制
muse-mijia logout
```

所有命令都输出一个 JSON 对象，方便 Muse 解析。

示例：

```sh
$ muse-mijia set 123456789 brightness 60
{
  "ok": true,
  "device": "卧室台灯",
  "prop": "brightness",
  "before": 30,
  "after": 60,
  "value": 60,
  "verified": true
}
```

## 调整限制

工具本身会拦住超出限制的改动，不靠 AI 自觉。默认规则：

| 设备 | 属性 | 规则 |
|------|------|------|
| 灯 | 开关 | 30 分钟内自己只能动一次 |
| 灯 | 亮度 | 最多改 20 |
| 空调 | 开关 | 30 分钟内自己只能动一次 |
| 空调 | 温度 | 最多改 1 度 |
| 空调 | 风速 | 最多改 1 档 |
| 空调 | 模式 | 每次都问 |
| 风扇、净化器 | 风速 | 最多改 1 档 |
| 没列出的属性、带参数的动作、场景 | | 每次都问 |

幅度按 30 分钟内累计算：空调原来 26 度，自己调到 25 以后，再想调到 24 就得问你，拆成多次调也绕不过去。

超出限制时命令不会执行，而是返回一个确认码和一句说明，Muse 把说明念给你，你同意后它再运行 `muse-mijia confirm <确认码>`。确认码 8 位，只对这一个改动有效，用一次就失效，5 分钟过期，连错 3 次清空所有待确认操作。

想改规则就建 `~/.config/muse-mijia/policy.json`，只写要改的部分，参考 `examples/policy.json`。规则：`once` 一次，`{"step": 数字}` 最大幅度，`ask` 每次都问，`free` 不限制。policy.json 写错（JSON 不合法、键名拼错、规则值不对）时命令会报错停下并指出错在哪，不会悄悄按默认规则放行。记录改动和待确认操作的 state.json 损坏时同样报错停下，不会当成没有历史记录继续执行。

所有改动、发出的确认码和输错的确认码都记在 `~/.config/muse-mijia/audit.log`。

确认码对 Muse 是可见的，这套机制防的是 AI 自作主张，防不住被恶意改写的 AI。想更严格，可以让 Muse 用另一个系统账号运行本工具，并让它无权修改 policy.json。

## 安全

- 登录信息保存在 `~/.config/muse-mijia/auth.json`，权限 0600
- 插座、加热器、阀门等风险设备和不认识的设备类型每次都要确认
- 门锁只能读取有没有锁住（door-state），不能开锁、上锁、改设置，也读不到开锁记录
- 保险箱、摄像头、门铃不在控制范围内

## 致谢与许可

基于 [Do1e/mijia-api](https://github.com/Do1e/mijia-api)，设备规格来自 [miot-spec.org](https://miot-spec.org/)。

本项目以 GPL-3.0 发布。米家云端接口为非官方接口，可能随时变化，仅供个人学习使用。本项目与小米、Meta 无关。

#


