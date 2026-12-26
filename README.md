# WaveDelta

同一段逻辑，换成流水线之后多等了几个周期。两份波形从此处处错开，究竟是哪一笔结果算错了？

**WaveDelta 先按各自的时钟采样，再对齐真正发生的事务。** 支持普通逐周期对照、带握手的接口、不同层次名称、缺失或额外的事务以及逐位差异。结果为独立 HTML、机器可读的 JSON 和适合回归测试的退出码。

Compare two VCD traces by clock edges or accepted transactions. Locate the first mismatch, inspect bit differences, and share a local self-contained report. No server or waveform uploads.

[下载示例报告](https://github.com/zongmoseu/WaveDelta/releases/latest/download/WaveDelta.html) · [完整源码与波形](https://github.com/zongmoseu/WaveDelta/releases/latest/download/WaveDelta.zip) · [验证记录](docs/validation.md) · [MIT](LICENSE)

![逐笔匹配的写回数据和逐位差异](docs/workbench.png)

## 两分钟复现

需要 Python 3.10+。命令从源码根目录运行。仅浏览报告无需 Python。解析直接使用 [PyVCD](https://pypi.org/project/pyvcd/) 的流式 tokenizer。本项目实现采样策略、有限窗口重新对齐、统计和报告。PyVCD 独立安装，保留其自身许可。

```sh
python -m pip install -r requirements.txt
python -m wavedelta inspect examples/reference.vcd --contains retire
python -m wavedelta compare examples/reference.vcd examples/stalls.vcd --spec examples/retire.json
python -m wavedelta compare examples/reference.vcd examples/broken.vcd --spec examples/retire.json --html diff.html --json diff.json
```

第一组仿真使用 10 ns 和 14 ns 周期，第二路带反压，40 笔全部匹配。最后一条命令特意使用带错的 [Verilog 写回示例](examples/retire.sv)，**预期退出码为 1**。打开 `diff.html`，或在示例报告中载入 `diff.json`。点左侧差异或按 ↑ ↓ 切换。可单独导出前后片段给同学排查，片段用于阅读和二次处理，不能作为完整报告导入。

| 对齐行 | PC | 结果 |
|---|---|---|
| 8 | 020E | 参考 D731，待测 D711，位 5 不同。两侧分别在 105 ns 和 203 ns 接受 |
| 13 | 0218 | 待测侧漏掉一笔 |
| 25 | 022E | 待测侧重复发送 |
| 31 | 023A | 位 7、12 不同 |

对齐后共 41 行、37 行一致。行号从 1 开始，是两侧对齐后的顺序，可能与任何一侧的原始序号不同。示例仅演示写回接口，不依赖特定 ISA。

## 对比自己的工程

先 `inspect` 两边的文件，取完整信号路径。参考 [retire.json](examples/retire.json)。以下示例中，数组的第一个路径指参考侧，第二个指待测侧。字符串代表两侧路径相同。

```json
{
  "signals": {
    "clock": ["gold.clk", "dut.clock"],
    "valid": ["gold.we", "dut.commit"],
    "pc": ["gold.pc", "dut.wb_pc"],
    "data": ["gold.data", "dut.wb_data"]
  },
  "when": {"valid": "1"},
  "key": ["pc"],
  "check": ["data"],
  "edge": "rising",
  "sample": "pre",
  "unknown": "strict",
  "window": 8
}
```

- **按周期**。只保留 `clock` 和需要比较的信号，去掉 `key` 和 `when`，每侧每个选定时钟沿算一笔。仅比较数据，不判时钟频差。若要看寄存器在非阻塞赋值后的结果，选择 `post`。
- **按握手**。`when` 中每个条件必须是单比特字符串 `"1"` 或 `"0"`，所有条件均满足才接收。`pre` 读取整个时戳开始前的值，适合 `valid && ready`。`post` 读取该时戳全部变化结束后的值。不能恢复同一时戳中仿真调度区的先后顺序。
- **对齐**。默认 `rising`，可选 `falling`。无键时按接收序号逐笔比较。键不一致时，在两侧各向前最多寻找 `window` 笔（0–64），选跳过总数最少的公共键。并列时优先较短最大偏移，其次参考侧偏移较小的组合。结果会报告等距候选与无锚点次数。循环 PC 可能重复，宜使用复合键如 `["epoch","pc"]`。这是一种局部解释，乱序执行或超出窗口时不保证得到全局最优匹配。
- **未知值**。默认 `strict` 将任一 X/Z 视为差异。`literal` 允许相同 X/Z，`ref-wildcard` 只忽略参考侧未知位并统计位数。时钟从未知变为已知只作初始化。已知时钟变回未知、无法决定门控结果或事务键未知时中止。一个确定为假的门控条件足以跳过该沿。
- **位序**。位 0 表示 VCD 数值最右位。路径可以省略末尾范围，重名时须明确指定。两边按声明宽度匹配，升序声明或非零下界不会改变数值位号。时间在 JSON 中用整数字符串保存，单位 fs。
- **退出码**。`0` 通过，`1` 检测到差异，`2` 输入、参数或文件错误。两侧都没有有效事务、全被通配忽略等情况不能得到通过。HTML 和 JSON 输出会替换同名报告，禁止覆盖输入文件。
- **容量**。支持连续数字 VCD 及 `.vcd.gz`，单信号最高 4096 位。暂不对比实数、字符串、FST、分段暂停转储或同一时戳多次跳变的时钟。选中信号的值、声明表和对齐窗口驻留内存。`--limit 100 --context 3` 默认保留前 100 处差异前后各三行，另有报告容量限制。汇总与逐位统计会扫完整个文件。全部通过时仅保留末尾几笔。界面灰白区表示没有收录明细。

## 开发验证

```sh
python -m unittest discover -s tests
python -m tests.stress 100000
python examples/generate.py
python -m pip install playwright
python -m playwright install chromium
python tests/web.py
```

仅重新生成 VCD 时需要 Icarus Verilog 和 vvp。可用 `python -m pip install .` 安装 `wavedelta` 命令。原始波形可能含敏感信号名，分享报告前请核对内容。
