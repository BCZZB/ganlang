# 甘语 · GanLang

**一门全中文的编程语言。** 语法与 PHP 一一对应——你用中文写好 `.gan` 文件，翻译器把它变成标准 PHP，再交给 PHP 运行。

> 换句话说：甘语 = 汉化版 PHP。写的时候是中文，跑的时候是 PHP，二者语义完全等价。

---

## 特性

- **全中文**：关键字、内置函数、超全局变量、魔幻常量、全角标点、中文引号，全部汉化
- **零依赖**：翻译器只使用 Python 标准库，不需要安装任何第三方包
- **低占用**：整个项目只有几个文本文件和一个 Python 模块，无图形界面，方便套壳
- **双目标运行**：同一份甘语代码既能翻译成 PHP，也能翻译成**可直接运行的 Python**
- **Python 特有写法**：推导式、切片、`in/is`、类型注解、`lambda`、f-string、海象运算符、`yield`、`async/await`、`with`、`for-else` 等 Python 专属语法可用中文书写
- **两种用法**：`build` 只翻译不运行；`run` 翻译完直接运行（默认 PHP，加 `--python` 用 Python）
- **可扩展**：所有映射都来自 JSON 配置文件，可导出、可修改、可增量覆盖
- **原生兼容**：PHP 本身允许中文函数名/类名/变量名，所以自定义中文标识符无需翻译即可运行
- **可反译**：`reverse` 把已有 PHP 项目批量转回甘语，改完再 `build` 回 PHP 运行

---

## 目录结构

```
ganlang/
├── gan                    # 可执行入口（./gan）
├── gan.py                 # 命令行工具实现
├── gan_compiler.py        # 正向翻译引擎：甘语 -> PHP
├── php2gan.py             # 反向翻译引擎：PHP -> 甘语
├── gan2py.py              # 翻译引擎：甘语 -> Python（可运行）
├── maps/                  # PHP 映射表（JSON）
│   ├── keywords.json      # 关键字、字面量、文字运算符
│   ├── functions.json     # PHP 内置函数
│   ├── superglobals.json  # 超全局变量
│   ├── constants.json     # 魔幻常量
│   └── symbols.json       # 全角符号 / 中文标点
├── maps_python/           # Python 映射表（JSON）
│   ├── keywords.json      # 甘语关键字 -> Python
│   ├── functions.json     # 内置函数 -> Python 等价写法
│   └── symbols.json       # 全角符号 / 拼接标记
├── examples/              # 全中文示例程序
│   ├── 01_你好.gan
│   ├── 02_变量与运算.gan
│   ├── 03_条件与循环.gan
│   ├── 04_函数与类.gan
│   ├── 05_内置函数.gan
│   ├── 06_综合演示.gan
│   ├── 07_反译示例.gan
│   └── 08_Python特有写法.gan   # 推导式/切片/注解/lambda/f-string 等
├── README.md              # 本文件
└── 甘语语法手册.md          # 完整对照表
```

---

## 快速开始

翻译器需要 Python 3；转 PHP 并运行时额外需要 PHP CLI（`apt install php-cli`）。转 Python 只需 Python 3，无需 PHP。

```bash
# 1）只翻译，生成同名的 .php 文件（不运行）
python3 gan.py build 你好.gan
./gan build examples/01_你好.gan

# 2）翻译并直接运行（PHP）
./gan run examples/01_你好.gan

# 3）指定输出路径
./gan build examples/01_你好.gan -o hello.php

# 4）运行后保留生成的 .php（默认会删除）
./gan run examples/01_你好.gan --keep

# 5）翻译成可直接运行的 Python，并运行
./gan build-py examples/01_你好.gan
./gan run-py   examples/01_你好.gan

# 6）build/run 加 --python 参数等价 build-py/run-py
./gan build examples/01_你好.gan --python
./gan run   examples/01_你好.gan --python

# 7）把已有的 PHP 项目转成甘语（单文件或整个目录）
./gan reverse 旧项目/
./gan reverse 单个文件.php -o 甘语文件.gan
```

运行示例输出：

```
你好，甘语！
这是一门全中文的编程语言：写好 .gan，翻译器会把它变成 PHP 再运行。
```

