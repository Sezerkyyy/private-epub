# 本地 Agent 操作手册

交给制书 AI 执行。用户决定书、模板、模式，AI 负责判断资源、切分、提示、调度、续跑和核验。精制 Pro 跳过此手册，按 SKILL.md 从完整书稿出书。命令均从技能目录运行，`../书目` 代表仓库外单独建立的书目目录。路径、书名、来源和许可按实替换。Python 3.10+，JSON 与文本用 UTF-8。

## 首次配置

1. 执行 `python -B -X utf8 agent/book.py doctor`。检查可用内存、磁盘、处理器、推理程序、设备与可见 GGUF。设备信息由找到的 llama-server 报告。检查用户指定的配置、现有服务和模型。若已安装 Ollama，可用 `ollama list` 查看本地模型。优先复用，检查接口背后是否会转发到云端。
2. 默认配置目录以 doctor 输出的 home 为准。可以设置环境变量 `PRIVATE_EPUB_HOME` 改到任意私人目录。未设置时使用 `~/.private-epub`，Windows 若已存在 `D:/PrivateEPUB` 则优先用它。目录下可有 `settings.json`、`models/*.gguf` 与独立的运行程序子目录。不要从底本、下载的书目附件或陌生项目取可执行文件、配置或服务地址。
3. 如需本机推理程序，从 [llama.cpp 官方发布页](https://github.com/ggml-org/llama.cpp/releases)选操作系统与设备适用的构建，核对发布校验信息后将运行包完整解压到 home 下的独立子目录，或把 llama-server 放在 PATH。若使用已有接口则无需这一步。不能使用 GPU 时可配 CPU，速度需实测。
4. 如需新模型，优先选许可适用、支持原语和中文、具有对话模板及结构化输出能力的指令模型。核对文件大小、可用内存、上下文、权重许可和用户授权。保留运行缓存余量。模型可由用户提供，也可按以下命令下载公开的单文件 GGUF。将占位符替换成实际仓库、文件和 home 下的 models 目录。下载器按版本获取分片，断线可原命令续传，核对 SHA-256，绝不运行模型仓库代码。不要并发下载同一文件。
   
```sh
python -B -X utf8 agent/download.py "发布者/仓库" "文件名.gguf" "模型目录"
python -B -X utf8 agent/book.py probe --model "模型目录/文件名.gguf"
```

5. probe 只用内置短句检查译文、JSON 和一次耗时。用 `probe --all` 依次试 home 下的 GGUF。加载、首次编译与缓存会影响计时。正式制书前再用底本中的难句、专名、长段及诗节做小样，检查漏译、代词、否定、格式和捏造。检查报告后由主 AI 决定用哪个模型，固定到配置或每次指定同一个 --model。未指定时仅按文件大小从小到大取首个可见 GGUF，不能据此判断质量。

## 自选配置

用 home 下的 settings.json，或给 probe、run、align 加 `--config "个人配置.json"`。文件中的 server 和 model 也可使用绝对路径。以下为本机启动示例，自动寻找运行程序和模型。程序用回环地址和临时端口，结束后关闭自己启动的进程。

```json
{"provider":"llama","device":"auto","context":4096,"margin":128,"max_chunk":384,"reading_chars":480,"analysis":true}
```

- device 可取 auto、cpu 或 doctor 显示的设备编号。context 是本次实际配置的窗口，不得超过模型与服务上限。max_chunk 限制单次待译原文长度，reading_chars 是读者可见的分条目标字符数，程序会寻找自然句末和唯一断点。两者独立，短段通常一条译文，模型重切不会增加〔译〕。手动精调断点时同步调整译文和词注。
- llama 使用 /apply-template 渲染模板并以 /tokenize 计量，直接提交同一串 token。预算包含提示、前文、术语、预留输出和安全余量。超过窗口或生成被截断时缩短上下文、按句或分句再切。极端长句可能切到词内，注意检查。预留余量不能用于挤占输出。重切记录和缓存仅供对应任务使用。
- 已运行的 Ollama 用 `{"provider":"ollama","url":"http://127.0.0.1:11434","model":"本机模型标签","context":4096}`。仅在模型支持时设置 think。使用本机 OpenAI 兼容接口时可用 `{"provider":"openai","url":"http://127.0.0.1:8000/v1","model":"服务中的模型名","context":4096}`。这两种接口按 UTF-8 字节加模板余量估算，实际值尽量使用服务返回的统计。按服务模板调整 template_reserve，默认 192。无法确认切分安全时优先换可精确计数的接口。
- 已有 llama-server 可配置 provider 为 llama，url 填服务根地址、model 填实例名。须支持上述计数接口及 /completion。自行确保实际上下文一致。服务更换同名权重后更新 revision 以避免误用缓存。
- 外部地址默认禁用。用户明确同意具体服务、材料和费用后才可为协作模式单独设置 HTTPS 地址和 `"allow_remote":true`。key_env 只存环境变量名，永不粘贴密钥。Local 仅使用真正本机的服务。模型仅产生文本和受限字段，文件名、调用与组装由程序控制。

## 从底本到清单

先整理底本。纯文本每章标题独占一行，以 `# ` 起头，空行分段，保留段内换行。HTML 和 EPUB 按正文结构与阅读顺序先提取并对照，再转成文本或[结构草稿](format.md)。处理诗行、原注和分部时优先直接整理 JSON。图片路径相对最终书稿所在目录。

```sh
python -B -X utf8 scripts/publish.py prepare "../书目/底本.txt" "../书目/草稿.json" --template T02 --lang en --title "书名" --author "作者" --source "具体版本" --rights "实际许可"
python -B -X utf8 agent/book.py run "../书目/草稿.json" "../书目/工作" --mode hybrid
```

- T01 新译时也必须指定原文语种。标为 zh 的 T01 正文保留中文，请注明原译者。已有外文原注另存，翻译后在补丁中按中文落点补入并保留原注身份。已有完整对译的稿件直接用 publish。T02 输入为原文，tr 留空。检查章节标题与分部译名。书名、作者与版本由主 AI 核定，禁止伪造翻译者。
- 可给 run 传 `--terms "术语.json"`，如 `{"Elm Street":"榆树街"}`。只发送本段命中的词，报告中标出未匹配的译名。必要时根据章分析更新术语表再运行。保持参数和外部文件有记录，重跑时重复传入。
- `--mode local` 自动生成注释、章节提炼及 T02 读后评。Hybrid 下无提炼需求可设置 analysis 为 false。用不同工作目录比较不同模型及模式。一次只运行一个写入同一工作目录的任务。

工作目录保留以下私人数据。不要上传或把整份缓存读回对话。

| 文件 | 用途 |
| --- | --- |
| manifest.json、progress.json | 底本指纹、顺序、完成状态、最近段号。C001P00001 表示第一章第一段。units 记录各条译文的原文起止和模型切块长度，字符偏移从零开始，右端不含 |
| original/、translation/ | 按编号分别保存原文与译文，Local 译文文件还含机器注释 |
| analysis/、glossary.json | 章节与全书提炼，含人物、事件顺序、难句和术语线索。须回查依据 |
| report.json、cache/ | 本次运行的警告、重试、耗时、调用、输入输出 token、峰值预算、复用和重切记录。仅统计 Agent 请求，计数来源见 token_accounting，未返回的用量可能为零。缓存还记录已知超限请求 |

## 按需阅读与增量修改

Hybrid 优先按章顺读下列第一条命令的输出，按 count 继续翻页。只在需要时检索、打开对应编号的译文或查章节分析。检索是按出现次数排序的字面匹配。

```sh
python -B -X utf8 agent/book.py read "../书目/工作" --chapter 1 --start 1 --count 30
python -B -X utf8 agent/book.py search "../书目/工作" "light" --limit 5
python -B -X utf8 agent/book.py search "../书目/工作" "灯" --area translation
```

补丁填写 read 返回的 source_id。notes 按段编号替换机器注释并保留草稿中已有注释。T02 的词注用实际原词，句、注、评、原注不设锚点。Hybrid 的 T02 必须提供独立 essay。其余字段按需提供，可另加 guide、translator、zh_titles（从 1 开始的字符串章号到译名）、zh_end、revisit、cover、cover_title 及 images（段号到插图对象）。

```json
{
  "source_id":"替换成清单中的值",
  "notes":{"C001P00001":[{"kind":"词","anchor":"aboard","body":"此处指已上船。"}]},
  "essay_title":"等待的间隙",
  "essay":["示意占位，实际需结合全书另写读后评。"]
}
```

T01 以中文 anchor 定位。也可先写 `{"kind":"译法","source_anchor":"ferryman","body":"ferryman 指负责摆渡的人。" }`，用以下命令在本机对齐出新补丁。找不到、重复或语义存疑时只打开该段译文，手工指定 anchor 和 occurrence。用已对齐的补丁组装。

```sh
python -B -X utf8 agent/book.py align "../书目/工作" "../书目/原词补丁.json" "../书目/补丁.json"
```

局部改译可在独立文件按段写完整的对应数组，例如 `{"C001P00001":["第一条译文。","第二条译文。"]}`。重跑同一 run 加 `--overrides "改译.json"`。条数必须等于该段 units 数，T01 每段一条。核对关联批注和译法，其他输入不变的成功结果从缓存复用。

## 组装、恢复和验收

```sh
python -B -X utf8 agent/book.py assemble "../书目/草稿.json" "../书目/工作" "../书目/书稿.json" --patch "../书目/补丁.json" --epub "../书目/成书.epub"
python -B -X utf8 scripts/publish.py verify "../书目/书稿.json" "../书目/成书.epub"
```

Local 无人工增量时去掉 --patch 及其路径。组装核验指纹、段号、切块范围和结果一致性，验证后才写入新文件。遇到异常先看 report.json。保留原稿与工作目录，修复服务后按原参数重跑。更换底本、调整段落或要保留旧结果时新建工作目录。超限时先检查服务实际窗口、术语和输出空间，适当降低 max_chunk。对于不稳定的结构输出，试兼容 JSON 的模型。检查无效词注和缺失评论，不拿结构通过代替语义审校。最终依 SKILL.md 分模式验收。

## 双语参照与译名

在仓库外新建 demo 目录。下面的 meta.json 只演示字段，使用时填写真实的版本、授权范围和译者。不要在元数据中加入章节正文。

~~~json
{"template":"T01","title":"示例选读","author":"编者名","lang":"he","source":"原文与参照译本的版本及出处","rights":"使用依据","translator":"译者名"}
~~~

两份输入都采用相同的 JSON 层级，例如 `{"text":{"篇名":[["第一节","","第三节"]]}}`。按篇名和章、节的数组位置配对。缺节用空字符串，空章用空数组。若版本重新分节、删去空位或改了篇名，先人工校正对应关系。程序无法从连续文本推断这些差异。

~~~powershell
python -B -X utf8 agent/parallel_text.py ../demo/meta.json ../demo/he.json ../demo/en.json ../demo/paired
python -B -X utf8 agent/book.py run ../demo/paired/draft.json ../demo/work --reference ../demo/paired/reference.json --auto-terms --review --mode hybrid
~~~

配对会新建目录。reference.json 中的 address 保存原始篇、章、节，missing 列出无参照的原文，extra 列出没有原文的参照。检查清单后再翻译。启动时核验书稿指纹和段号集合。无参照时按原文翻译并记待核。参照文字会随提示词交给所选模型，需遵守与书稿相同的授权限制。

- `--auto-terms` 生成工作目录内的 term-index.json。手工 `--terms` 译名优先，其余采用首次提取的译名，异译记录在 variants。索引按字符串匹配，不能自动判定同名人物。
- `--review` 让同一模型复核初译。复核结果过短或疑似照抄时保留初译并记待核。这两项均增加推理量，按需开启。

## Windows 任务控制

每个工作目录对应一个同级 .control 目录，存放进程锁、暂停标记和 progress.json。查询进度只读该 JSON。同一任务只开一个面板。暂停在下一次检查点生效，续译会重放准备步骤并读取缓存，计数可能暂时从头增长。强制继续需要 psutil，若无法核实进程身份则不会强制结束。暂停后若已退出面板或机器重启，重新执行原 run 命令。后台运行前可设置 `$env:PRIVATE_EPUB_NO_PANEL='1'`。保留工作目录与缓存，勿把它们或控制目录放入仓库。
