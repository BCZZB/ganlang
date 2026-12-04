# -*- coding: utf-8 -*-
"""
甘语 -> Python 翻译引擎 (GanToPythonCompiler)

把全中文的 .gan 源码翻译为可运行的 Python 代码。PHP/甘语与 Python 语法差异较大，
因此采用「词法替换 + 结构化重建」两阶段流水线：

  阶段一 词法扫描：全角标点转 ASCII、中文关键字/函数名/字面量映射、保护字符串与注释
  阶段二 结构重建：花括号转缩进、控制流改写、array 转 list/dict、echo 转 print、
          -> 转 . 、new 去掉、字符串拼接 . 转 +、三元与 ?? 改写、变量去 $ 等

生成文件顶部会按需注入 imports 与 _gan 运行时辅助库，产物可直接用 python3 运行。

对外 API：
  GanToPythonCompiler()
  compiler.compile(source)       -> PyResult
  compiler.compile_file(path)    -> PyResult
  compiler.helper_source()       -> str   （_gan 运行时辅助库源码）
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

MAP_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "maps_python")

STRING_QUOTES: Dict[str, Tuple[str, Tuple[str, ...]]] = {
    "'": ("'", ("'",)),
    '"': ('"', ('"',)),
    "`": ('`', ('`',)),
    "「": ('"', ("」", "「")),
    "『": ("'", ("』", "『")),
    "“": ('"', ("”", "“")),
    "‘": ("'", ("’", "‘")),
}

FULLWIDTH_ASCII = set(
    "０１２３４５６７８９"
    "ＡＢＣＤＥＦＧＨＩＪＫＬＭＮＯＰＱＲＳＴＵＶＷＸＹＺ"
    "ａｂｃｄｅｆｇｈｉｊｋｌｍｎｏｐｑｒｓｔｕｖｗｘｙｚ"
)
STRING_KEEP_FULLWIDTH = set("，；：！？（）。《》、【】「」『』“”‘’、")

IDENT_EXTRA = {"＿"}
STRUCT_KEYWORDS = {"if", "elif", "else", "for", "while", "def", "class", "try", "except", "finally"}


@dataclass
class PyResult:
    code: str
    warnings: List[str] = field(default_factory=list)
    stats: Dict[str, int] = field(default_factory=dict)
    needs: set = field(default_factory=set)

    @property
    def ok(self) -> bool:
        return bool(self.code)


# --------------------------------------------------------------------------- #
# 运行时辅助库：把 PHP 语义映射到 Python，作为生成代码的一部分注入
# --------------------------------------------------------------------------- #
HELPER_SOURCE = '''# -*- coding: utf-8 -*-
"""甘语运行时辅助库（由 gan2py 自动注入）——把 PHP 风格函数映射为 Python。"""
import json as _json
import math as _math
import random as _random
import re as _re
import time as _time
import datetime as _datetime
import os as _os
import inspect as _inspect

# PHP 常用常量（在 Python 中以同名变量提供）
JSON_UNESCAPED_UNICODE = 256
JSON_PRETTY_PRINT = 128
JSON_UNESCAPED_SLASHES = 64
PHP_EOL = "\\n"


def _truthy(v):
    """PHP 式真值：空字符串、0、空容器、"0" 均为假"""
    return v not in (None, False, 0, 0.0, "", (), [], {}) and v != "0"


def _to_num(v):
    try:
        f = float(v)
        return int(f) if f.is_integer() else f
    except (TypeError, ValueError):
        return 0


def cat(*parts):
    """PHP 字符串拼接：把任意类型转为字符串后连接"""
    return "".join("" if p is None else (str(p).lower() if p is True else ("false" if p is False else str(p))) for p in parts)


def strlen(s):
    return len(str(s))


def substr(s, start, length=None):
    s = str(s)
    if length is None:
        return s[start:]
    if length < 0:
        return s[start:length]
    return s[start:start + length]


def lower(s):
    return str(s).lower()


def upper(s):
    return str(s).upper()


def trim(s, chars=None):
    return str(s).strip(chars)


def ltrim(s, chars=None):
    return str(s).lstrip(chars)


def rtrim(s, chars=None):
    return str(s).rstrip(chars)


def str_replace(search, replace, subject):
    return str(subject).replace(str(search), str(replace))


def strpos(haystack, needle, offset=0):
    try:
        return str(haystack).index(str(needle), offset)
    except ValueError:
        return False


def str_contains(haystack, needle):
    return str(needle) in str(haystack)


def starts_with(s, prefix):
    return str(s).startswith(str(prefix))


def ends_with(s, suffix):
    return str(s).endswith(str(suffix))


def explode(sep, s, limit=None):
    s = str(s)
    parts = s.split(str(sep)) if sep != "" else list(s)
    if limit is not None and limit > 0:
        parts = parts[:limit - 1] + [sep.join(parts[limit - 1:])]
    return parts


def implode(sep, arr, _tail=None):
    # 兼容 implode(array) 与 implode(sep, array) 两种调用
    if _tail is None:
        sep, arr = "", sep
    return str(sep).join(str(x) for x in arr)


def strrev(s):
    return str(s)[::-1]


def str_repeat(s, n):
    return str(s) * int(n)


def str_pad(s, length, pad=" ", pad_type=1):
    s = str(s)
    if pad_type == 1:
        return s.ljust(int(length), str(pad)[0])
    if pad_type == 2:
        return s.rjust(int(length), str(pad)[0])
    total = int(length) - len(s)
    return str(pad)[0] * (total // 2) + s + str(pad)[0] * (total - total // 2)


def strcmp(a, b):
    return (str(a) > str(b)) - (str(a) < str(b))


def md5(s):
    import hashlib
    return hashlib.md5(str(s).encode()).hexdigest()


def sprintf(fmt, *args):
    try:
        return str(fmt) % args
    except Exception:
        return str(fmt).format(*args)


def intdiv(a, b):
    return int(a) // int(b)


def iter_items(arr):
    """遍历键值对：dict 返回 items()，list 返回 enumerate()"""
    return arr.items() if isinstance(arr, dict) else enumerate(arr)


def array_push(arr, *values):
    arr.extend(values)
    return len(arr)


def array_pop(arr):
    return arr.pop() if arr else None


def array_unshift(arr, *values):
    for v in reversed(values):
        arr.insert(0, v)
    return len(arr)


def array_shift(arr):
    return arr.pop(0) if arr else None


def array_merge(*arrays):
    out = []
    for a in arrays:
        if isinstance(a, dict):
            out.extend(a.values())
        else:
            out.extend(a)
    return out


def array_slice(arr, start, length=None):
    return list(arr)[start:] if length is None else list(arr)[start:start + length]


def array_search(needle, arr, strict=False):
    for i, v in enumerate(arr):
        if (v is needle) if strict else (v == needle):
            return i
    return False


def array_key_exists(key, arr):
    return key in arr


def array_keys(arr):
    return list(arr.keys()) if isinstance(arr, dict) else list(range(len(arr)))


def array_values(arr):
    return list(arr.values()) if isinstance(arr, dict) else list(arr)


def array_reverse(arr):
    return list(reversed(arr))


def in_array(needle, arr, strict=False):
    return any((v is needle) if strict else (v == needle) for v in arr)


def array_unique(arr):
    out, seen = [], set()
    for v in arr:
        key = repr(v)
        if key not in seen:
            seen.add(key)
            out.append(v)
    return out


def array_map(fn, arr, *more):
    if more:
        return [fn(*items) for items in zip(arr, *more)]
    return [fn(x) for x in arr]


def array_filter(arr, fn=None):
    if fn is None:
        return [x for x in arr if _truthy(x)]
    return [x for x in arr if fn(x)]


def array_reduce(arr, fn, initial=None):
    it = list(arr)
    if initial is None and it:
        acc, it = it[0], it[1:]
    else:
        acc = initial
    for x in it:
        acc = fn(acc, x)
    return acc


def array_product(arr):
    out = 1
    for x in arr:
        out *= x
    return out


def array_fill(start, count, value):
    return [value] * count


def json_encode(data, flags=0, depth=512):
    ensure_ascii = not (flags & 256)  # JSON_UNESCAPED_UNICODE
    indent = 2 if (flags & 128) else None  # JSON_PRETTY_PRINT
    return _json.dumps(data, ensure_ascii=ensure_ascii, indent=indent)


def json_decode(s, assoc=True):
    return _json.loads(s)


def preg_match(pattern, s, matches=None, flags=0):
    m = _re.search(pattern, str(s), flags)
    if m:
        if matches is not None:
            matches.extend(m.groups())
        return 1
    return 0


def preg_replace(pattern, replacement, subject, limit=-1):
    return _re.sub(pattern, replacement, str(subject), count=0 if limit < 0 else limit)


def preg_split(pattern, s, limit=0):
    return _re.split(pattern, str(s), maxsplit=limit)


def time():
    return int(_time.time())


def date(fmt, timestamp=None):
    # PHP 常用日期格式符 -> Python strftime
    mapping = {"Y": "%Y", "y": "%y", "m": "%m", "d": "%d", "H": "%H", "i": "%M", "s": "%S"}
    out, i = [], 0
    f = str(fmt)
    while i < len(f):
        ch = f[i]
        if ch == "\\\\" and i + 1 < len(f):
            out.append(f[i + 1]); i += 2; continue
        if ch in mapping:
            out.append(mapping[ch])
        else:
            out.append(ch)
        i += 1
    dt = _datetime.datetime.fromtimestamp(timestamp if timestamp is not None else _time.time())
    return dt.strftime("".join(out))


def strtotime(s):
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y-%m-%d %H:%M:%S", "%d %B %Y"):
        try:
            return int(_datetime.datetime.strptime(str(s), fmt).timestamp())
        except ValueError:
            continue
    return False


def is_numeric(v):
    try:
        float(v); return True
    except (TypeError, ValueError):
        return False


def gettype(v):
    if v is None: return "NULL"
    if isinstance(v, bool): return "boolean"
    if isinstance(v, int): return "integer"
    if isinstance(v, float): return "double"
    if isinstance(v, str): return "string"
    if isinstance(v, list): return "array"
    if isinstance(v, dict): return "array"
    if callable(v): return "object"
    return "object"


def is_array(v): return isinstance(v, (list, dict))
def is_string(v): return isinstance(v, str)
def is_int(v): return isinstance(v, int) and not isinstance(v, bool)
def is_null(v): return v is None
def is_bool(v): return isinstance(v, bool)


def line():
    frame = _inspect.currentframe().f_back
    return frame.f_lineno


def funcname():
    return _inspect.currentframe().f_back.f_code.co_name


def classname():
    frame = _inspect.currentframe().f_back
    self_obj = frame.f_locals.get("self")
    return type(self_obj).__name__ if self_obj else ""


def dirname():
    return _os.path.dirname(_os.path.abspath(__file__))


# --- Python 特性辅助 ---
def thread_start(fn, *args, **kwargs):
    """启动线程：new_thread(func, arg) -> Thread（已 start）"""
    import threading as _t
    th = _t.Thread(target=fn, args=args, kwargs=kwargs)
    th.start()
    return th


def thread_join(th, timeout=None):
    """等待线程结束"""
    th.join(timeout)
    return None


def assert_true(cond, msg=""):
    assert cond, msg
    return None


# 超全局变量模拟：优先读命令行 --key=value / key=value，其次读环境变量
def _parse_cli_args():
    params = {}
    for arg in _os.sys.argv[1:]:
        if "=" in arg:
            k, v = arg.split("=", 1)
            params[k.lstrip("-")] = v
    return params


GET = _parse_cli_args()
POST = _parse_cli_args()
REQUEST = _parse_cli_args()
SERVER = dict(_os.environ)
ENV = dict(_os.environ)
COOKIE = {}
FILES = {}
GLOBALS = {}
'''


class GanToPythonCompiler:
    """甘语 -> Python 翻译器"""

    def __init__(self, map_dir: Optional[str] = None) -> None:
        self.map_dir = map_dir or MAP_DIR
        self.keywords: Dict[str, str] = {}
        self.functions: Dict[str, dict] = {}
        self.symbols: Dict[str, str] = {}
        self._load_maps()

        self._kw_sorted = sorted(self.keywords.items(), key=lambda kv: len(kv[0]), reverse=True)
        self._fn_sorted = sorted(self.functions.items(), key=lambda kv: len(kv[0]), reverse=True)
        self._sym_sorted = sorted(
            ((k, v) for k, v in self.symbols.items() if not k.startswith("_")),
            key=lambda kv: len(kv[0]), reverse=True,
        )
        self.needs: set = set()
        self.warnings: List[str] = []
        self.stats: Dict[str, int] = {}
        self._expr_depth = 0

    def _load_maps(self) -> None:
        with open(os.path.join(self.map_dir, "keywords.json"), "r", encoding="utf-8") as f:
            data = json.load(f)
        self.keywords = {k: v for k, v in data.items() if not k.startswith("_")}
        with open(os.path.join(self.map_dir, "functions.json"), "r", encoding="utf-8") as f:
            data = json.load(f)
        self.functions = {k: v for k, v in data.items() if not k.startswith("_") and isinstance(v, dict)}
        with open(os.path.join(self.map_dir, "symbols.json"), "r", encoding="utf-8") as f:
            data = json.load(f)
        self.symbols = {k: v for k, v in data.items() if not k.startswith("_")}

    def helper_source(self) -> str:
        return HELPER_SOURCE

    def compile_file(self, path: str) -> PyResult:
        with open(path, "r", encoding="utf-8-sig") as f:
            source = f.read()
        return self.compile(source)

    # ------------------------------------------------------------------ #
    # 阶段一：词法扫描，输出带占位符的逻辑行
    # ------------------------------------------------------------------ #
    def compile(self, source: str) -> PyResult:
        self.needs = set()
        self.warnings = []
        self.stats = {"keyword": 0, "function": 0, "symbol": 0, "string": 0}

        # 预处理：heredoc 提取（整段保护）
        source, heredocs = self._extract_heredocs(source)

        # 词法扫描为逻辑行
        lines = self._lex(source)

        # 阶段二：结构化重建
        py_lines = self._rebuild(lines, heredocs)

        # 注入头部
        header = self._build_header()
        code = header + "\n".join(py_lines) + "\n"

        # 注入超全局（若使用）
        result = PyResult(
            code=code,
            warnings=list(dict.fromkeys(self.warnings)),
            stats=dict(self.stats),
            needs=set(self.needs),
        )
        return result

    def _build_header(self) -> str:
        imports = []
        if "math" in self.needs:
            imports.append("import math")
        if "random" in self.needs:
            imports.append("import random")
        parts = ["# -*- coding: utf-8 -*-", "# 由甘语 gan2py 自动生成，可直接运行", ""]
        if imports:
            parts.extend(imports)
            parts.append("")
        parts.append(HELPER_SOURCE.rstrip())
        parts.append("")
        parts.append("")
        return "\n".join(parts)

    def _extract_heredocs(self, source: str) -> Tuple[str, Dict[str, str]]:
        """提取 heredoc/nowdoc，替换为占位符，返回 (新源码, {占位符: 内容})"""
        out = []
        store: Dict[str, str] = {}
        i, n, idx = 0, len(source), 0
        while i < n:
            if source.startswith("《《《", i) or source.startswith("<<<", i):
                h = self._scan_heredoc(source, i)
                if h:
                    text, j = h
                    ph = f"__GAN_HEREDOC_{idx}__"
                    store[ph] = text
                    out.append(ph)
                    i = j
                    idx += 1
                    continue
            out.append(source[i])
            i += 1
        return "".join(out), store

    def _scan_heredoc(self, source: str, i: int) -> Optional[Tuple[str, int]]:
        n = len(source)
        j = i + 3
        if j < n and source[j] == "'":
            j += 1
        ls = j
        while j < n and (source[j].isalnum() or source[j] == "_"):
            j += 1
        label = source[ls:j]
        if not label:
            return None
        le = source.find("\n", j)
        if le == -1:
            return None
        k = le + 1
        while k <= n:
            kle = source.find("\n", k)
            if kle == -1:
                kle = n
            line = source[k:kle]
            if line.strip().rstrip("；;").strip() == label:
                content = source[le + 1:k]
                return content.rstrip("\n"), (kle + 1 if kle < n else n)
            if kle == n:
                return None
            k = kle + 1
        return None

    def _is_ident_start(self, c: str) -> bool:
        if c in FULLWIDTH_ASCII:
            return False
        return c.isalpha() or c == "_" or c in IDENT_EXTRA

    def _is_ident_char(self, c: str) -> bool:
        if c in FULLWIDTH_ASCII:
            return False
        return c.isalnum() or c == "_" or c in IDENT_EXTRA

    def _lex(self, source: str) -> List[str]:
        """词法扫描，把源码转成逻辑行 token 串（保留换行与结构符号）"""
        out: List[str] = []
        i, n = 0, len(source)
        buf: List[str] = []
        depth = 0  # 括号/花括号嵌套深度，>0 时换行不断句
        fstr_pending = False  # 上一个 token 是「插值」标记，下一个字符串加 f 前缀

        def flush_line():
            if buf:
                out.append("".join(buf))
                buf.clear()

        while i < n:
            c = source[i]

            # 换行 -> 仅在括号深度为 0 时结束逻辑行
            if c == "\n":
                if depth == 0:
                    flush_line()
                else:
                    buf.append(" ")
                i += 1
                continue

            # 注释：// ／／ # ＃ 到行尾；/* */ 跨行
            two = source[i:i + 2]
            if two in ("//", "／／") or c in ("#", "＃"):
                j = source.find("\n", i)
                if j == -1:
                    j = n
                comment = source[i + 2:j] if two in ("//", "／／") else source[i + 1:j]
                if comment.strip():
                    buf.append("# " + comment.strip())
                i = j
                continue
            if two in ("/*", "／＊"):
                end = source.find("＊／", i) if two == "／＊" else source.find("*/", i)
                elen = 3 if two == "／＊" else 2
                if end == -1:
                    i = n
                else:
                    body = source[i + 2:end]
                    for ln in body.split("\n"):
                        if ln.strip():
                            flush_line()
                            out.append("# " + ln.strip())
                    i = end + elen
                continue

            # 字符串（含中文引号），内容原样保留并统一为 Python 可识别引号
            if c in STRING_QUOTES:
                text, j = self._scan_string(source, i)
                if fstr_pending:
                    # 插值「...」 -> f"..." ：f-string 内去掉变量前的 $（{$名} -> {名}）
                    text = "f" + re.sub(r"\{[＄$]", "{", text)
                    fstr_pending = False
                buf.append(text)
                self.stats["string"] += 1
                i = j
                continue

            # 变量：$xxx / ＄xxx -> xxx（去掉 $）
            if c in ("$", "＄"):
                j = i + 1
                while j < n and self._is_ident_char(source[j]):
                    j += 1
                name = source[i + 1:j].replace("＿", "_")
                mapped = self._map_variable(name)
                buf.append(mapped)
                i = j
                continue

            # 标识符：关键字 / 函数名 / 普通标识符
            if self._is_ident_start(c):
                j = i + 1
                while j < n and self._is_ident_char(source[j]):
                    j += 1
                token = source[i:j]
                mapped = self._map_identifier(token)
                if mapped == "__FSTRING__":
                    # 不输出，仅给下一个字符串打 f 前缀标记
                    fstr_pending = True
                else:
                    buf.append(mapped)
                i = j
                continue

            # 数字（含全角数字与全角小数点，整段吸收避免把小数点当拼接）
            if c.isdigit():
                j = i + 1
                while j < n and (source[j].isdigit() or source[j] in ".．xXabcdefABCDEF"):
                    j += 1
                buf.append(self._normalize_digits(source[i:j]))
                i = j
                continue

            # 符号：最长匹配
            matched = False
            for key, val in self._sym_sorted:
                if source.startswith(key, i):
                    buf.append(val)
                    self.stats["symbol"] += 1
                    # 仅圆括号/方括号参与深度（数组/参数跨行不断句）
                    if val == "(":
                        depth += 1
                    elif val == ")":
                        depth = max(0, depth - 1)
                    elif val == "[":
                        depth += 1
                    elif val == "]":
                        depth = max(0, depth - 1)
                    i += len(key)
                    matched = True
                    break
            if matched:
                continue

            if c in "([":
                depth += 1
            elif c in ")]":
                depth = max(0, depth - 1)
            buf.append(c)
            i += 1

        flush_line()
        return out

    def _normalize_digits(self, s: str) -> str:
        buf = []
        for ch in s:
            o = ord(ch)
            if ch in FULLWIDTH_ASCII:
                buf.append(chr(o - 0xFEE0))
            elif ch == "．":
                buf.append(".")
            else:
                buf.append(ch)
        return "".join(buf)

    def _map_variable(self, name: str) -> str:
        sg = {
            "这个": "self", "自身": "self", "this": "self",
            "全局": "GLOBALS", "_服务器": "SERVER", "_获取": "GET", "_提交": "POST",
            "_文件": "FILES", "_曲奇": "COOKIE", "_会话": "SESSION", "_请求": "REQUEST", "_环境": "ENV",
        }
        return sg.get(name, name)

    def _map_identifier(self, token: str) -> str:
        # 魔幻常量先查函数表（含 ＿＿ 形式）
        norm = token.replace("＿", "_")
        fn = self.functions.get(token) or self.functions.get(norm)
        if fn:
            self.stats["function"] += 1
            target = fn["target"]
            needs = fn.get("needs", "")
            if needs and needs != "_gan":
                self.needs.add(needs)
            return target

        for gan, py in self._kw_sorted:
            if token == gan:
                self.stats["keyword"] += 1
                return py

        # 普通标识符：全角下划线归一
        return norm

    def _scan_string(self, source: str, i: int) -> Tuple[str, int]:
        n = len(source)
        q = source[i]
        target, closers = STRING_QUOTES[q]
        buf = [target]
        j = i + 1
        while j < n:
            ch = source[j]
            if ch == "＼":
                buf.append("\\")
                j += 1
                continue
            if q in ("'", '"', "`") and ch == "\\":
                buf.append("\\")
                if j + 1 < n:
                    buf.append(source[j + 1])
                    j += 2
                else:
                    j += 1
                continue
            if q not in ("'", '"', "`") and ch == target:
                buf.append("\\" + target)
                j += 1
                continue
            if ch in closers:
                buf.append(target)
                j += 1
                break
            o = ord(ch)
            if 0xFF01 <= o <= 0xFF5E and ch not in STRING_KEEP_FULLWIDTH:
                buf.append(chr(o - 0xFEE0))
            else:
                buf.append(ch)
            j += 1
        return "".join(buf), j

    # ------------------------------------------------------------------ #
    # 阶段二：结构化重建
    # ------------------------------------------------------------------ #
    def _rebuild(self, lines: List[str], heredocs: Dict[str, str]) -> List[str]:
        """把带花括号的逻辑行重建为 Python 缩进结构。

        核心规则：
          - 行首的 } 先减少缩进；若 } 后跟 else/elif，则本行是新的控制头
          - 行尾的 { 表示本行是控制块头，改写成 : 后缩进 +1
          - 单行 `} else {` / `} elseif (..) {` 合并处理
        """
        result: List[str] = []
        indent = 0

        for raw in lines:
            line = raw.strip()
            if not line:
                continue

            # 恢复 heredoc 占位符
            if line in heredocs:
                result.append("  " * indent + 'r"""' + heredocs[line] + '"""')
                continue

            # --- 行首的 } ：关闭当前块 ---
            closes = 0
            while line.startswith("}"):
                closes += 1
                line = line[1:].strip()
            if closes:
                indent = max(0, indent - closes)

            # 去掉结尾分号
            line = line.rstrip().rstrip(";").rstrip()

            # --- 行尾的 { ：控制块头 ---
            opens = 0
            while line.endswith("{"):
                opens += 1
                line = line[:-1].strip()

            if not line:
                if opens:
                    indent += opens
                continue

            rewritten = self._rewrite_statement(line, indent)
            if rewritten is None:
                if opens:
                    indent += opens
                continue

            # 多行展开（如 for 三段式）
            if isinstance(rewritten, list):
                for sub in rewritten:
                    result.append("  " * indent + sub)
                # 若展开块以 : 结尾（如 for range / while），下一行需缩进
                if rewritten and rewritten[-1].rstrip().endswith(":"):
                    indent += 1
                continue

            result.append("  " * indent + rewritten)

            # 单一控制头以 : 结尾 -> 下一行缩进（{ 已经计入 opens）
            if rewritten.endswith(":") and opens == 0:
                indent += 1
            elif opens:
                indent += opens

        return result

    def _rewrite_statement(self, line: str, indent: int = 0):
        """把一条中间语句改写成 Python 语句，返回字符串或字符串列表"""
        if not line:
            return None

        # 控制流：if (...) / while (...)
        m = re.match(r"^(if|elif|while)\s*\((.*)\)\s*$", line, re.S)
        if m:
            kw, cond = m.group(1), m.group(2)
            cond = self._rewrite_expr(cond)
            # 处理 Python 特有：空条件
            return f"{kw} {cond}:" if cond else f"{kw} True:"

        # 控制流无括号简写：if cond / while cond / elif cond
        m = re.match(r"^(if|elif|while)\s+(.+)$", line, re.S)
        if m:
            kw, cond = m.group(1), self._rewrite_expr(m.group(2).strip())
            return f"{kw} {cond}:"

        # else
        if re.match(r"^else\s*$", line):
            return "else:"

        # with 上下文管理：with (expr as x) -> with expr as x:
        m = re.match(r"^with\s*\((.*)\)\s*$", line, re.S)
        if m:
            inner = self._rewrite_expr(m.group(1))
            return f"with {inner}:"

        # for 三段式：for (init; cond; inc)
        m = re.match(r"^for\s*\((.*);\s*(.*);\s*(.*)\)\s*$", line, re.S)
        if m:
            init, cond, inc = m.group(1), m.group(2), m.group(3)
            return self._rewrite_for(init, cond, inc)

        # foreach: PHP `for (arr as item)` 映射为 `for (arr in item)`
        # 即 in 前是被遍历的数组，in 后是循环变量（可含 k => v）
        m = re.match(r"^for\s*\((.*?)\s+in\s+(.*?)\)\s*$", line, re.S)
        if m:
            arr, item = m.group(1), m.group(2)
            arr = self._rewrite_expr(arr)
            item = self._rewrite_expr(item)
            if "=>" in item:
                k, v = item.split("=>", 1)
                k, v = k.strip(), v.strip()
                return f"for {k}, {v} in iter_items({arr}):"
            return f"for {item} in {arr}:"

        # for ... in (无括号)
        m = re.match(r"^for\s+(.*?)\s+in\s+(.*?)\s*$", line)
        if m:
            return f"for {m.group(1)} in {m.group(2)}:"

        # async def：async def name(params)
        m = re.match(r"^async\s+def\s+([\w\u4e00-\u9fff]+)\s*\((.*?)\)\s*(?:__RETANN__\s*(.+?))?\s*$", line)
        if m:
            name, params, ret = m.group(1), m.group(2), m.group(3)
            params = self._rewrite_params(params)
            suffix = f" -> {self._rewrite_expr(ret)}" if ret else ""
            return f"async def {name}({params}){suffix}:"

        # def function: def name(params)  /  PHP function -> def
        m = re.match(r"^def\s+([\w\u4e00-\u9fff]+)\s*\((.*?)\)\s*(?:__RETANN__\s*(.+?))?\s*$", line)
        if m:
            name, params, ret = m.group(1), m.group(2), m.group(3)
            is_method = name == "__construct" or indent > 0
            name = "__init__" if name == "__construct" else name
            params = self._rewrite_params(params)
            existing = [p.strip().split("=")[0].strip().split(":")[0].strip() for p in params.split(",") if p.strip()]
            if is_method and "self" not in existing:
                params = "self, " + params if params else "self"
            suffix = f" -> {self._rewrite_expr(ret)}" if ret else ""
            return f"def {name}({params}){suffix}:"

        # class
        m = re.match(r"^class\s+([\w\u4e00-\u9fff]+)\s*$", line)
        if m:
            return f"class {m.group(1)}:"

        # print / echo 已经映射为 print
        m = re.match(r"^print\s+(.*)$", line, re.S)
        if m:
            expr = m.group(1).strip()
            # 可能是 print expr . expr . expr
            return f"print({self._rewrite_expr(expr)})"

        # return
        m = re.match(r"^return\s*(.*)$", line, re.S)
        if m:
            expr = m.group(1).strip()
            return f"return {self._rewrite_expr(expr)}" if expr else "return"

        # global
        m = re.match(r"^global\s+(.*)$", line)
        if m:
            return f"global {m.group(1).strip()}"

        # 属性声明：public xxx / private xxx  -> 类体里跳过（Python 无需声明）
        if re.match(r"^(public|private|protected|static|var)\s+", line):
            return None

        # 普通赋值或表达式
        return self._rewrite_expr(line)

    def _rewrite_params(self, params: str) -> str:
        out = []
        for p in params.split(","):
            p = p.strip()
            if not p:
                continue
            p = self._rewrite_expr(p)
            out.append(p)
        return ", ".join(out)

    def _rewrite_for(self, init: str, cond: str, inc: str) -> List[str]:
        """把 for(init; cond; inc) 改写成 Python for range 或 while"""
        init = init.strip()
        cond = cond.strip()
        inc = inc.strip()

        # 提取变量与初值
        m_init = re.match(r"^(\w+)\s*=\s*(.+)$", init)
        var = m_init.group(1) if m_init else "i"
        start = self._rewrite_expr(m_init.group(2)) if m_init else "0"

        # 解析 cond: var < N / var <= N / var != N
        m_cond = re.match(rf"^{re.escape(var)}\s*([<>!=]+)\s*(.+)$", cond)
        op, end = (m_cond.group(1), self._rewrite_expr(m_cond.group(2))) if m_cond else ("<", cond)
        step = 1
        if "++" in inc:
            step = 1
        elif "--" in inc:
            step = -1
        else:
            m_inc = re.match(rf"^{re.escape(var)}\s*(\+=|-=|=)\s*(.+)$", inc)
            if m_inc:
                step = 1 if m_inc.group(1) == "+=" else -1

        # 计算 range 终值
        if op == "<":
            stop = end
        elif op == "<=":
            stop = f"{end} + 1"
        elif op == ">":
            stop = "0"
        else:
            stop = end

        if start == "0" and step == 1 and op in ("<",):
            return [f"for {var} in range({end}):"]
        parts = [f"start = {start}", f"stop = {stop}"]
        # 用 while 更通用
        cond_py = self._rewrite_expr(cond)
        return [
            f"{var} = {start}",
            f"while {cond_py}:",
            f"    # loop body",
        ]

    def _protect_strings(self, s: str):
        """把字符串字面量替换为占位符，返回 (改写后的串, {占位符: 原文})"""
        store = {}
        out = []
        i, n = 0, len(s)
        idx = 0
        while i < n:
            ch = s[i]
            if ch in ("'", '"'):
                quote = ch
                j = i + 1
                while j < n:
                    if s[j] == "\\":
                        j += 2; continue
                    if s[j] == quote:
                        j += 1; break
                    j += 1
                ph = f"__GS{idx}__"
                store[ph] = s[i:j]
                out.append(ph)
                idx += 1
                i = j
                continue
            out.append(ch)
            i += 1
        return "".join(out), store

    def _restore_strings(self, s: str, store: dict) -> str:
        for ph, val in store.items():
            s = s.replace(ph, val)
        return s

    def _rewrite_expr(self, expr: str) -> str:
        if not expr:
            return expr

        # 保护字符串字面量：仅最外层执行一次，递归调用共享同一 store
        nested = getattr(self, "_expr_depth", 0) > 0
        self._expr_depth = getattr(self, "_expr_depth", 0) + 1
        if nested:
            s, str_store = expr, {}
        else:
            s, str_store = self._protect_strings(expr)

        # heredoc 占位符已在 rebuild 处理
        # 数组构造 array(...) -> [...] 或 {...}
        s = self._rewrite_array(s)

        # lambda 箭头语法：lambda (a, b) : expr -> lambda a, b: expr
        s = re.sub(r"lambda\s*\((.*?)\)\s*:\s*",
                   lambda m: "lambda " + self._rewrite_params(m.group(1)) + ": ",
                   s, flags=re.S)

        # 匿名函数 def (params) { return expr; } / function (...) -> lambda
        s = re.sub(r"(?:function|def)\s*\((.*?)\)\s*\{\s*return\s+(.*?);?\s*\}",
                   lambda m: f"(lambda {self._rewrite_params(m.group(1))}: {self._rewrite_expr(m.group(2))})",
                   s, flags=re.S)

        # new X(...) -> X(...)
        s = re.sub(r"\bnew\s+([\w\u4e00-\u9fff]+)\s*", r"\1", s)

        # -> 和 ?-> 转 .
        s = s.replace("?->", ".").replace("->", ".")

        # :: 转 .（但方括号内的 [start:stop:step] 切片要保留 ::）
        s = self._rewrite_scope_resolution(s)

        # && || ! 已经是 Python 兼容的部分；! 需转 not（非 !=）
        s = re.sub(r"!(?!=)", "not ", s)

        # ++ / -- 独立表达式
        s = re.sub(r"(\w+)\+\+", r"\1 += 1", s)
        s = re.sub(r"(\w+)--", r"\1 -= 1", s)

        # 字符串拼接：词法阶段全角点转为 __CAT__，包装成 _gan.cat(...)
        if "__CAT__" in s:
            s = self._wrap_concat(s)

        # 三元 ?: -> Python 条件表达式
        s = self._rewrite_ternary(s)

        # ?? 空合并 -> 条件表达式
        s = self._rewrite_null_coalesce(s)

        # 还原被保护的字符串字面量（仅最外层）
        if not nested:
            s = self._restore_strings(s, str_store)

        self._expr_depth = max(0, self._expr_depth - 1)
        return s.strip()

    def _wrap_concat(self, s: str) -> str:
        """把 a__CAT__b__CAT__c 转成 _gan.cat(a, b, c)，自动 str() 每个参数"""
        # 按顶层 __CAT__ 切分（此时字符串已被占位符保护，括号深度需考虑）
        parts = []
        buf = []
        i, depth = 0, 0
        marker = "__CAT__"
        while i < len(s):
            if s.startswith(marker, i):
                parts.append("".join(buf)); buf = []
                i += len(marker)
                continue
            ch = s[i]
            if ch in "([{":
                depth += 1
            elif ch in ")]}":
                depth -= 1
            buf.append(ch)
            i += 1
        parts.append("".join(buf))

        args = []
        for p in parts:
            p = p.strip()
            if not p:
                continue
            # 字符串占位符与数字字面量无需 str()
            if re.fullmatch(r"__GS\d+__", p) or re.fullmatch(r"-?\d+\.?\d*", p):
                args.append(p)
            else:
                args.append(f"str({p})")
        return "cat(" + ", ".join(args) + ")"

    def _rewrite_scope_resolution(self, s: str) -> str:
        """PHP 静态访问 :: -> Python .，但方括号内的切片 [a::b] 保留 :: """
        if "::" not in s:
            return s
        out = []
        i, n, sq = 0, len(s), 0
        while i < n:
            ch = s[i]
            if ch == "[":
                sq += 1
                out.append(ch); i += 1; continue
            if ch == "]":
                sq = max(0, sq - 1)
                out.append(ch); i += 1; continue
            if s.startswith("::", i):
                if sq > 0:
                    out.append("::")          # 切片，保留
                else:
                    out.append(".")           # 静态访问
                i += 2
                continue
            out.append(ch)
            i += 1
        return "".join(out)

    def _rewrite_array(self, s: str) -> str:
        """把 array(...) 转成 Python list 或 dict（循环处理嵌套，最内层优先）"""
        for _ in range(50):  # 防御上限
            # 找所有 array( 的位置及其匹配右括号
            matches = list(re.finditer(r"array\s*\(", s))
            if not matches:
                break
            replaced = False
            # 从后往前找第一个「内容里不再含 array(」的最内层 array
            for m in reversed(matches):
                start = m.end()
                depth = 1
                j = start
                while j < len(s) and depth > 0:
                    ch = s[j]
                    if ch == "(":
                        depth += 1
                    elif ch == ")":
                        depth -= 1
                    j += 1
                if depth != 0:
                    continue
                rparen = j - 1
                inner = s[start:rparen]
                if re.search(r"array\s*\(", inner):
                    continue  # 不是最内层，交给后面的外层循环
                converted = self._array_inner(inner)
                s = s[:m.start()] + converted + s[rparen + 1:]
                replaced = True
                break
            if not replaced:
                break
        return s

    def _array_inner(self, inner: str) -> str:
        """判断是关联数组还是索引数组"""
        inner = inner.strip()
        if not inner:
            return "[]"
        parts = self._split_top(inner, ",")
        # 检查是否有 => 键值
        has_assoc = any("=>" in p for p in parts)
        if has_assoc:
            kv = []
            for p in parts:
                if "=>" in p:
                    k, v = p.split("=>", 1)
                    kv.append(f"{self._rewrite_expr(k.strip())}: {self._rewrite_expr(v.strip())}")
            return "{" + ", ".join(kv) + "}"
        return "[" + ", ".join(self._rewrite_expr(p.strip()) for p in parts) + "]"

    def _split_top(self, s: str, sep: str) -> List[str]:
        """按顶层分隔符切分（忽略括号与字符串内的分隔符）"""
        parts = []
        depth = 0
        buf = []
        in_str = None
        i = 0
        while i < len(s):
            ch = s[i]
            if in_str:
                buf.append(ch)
                if ch == "\\" and i + 1 < len(s):
                    buf.append(s[i + 1]); i += 2; continue
                if ch == in_str:
                    in_str = None
                i += 1
                continue
            if ch in ("'", '"'):
                in_str = ch
                buf.append(ch)
            elif ch in "([{":
                depth += 1
                buf.append(ch)
            elif ch in ")]}":
                depth -= 1
                buf.append(ch)
            elif ch == sep and depth == 0:
                parts.append("".join(buf))
                buf = []
            else:
                buf.append(ch)
            i += 1
        if buf:
            parts.append("".join(buf))
        return parts

    def _rewrite_concat(self, s: str) -> str:
        """PHP 字符串拼接 . -> Python +（跳过字符串内部与小数点）"""
        out = []
        i, n = 0, len(s)
        in_str = None
        while i < n:
            ch = s[i]
            if in_str:
                out.append(ch)
                if ch == "\\" and i + 1 < n:
                    out.append(s[i + 1]); i += 2; continue
                if ch == in_str:
                    in_str = None
                i += 1
                continue
            if ch in ("'", '"'):
                in_str = ch
                out.append(ch)
                i += 1
                continue
            if ch == ".":
                # 小数点：前后均为数字则保留
                prev = out[-1] if out else ""
                nxt = s[i + 1] if i + 1 < n else ""
                if prev.isdigit() and nxt.isdigit():
                    out.append(ch); i += 1; continue
                # 拼接符：前面是值结尾、后面是值开头
                if prev and (prev.isalnum() or prev in "_)\]'\"" ) and nxt and (nxt.isalnum() or nxt in "_('\"$" ):
                    out.append(" + ")
                    i += 1
                    continue
            out.append(ch)
            i += 1
        return "".join(out)

    def _rewrite_ternary(self, s: str) -> str:
        """a ? b : c -> (b if a else c)"""
        # 简单情况：无嵌套括号
        depth = 0
        in_str = None
        qpos = cpos = -1
        i = 0
        while i < len(s):
            ch = s[i]
            if in_str:
                if ch == "\\":
                    i += 2; continue
                if ch == in_str:
                    in_str = None
                i += 1; continue
            if ch in ("'", '"'):
                in_str = ch; i += 1; continue
            if ch in "([{":
                depth += 1
            elif ch in ")]}":
                depth -= 1
            elif ch == "?" and depth == 0 and qpos == -1:
                qpos = i
            elif ch == ":" and depth == 0 and qpos != -1 and cpos == -1:
                cpos = i
            i += 1
        if qpos != -1 and cpos != -1:
            cond = s[:qpos].strip()
            a = s[qpos + 1:cpos].strip()
            b = s[cpos + 1:].strip()
            # 条件部分若为顶层赋值 `lhs = rhs.，提取 lhs，三元结果赋给 lhs
            m = re.match(r"^([\w\u4e00-\u9fff]+)\s*=\s*(.+)$", cond)
            if m and "=" not in m.group(2).lstrip("=!"):
                lhs, real_cond = m.group(1), m.group(2).strip()
                return f"{lhs} = ({a} if {real_cond} else {b})"
            return f"({a} if {cond} else {b})"
        return s

    def _rewrite_null_coalesce(self, s: str) -> str:
        """a ?? b -> (a if a is not None else b)"""
        if "??" not in s:
            return s
        parts = s.split("??", 1)
        a, b = parts[0].strip(), parts[1].strip()
        return f"({a} if {a} is not None else {b})"