---

## 命令参考

| 命令 | 作用 |
| --- | --- |
| `gan build <文件.gan>` | 只翻译为 PHP，默认输出同名 `.php` |
| `gan build <文件.gan> --python` | 翻译成可运行的 Python（等价 `build-py`） |
| `gan build-py <文件.gan>` | 翻译成可运行的 Python，输出同名 `.py` |
| `gan run <文件.gan>` | 翻译并调用 PHP 运行，运行后清理临时文件 |
| `gan run-py <文件.gan>` | 翻译并用 python3 运行 |
| `gan run <文件.gan> --python` | 等价 `run-py` |
| `-o <输出文件>` | 指定输出路径（`build` / `build-py` / `run-py`） |
| `--keep` | 运行后保留生成的文件 |
| `--tmp` | 用系统临时目录运行 |
| `gan init` | 生成自定义映射配置模板 `gan.config.json` |
| `gan export-config -o <文件.json>` | 导出当前全部生效映射，可作为完整底稿 |
| `gan reverse <文件或目录>` | PHP → 甘语；传目录时递归批量转换并保持结构 |
| `gan maps` | 查看各类映射条数 |

通用参数：

- `-c / --config <配置.json>`：加载自定义映射
- `-w / --warn`：对未识别的中文函数调用给出提示
- `--php <路径>`：`run` 时手动指定 PHP 可执行文件
- `--python-bin <路径>`：`run-py` 时手动指定 Python 可执行文件

---

## 甘语写法规则

### 标点与符号

中文输入法直接打出的全角符号会自动转成 PHP 符号：

```gan
＄名字 ＝ 「张三」；
如果 （计数（＄数组） ＞ ０） ｛ 输出 「有内容」； ｝
＄对象－＞方法（）；
＄数组 ＝ 数组（「键」＝＞「值」）；
```

常用对应：`，→,` `；→;` `。→;` `（）→()` `｛｝→{}` `【】［］→[]` `＝→=` `＝＝→==` `－＞→->` `＝＞→=>` `＋－＊／→+-*/` `．→.` `＄→$` `＿→_`。完整表见《甘语语法手册》。

全角数字与全角字母（如 `２５`、`ＪＳＯＮ`）也会自动归一化。

### 字符串

支持中文引号作为定界符，内容中的中文标点会原样保留为文本：

```gan
输出 「你好，甘语！」；      // → echo "你好，甘语！";
输出 『单引号字符串』；      // → echo '单引号字符串';
```

字符串里的全角技术字符会转半角，方便写日期格式等：

```gan
输出 日期格式（「Ｙ－ｍ－ｄ」）；   // → date("Y-m-d")
```

### 注释

`／／` 与 `＃` 开头的单行注释、`／＊…＊／` 多行注释都支持，注释内容不会被翻译：

```gan
／／ 这是一行中文注释
／＊
   多行注释
＊／
```

### 变量名与自定义函数

PHP 原生支持中文标识符，所以自定义的函数名、类名、属性名可以直接用中文，**无需任何映射**：

```gan
函数 打招呼（＄名字） ｛ 返回 「你好，」．＄名字； ｝
类 人 ｛ 公有 ＄姓名； ｝
```

---

## 翻译成 Python（可运行）

甘语代码可以直接翻译成**无需 PHP、用 python3 就能跑**的 Python 程序。PHP 与 Python 语法差异较大，翻译器在词法替换之后还会做结构化重建：

| 甘语 | 生成的 Python |
| --- | --- |
| `输出 「你好」；` | `print("你好")` |
| `＄名字 ＝ 「张三」；` | `名字 = "张三"` |
| `如果 （…） ｛ … ｝` | `if …:` + 缩进 |
| `循环（＄ｉ＝０；＄ｉ＜３；＄ｉ＋＋）` | `for i in range(3):` |
| `遍历（＄数组 作为 ＄值）` | `for 值 in 数组:` |
| `遍历（＄数组 作为 ＄键＝＞＄值）` | `for 键, 值 in iter_items(数组):` |
| `函数 名（＄参数）｛ … ｝` | `def 名(参数):` |
| `类 人 ｛ … ｝` / `＄这个－＞姓名` | `class 人:` / `self.姓名` |
| `数组（「键」＝＞值）` | `{"键": 值}` |
| `「你」．＄名．「好」` | `cat("你", str(名), "好")` |
| `真 / 假 / 空` | `True / False / None` |

