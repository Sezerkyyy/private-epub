# 出书数据

UTF-8 JSON，字段内容用纯文本。不要手写 XHTML 或多重转义。prepare 默认将整行开头的“# ”识别为章标题，空行分段，保留段内换行。先去掉不该保留的硬折行。没有标题时以 --title 作章名。可用 --author、--source、--translator、--rights 传入资料。草稿缺少的字段、译文和注释由制作者补齐。

## 共同字段

template、title、author、translator、source、rights、lang、chapters 必填。source 可为书目文字或网址，rights 写实际许可及范围，lang 为主要阅读语言。可选 subtitle、guide（中文段落数组）、links（标题到 HTTP 或 HTTPS 网址的映射）。无 guide 时提供简短阅读说明。

chapters 是按阅读顺序排列的数组。每章有 title 和非空 blocks。可选 part（连续同名章归为同一分部）、source（该章网址）、heading（正文另显标题，空串只显分隔线）、zh_title（连读章标题）。每个 block 用 text 放完整原文，num 放可选的显示节号，heading 为段前小标题，zh_heading 为对应中文小标题，lang 可覆盖语种。保留换行用 JSON 的 \n。

notes 可省略。每条须有 kind 和 body，可附 links。定位的词句用 anchor 精确匹配，默认第一次，occurrence 从 1 计。两处注释不得重叠。同一词有多种理解时合在一条解释中。

## 封面与插画

新书默认使用程序绘制的 SVG 封面。用可选的 cover_title 缩短封面上的书名，正文题名和书目元数据保持原样。可在书稿顶层用 cover 指定自己的图片，也可在某个 block 用 image 插入一张段后插画。两者都接受下面的对象。

```json
{"file":"images/渡口.png","alt":"暮色中，渡船停在岸边。","credit":"本版原创插画","caption":"候船"}
```

file 为书稿目录内的相对路径，限有效 PNG 或 JPEG。alt 和 credit 必填，按实注明来源、作者与权利。caption 可选，仅用于插图。封面署名显示在版本说明。图片内嵌于 EPUB，修订或复验时连同书稿保留原始图片和目录结构。production_note 可注明自动处理情况。

## T01 示例

```json
{
  "template":"T01","title":"渡口","author":"示例作者","translator":"本版编译",
  "source":"自拟示例","rights":"自拟示例，仅演示数据格式","lang":"zh-Hans",
  "chapters":[{"part":"上篇","title":"夜航","blocks":[
    {"num":"1","text":"人都到齐了，船还在等一盏灯。","notes":[
      {"anchor":"等一盏灯","kind":"读解","body":"人已经到齐，船等的是岸上允许开航的信号。"}
    ]}
  ]}]
}
```

## T02 示例

```json
{
  "template":"T02","title":"渡口","author":"示例作者","translator":"本版编译",
  "source":"自拟示例","rights":"自拟示例，仅演示数据格式","lang":"en",
  "chapters":[{"title":"At the ferry","zh_title":"渡口","blocks":[
    {"text":"Everyone was aboard. Still we waited for a light.",
     "tr":[{"end":"was aboard.","zh":"人都上了船。"},{"zh":"我们却还在等一盏灯。"}],
     "notes":[{"kind":"词","anchor":"aboard","body":"这里指已经上船。"},
              {"kind":"句","body":"Still 放在句首，点出人已到齐却还不能走。"}]}
  ]}],
  "essay_title":"谁在等谁？","essay":["第一句的 everyone 似乎已经把人都数齐了。第二句换成 we，岸上点灯的那个人才显出分量。"]
}
```

每段 tr 非空。除末条外，end 用含标点的原文结束短语，须在剩余原文中唯一，且不能截断词注。末条只写 zh。poem 为 true 时用诗体排版。词条需 anchor，其他 T02 段末注不写 anchor。全书 essay 为非空中文段落数组，行首“## ”表示小标题。可选 zh_end 追加中文原注，revisit 如 {"重读开头":[1,1]} 指向正文第1章第1段，按数组从1数。

verify 针对本版程序生成的 EPUB 和配套书稿，检查 ZIP、XML、目录、内链、回链、原文和译文。更换程序版本或更动书稿需另建新输出再核对。
