# CoCoder for Codex

[English](README.md) · [Co-Coder 原仓库](https://github.com/Flitternie/CoCoder) · [NeurIPS 2026 论文](https://neurips.cc/virtual/2026/poster/148594) · [规划器参数](skills/cocoder/references/usage.md)

这个 Codex 技能帮助开发者判断**哪些文件可以并行修改、每个文件由谁负责、集成前需要验证哪些依赖**。本地 Python 规划器读取源码或显式依赖图，生成 JSON 计划。Codex 主智能体据此决定是否分工，并负责最终复核。

本项目独立改编自 Xu Yang、Lunyiu Nie、Ethan Chandra、Stanislav Gannutin、Fangru Lin 和 Swarat Chaudhuri 的 [Co-Coder](https://github.com/Flitternie/CoCoder)，面向已有代码库。项目由社区独立维护，与原作者团队及 OpenAI 无官方隶属或背书关系。

## 快速开始

建议使用带 `venv` 的 CPython 3.11、POSIX shell，以及适用于当前平台的 [Infomap 2.16.1 wheel](https://pypi.org/project/infomap/2.16.1/#files)。已在 Linux 和 CPython 3.11 环境验证。依赖清单也列出了 CPython 3.11–3.14 对应的 Linux 和 macOS 预编译包哈希，其他组合尚未在本项目中验证。

```sh
git clone https://github.com/BlueTuox23/cocoder-codex-skill.git
cd cocoder-codex-skill
python3.11 -I -B install.py
skill="$HOME/.agents/skills/cocoder"
"$skill/scripts/plan" . --only-graph --graph examples/graph.json --dispatch
```

[安装器](install.py)只复制清单中的文件，在技能目录内建立独立虚拟环境，通过 pip 安装经过哈希校验的预编译包。遇到已有目录会退出，保留已有技能、Codex 设置和全局规则。

仅试用规划器时，可通过 `install.py --dest` 指向技能搜索范围外的全新目录，再把 `skill` 指向该目录。独立运行规划器无需 Codex 账号。若安装中断，检查未完成的目录后换用新目录重试。离线安装时可设置 `PIP_NO_INDEX=1`，并用 `PIP_FIND_LINKS` 指定包含匹配 wheel 的本地目录。

### 如何读懂计划

[合成示例](examples/graph.json)中，汇总模块依赖数据读取和指标计算两个模块。上面的命令会输出 `mode=team`、3 个目标和 2 名写入者。

| 阶段 | 写入者 1 | 写入者 2 | 启动条件 |
| --- | --- | --- | --- |
| 0 | `src/metrics.py` | `src/reader.py` | 两个模块可独立处理 |
| 1 | `src/summary.py` | — | 阶段 0 的两项任务均验收通过 |

追加 `--jobs 1` 可限制为单人。追加 `--focus src/metrics.py --focus src/reader.py` 可让汇总模块仅作为只读调用方。输入 JSON 以文件为键、先决条件列表为值。输出图中的边从先决条件指向使用方。

### 在 Codex 中调用

按默认方式安装后，开启一个新会话。可以先要求只生成计划。

> $cocoder 请规划数据读取和指标计算模块的改动，汇总模块只读。列出接口与集成测试，先不要修改文件。

分析实际工程时，在项目根目录执行以下命令，把路径换成实际目标。

```sh
"$HOME/.agents/skills/cocoder/scripts/plan" . --scope src --dispatch \
  --focus src/reader.py --focus src/metrics.py
```

[技能指令](skills/cocoder/SKILL.md)要求主智能体核实客户端能力。支持时使用原生子智能体、独立上下文和 Max 推理档位。无法确认 Max 支持时由主智能体直接完成。另提供[可选角色模板](examples/cocoder_worker.toml)，供支持自定义角色的客户端使用。安装器不会自动启用模板，也不会更改会话档位或自动开启 Ultra。

## 算法与来源

| 步骤 | 本项目的实现 |
| --- | --- |
| 建图 | [inventory.py](skills/cocoder/scripts/inventory.py) 解析 Python 抽象语法树，提取导入关系、符号和签名。可用 JSON 补充运行时依赖、新文件和非 Python 节点。对部分 ROS 启动文件及包清单提供静态解析。 |
| 限定写入范围 | [dispatch.py](skills/cocoder/scripts/dispatch.py) 保留通过未修改文件传递的依赖，只为指定目标分配写入者。 |
| 图划分 | [partition.py](skills/cocoder/scripts/partition.py) 改编自 Co-Coder，沿用符号余弦加权、0.4 枢纽阈值、有向 Infomap 与随机种子 42、独立同级节点拆分及 `__init__.py` 后挂接。 |
| 调度 | [plan.py](skills/cocoder/scripts/plan.py) 将文件级强连通分量交给同一写入者，按跨组依赖划分阶段，在并发上限内分配工作。 |
| 验收 | 主智能体依据[复核清单](skills/cocoder/references/review.md)检查修改范围、接口兼容性、独立反例和集成测试。 |

改编代码来自固定版本的[分区模块](https://github.com/Flitternie/CoCoder/tree/64fddee20db2b7ec992fa7e0f5b088fb9147a0fa/code_team/cohesionbase/partition)和[分组工具](https://github.com/Flitternie/CoCoder/blob/64fddee20db2b7ec992fa7e0f5b088fb9147a0fa/code_team/cohesionbase/tools/partition_into_groups.py)。本项目将默认算法合并到一个模块，支持显式的非 Python 节点，适配 Infomap Result API。针对已有源码增加静态索引和分阶段调度。上游智能体运行时、共享任务服务、基准和数据集均未打包。

## 验证与适用边界

安装后在仓库根目录运行测试。

```sh
skill="$HOME/.agents/skills/cocoder"
OMP_NUM_THREADS=1 "$skill/.venv/bin/python" -I -B -m unittest discover -s tests -v
```

测试覆盖示例、文件归属、依赖顺序、环、只读中间层、安装保护，以及使用合成数据的可选诊断。固定种子的随机测试包括 150 张调度图和 100 组目标投影。测试验证规划器行为，无法据此推断模型智能、实际编程出错率、耗时或费用变化。原论文的基准结果仅适用于论文中的实验条件。

- 默认上限为 2 个执行位置，新增位置要求估算负载至少下降 20%。两者均可调整。`work_lines` 按源码行数近似工作量，再将每阶段最重的负载相加，未计入沟通、复核和共享资源竞争。小改动和串行任务通常适合单人完成。
- 静态分析可能遗漏动态导入、同名模块、生成代码和共享状态。应检查警告和真实调用方，用 `--graph` 补充约束。计划只约定写入归属，无法强制隔离文件系统。
- 若要评估协作效果，建议固定任务、模型、档位和预算，随机排序并重复实验。分别核算主智能体和成员的用量，将集成时间纳入总耗时，用独立测试衡量正确性。

## 隐私与运行边界

规划器在本地读取文件，不导入项目模块，也不调用模型、启动智能体或上传依赖图。输出可能包含工程路径和接口信息，分享前请先审阅。实际 Codex 会话的数据处理取决于客户端及服务设置。

两项[可选诊断](skills/cocoder/references/usage.md)独立于规划器。`mode.py` 需要显式指定受信任的客户端程序。`usage.py` 只读查询本地直接子任务的计数，开启 `--details` 时还会读取指定会话文件，其中可能包含私密内容。两者依赖客户端内部版本，安装和普通规划均不会运行它们。提交问题时请提供脱敏的最小示例，避免上传会话日志。

## 致谢与引用

感谢 **Xu Yang、Lunyiu Nie、Ethan Chandra、Stanislav Gannutin、Fangru Lin 和 Swarat Chaudhuri** 在论文中系统研究并行计算与智能体间通信的权衡，并公开 [Co-Coder 源码](https://github.com/Flitternie/CoCoder)。本项目的依赖图划分方法和核心实现直接受益于这项工作。

**When Parallelism Pays Off: Cohesion-Aware Task Partitioning for Multi-Agent Coding**. Advances in Neural Information Processing Systems, 2026. [会议页面](https://neurips.cc/virtual/2026/poster/148594) · [OpenReview](https://openreview.net/forum?id=wYda526jWp) · [arXiv](https://arxiv.org/abs/2606.00953)

研究中使用该方法时，请引用原论文。以下 BibTeX 采用[原作者推荐格式](https://github.com/Flitternie/CoCoder/tree/64fddee20db2b7ec992fa7e0f5b088fb9147a0fa#citing-us)。本软件的独立引用信息见 [CITATION.cff](CITATION.cff)。

```bibtex
@inproceedings{yang2026parallelismpaysoffcohesionaware,
      title={When Parallelism Pays Off: Cohesion-Aware Task Partitioning for Multi-Agent Coding},
      author={Xu Yang and Lunyiu Nie and Ethan Chandra and Stanislav Gannutin and Fangru Lin and Swarat Chaudhuri},
      booktitle={Advances in Neural Information Processing Systems},
      year={2026},
      url={https://openreview.net/forum?id=wYda526jWp},
}
```

## 许可证

仓库源码按 [Apache-2.0](LICENSE) 发布。保留原版权声明 **Copyright 2026 Co-Coder Authors**。改编文件及 [NOTICE](NOTICE) 标明出处与修改内容。再分发时请保留适用的许可证、署名和修改声明。

[Infomap 2.16.1](https://pypi.org/project/infomap/2.16.1/) 单独安装，遵循 [GPL-3.0-or-later](https://github.com/mapequation/infomap/blob/master/LICENSE_GPLv3.txt)。本仓库未打包 Infomap 库或 wheel。若分发组合程序、环境或镜像，请评估并遵守适用的 GPL 义务，包括提供相应源码的要求。