内置函数会被映射到 Python 等价写法：`计数→len`、`字符串长度→len`、`JSON编码→json_encode`（辅助库）、`随机数→random.randint` 等。生成的 `.py` 顶部会自动注入一个 `_gan` 风格的辅助函数库（纯标准库），把 PHP 风格函数映射为 Python 实现，因此产物是**单文件、开箱即跑**。

超全局变量也做了模拟：`＄＿获取` / `＄＿提交` 会转成 `GET` / `POST`，从命令行的 `key=value` 参数读取。

**已知语义差异**（Python 与 PHP 本身不同，非转换缺陷）：

- `字符串长度` 在 Python 按字符计数（`"甘语真好玩"→5`），PHP `strlen` 按 UTF-8 字节计数（`→15`）
- `__LINE__` / `＿＿行号＿＿` 返回的是生成文件中辅助库之后的行号，与原甘语行号不同
- 极少数 PHP 独有语法（`goto`、`trait`、`match` 等）不保证转换

建议转换后运行一遍回归测试确认行为符合预期。

### Python 特有写法（中文书写，仅 Python 目标完全支持）

甘语在 Python 转换里额外支持一批 **Python 专属语法**，全部用中文书写。这些写法只在 `build-py` / `run-py`（或 `build --python` / `run --python`）下完全生效；**转 PHP 时它们没有对应语义，会产生 PHP 语法错误**——请用 `examples/08_Python特有写法.gan` 作为 Python 专用示例。

| 类别 | 甘语写法 | 生成的 Python |
| --- | --- | --- |
| 列表推导 | `［＄ｘ＊２ 对于 ＄ｘ 在 整数序列（１０） 若 ＄ｘ＞２］` | `[x*2 for x in range(10) if x>2]` |
| 集合推导 | `｛＄ｘ 对于 ＄ｘ 在 … ｝` | `{x for x in …}` |
| 字典推导 | `｛＄ｋ：＄ｖ 对于 … ｝` | `{k: v for …}` |
| 切片 | `＄列表［１：３］` / `［：：２］` / `［－１］` | `列表[1:3]` / `[::2]` / `[-1]` |
| 成员 / 身份 | `在` / `不在` / `是` / `不是` | `in` / `not in` / `is` / `is not` |
| 类型注解 | `函数 f（＄ｘ： 整数） 返回类型 文本` | `def f(x: int) -> str:` |
| 箭头函数 | `箭头（＄ｘ） ： ＄ｘ＋１` | `lambda x: x+1` |
| f-string | `插值「你好，｛＄名字｝」` | `f"你好，{名字}"` |
| 海象运算符 | `（＄ｎ ：＝ 计数（＄列表））` | `(n := len(列表))` |
| 生成器 | `产出 ＄ｘ` + `下一（生成器）` | `yield x` + `next(生成器)` |
| 异步 | `异步 函数 …` / `等待 …` | `async def …` / `await …` |
| 上下文管理 | `上下文 （打开文件（…） 当作 ＄ｆ） ｛ … ｝` | `with open(…) as f: …` |
| for-else | `遍历（… 作为 ＄ｘ）｛…｝ 否则 ｛…｝` | `for x in …: … else: …` |
| 断言 / 删除 | `断言 …` / `删除 ＄字典［…］` | `assert …` / `del 字典[…]` |
| Python 内置 | `整数序列/枚举/配对/全部/任一/映射/过滤/下一/打开文件` | `range/enumerate/zip/all/any/map/filter/next/open` |

注意：

- **遍历数组**仍用甘语传统写法 `作为`（`遍历（＄数组 作为 ＄项）`）；`在` 只用于推导式和成员判断，两者不要混用。
- **对象方法访问**用 `－＞`（如 `＄ｆ－＞read（）`），不要写成 `．`（那是字符串拼接符）。
- f-string 插值里变量直接写 `｛＄名字｝`，翻译时会自动去掉变量名前的 `$`。
- 多线程可用 `新建线程（函数名， 参数）` / `等待线程（线程）`，映射到 `threading.Thread`。

运行示例：

```bash
./gan run-py examples/08_Python特有写法.gan
```

---

## 把已有 PHP 项目转成甘语

`reverse` 是翻译器的反向通道：它把 PHP 代码还原成全中文的甘语源码，之后你就可以用甘语继续维护，再用 `build` 翻译回 PHP。

```bash
./gan reverse app/                  # 整个目录，递归处理所有 .php
./gan reverse app/ -o gan_app/      # 指定输出目录
./gan reverse old.php -o new.gan    # 单个文件
```

批量转换时的行为：

- 只处理 `.php` 文件，其他文件忽略
- 保持原有目录结构，扩展名改为 `.gan`
- 自动跳过 `vendor`、`node_modules`、`.git`、`__pycache__`
- 不会覆盖源文件

转换边界（重要）：

- **字符串内容原样保留**：`"你好，世界"` 不会被改成中文标点；这样不会破坏英文文本、JSON、日期格式等数据
- **注释内容原样保留**，只把注释符换成中文全角形式
- **英文标识符原样保留**：自定义函数名、类名、普通变量名保持英文（避免猜测语义导致改名），但你随时可以在甘语里把它们改成中文
- **已知内容自动汉化**：关键字、内置函数、超全局变量（含 `$this` → `$这个`）、魔幻常量、全角标点、运算符
- `<?php` / `?>` 标签自动去掉；heredoc / nowdoc 整段保护

转换后建议用 `gan build` 生成 PHP 并跑一遍回归测试。项目自带的 6 个示例已通过「PHP → 甘语 → PHP」往返验证，运行输出逐字一致。

---

## 自定义映射配置

对于**未被内置词库收录**的第三方函数或特殊写法，可以给出自己的汉化映射。

```bash
./gan init                         # 生成模板
./gan export-config -o my.json     # 或者导出完整内置映射作为底稿
```

配置格式：

```json
{
  "extend": true,
  "keywords":   { "我的如果": "if" },
  "functions":  { "我的函数": "third_party_func" },
  "superglobals": {},
  "constants": {},
  "symbols":    {}
}
```

- `extend: true`（默认）：在内置映射上**增量覆盖**，同名键以配置为准
- `extend: false`：完全使用此配置，不再加载内置映射（需要自己写全符号表）

使用配置：

```bash
./gan build 你的程序.gan -c my.json
./gan run   你的程序.gan -c my.json -w
```

加 `-w` 后，翻译器会把「看起来像函数调用、但未识别的中文标识符」提示出来，方便你补映射。

---

## 套壳与二次开发

翻译逻辑集中在 `gan_compiler.py`，不依赖命令行，可直接被其他程序调用：

```python
from gan_compiler import GanCompiler

compiler = GanCompiler()                 # 也可传 config={...} 加载自定义映射
result = compiler.compile('输出 「你好，甘语！」；')

print(result.code)       # <?php\necho "你好，甘语！";\n
print(result.warnings)   # 警告列表
print(result.stats)      # 各类替换计数

result2 = compiler.compile_file('程序.gan')
```

以后要套图形界面 / 编辑器插件 / Web 服务，只需调用 `compile()` 拿到 `code`、`warnings`、`stats` 即可，无需改动翻译引擎。

---

## 设计说明与边界

- 甘语是**翻译器**，不是解释器；生成的 PHP 代码就是最终执行体，语义与手写 PHP 完全一致
- 翻译器自动为源码补 `<?php` 头；源码里如果已有 `<?php` 则不重复添加
- 字符串内部按「文本」对待：中文标点、汉字、中文文本原样保留；只有全角 ASCII 技术字符（字母、数字、`－`、`．` 等）转半角
- 注释内部完全不翻译
- heredoc / nowdoc（`《《《标签`）整段内容原样保护；中文标签会自动改写成安全的 ASCII 标签，结束标签自动补分号，兼容 PHP 8
- 自定义中文函数名、类名、变量名不需要映射，直接写即可运行

完整对照表见 [甘语语法手册.md](./甘语语法手册.md)。
