# -*- coding: utf-8 -*-
"""
甘语翻译引擎 (Gan Language Compiler)
将全中文的 .gan 源码翻译为等价的 PHP 代码。

设计目标：
  - 零第三方依赖，仅用 Python 标准库
  - 词法级扫描：字符串、注释内的内容原样保留，不被误替换
  - 支持全角符号 / 中文标点 / 中文引号作为字符串定界符
  - 映射表全部可配置、可导出，便于扩展与套壳

对外 API：
  GanCompiler(config=...)          # 构造
  compiler.compile(source)         # 返回 CompileResult
  compiler.compile_file(path)      # 返回 CompileResult
  compiler.export_config()         # 导出当前生效映射
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Tuple

MAP_FILES = {
    "keywords": "keywords.json",
    "functions": "functions.json",
    "superglobals": "superglobals.json",
    "constants": "constants.json",
    "symbols": "symbols.json",
}

# 中文引号 -> 目标 PHP 引号，以及可接受的结束引号
STRING_QUOTES: Dict[str, Tuple[str, Tuple[str, ...]]] = {
    "'": ("'", ("'",)),
    '"': ('"', ('"',)),
    "`": ("`", ("`",)),
    "「": ('"', ("」", "「")),
    "『": ("'", ("』", "『")),
    "“": ('"', ("”", "“")),
    "‘": ("'", ("’", "‘")),
}

FULLWIDTH_DOLLAR = "＄"
FULLWIDTH_UNDERSCORE = "＿"
FULLWIDTH_BACKSLASH = "＼"

IDENT_EXTRA = {FULLWIDTH_UNDERSCORE}

# 全角 ASCII 字母数字交给符号表归一化，不当作标识符字符
FULLWIDTH_ASCII = set(
    "０１２３４５６７８９"
    "ＡＢＣＤＥＦＧＨＩＪＫＬＭＮＯＰＱＲＳＴＵＶＷＸＹＺ"
    "ａｂｃｄｅｆｇｈｉｊｋｌｍｎｏｐｑｒｓｔｕｖｗｘｙｚ"
)

# 字符串内部保留为中文文本 markings，其余全角 ASCII 技术字符转半角
STRING_KEEP_FULLWIDTH = set("，；：！？（）。《》、【】「」『』“”‘’、")


@dataclass
class CompileResult:
    """编译结果"""
    code: str
    warnings: List[str] = field(default_factory=list)
    stats: Dict[str, int] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return bool(self.code)


class GanCompiler:
    """甘语 -> PHP 翻译器"""

    def __init__(
        self,
        config: Optional[Dict] = None,
        map_dir: Optional[str] = None,
        warn_unknown: bool = False,
    ) -> None:
        self.warn_unknown = warn_unknown
        self.map_dir = map_dir or os.path.join(os.path.dirname(os.path.abspath(__file__)), "maps")

        self.keywords: Dict[str, str] = {}
        self.functions: Dict[str, str] = {}
        self.superglobals: Dict[str, str] = {}
        self.constants: Dict[str, str] = {}
        self.symbols: Dict[str, str] = {}

        self._load_defaults()
        if config:
            self._apply_config(config)

        self._ident_map: Dict[str, str] = {}
        self._ident_map.update(self.constants)
        self._ident_map.update(self.keywords)
        self._ident_map.update(self.functions)

        # 魔幻常量别名：全角下划线 -> 半角下划线
        for k, v in list(self.constants.items()):
            if FULLWIDTH_UNDERSCORE in k:
                self._ident_map.setdefault(k.replace(FULLWIDTH_UNDERSCORE, "_"), v)

        self._symbols_sorted: List[Tuple[str, str]] = sorted(
            ((k, v) for k, v in self.symbols.items() if not k.startswith("_")),
            key=lambda kv: len(kv[0]),
            reverse=True,
        )

        self._counts: Dict[str, int] = {}
        self._heredoc_counter = 0

    # ------------------------------------------------------------------ #
    # 配置加载
    # ------------------------------------------------------------------ #
    def _load_defaults(self) -> None:
        for name, filename in MAP_FILES.items():
            path = os.path.join(self.map_dir, filename)
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            setattr(self, name, {k: v for k, v in data.items() if not k.startswith("_")})

    def _apply_config(self, config: Dict) -> None:
        extend = config.get("extend", True)
        if not extend:
            for name in MAP_FILES:
                setattr(self, name, {})

        for name in MAP_FILES:
            extra = config.get(name, {})
            if isinstance(extra, dict):
                current = getattr(self, name)
                current.update({k: v for k, v in extra.items() if not k.startswith("_")})

    @classmethod
    def load_config_file(cls, path: str, map_dir: Optional[str] = None, warn_unknown: bool = False) -> "GanCompiler":
        with open(path, "r", encoding="utf-8-sig") as f:
            config = json.load(f)
        return cls(config=config, map_dir=map_dir, warn_unknown=warn_unknown)

    def export_config(self) -> Dict:
        """导出当前生效的全部映射，可作为自定义配置模板"""
        return {
            "extend": True,
            "_comment": "甘语映射配置。extend=true 表示在内置映射上增量覆盖；填 false 则完全以此配置为准。",
            **{name: dict(getattr(self, name)) for name in MAP_FILES},
        }

    # ------------------------------------------------------------------ #
    # 编译入口
    # ------------------------------------------------------------------ #
    def compile_file(self, path: str) -> CompileResult:
        with open(path, "r", encoding="utf-8-sig") as f:
            source = f.read()
        return self.compile(source)

    def compile(self, source: str) -> CompileResult:
        self._counts = {"keyword": 0, "function": 0, "superglobal": 0, "constant": 0, "symbol": 0, "string": 0}
        self._heredoc_counter = 0
        warnings: List[str] = []
        out: List[str] = []
        i, n = 0, len(source)

        while i < n:
            c = source[i]

            # 空白
            if c.isspace():
                j = i + 1
                while j < n and source[j].isspace():
                    j += 1
                out.append(source[i:j])
                i = j
                continue

            # 注释
            comment = self._scan_comment(source, i)
            if comment is not None:
                text, j = comment
                out.append(text)
                i = j
                continue

            # 字符串（含中文引号）
            if c in STRING_QUOTES:
                text, j = self._scan_string(source, i)
                out.append(text)
                self._counts["string"] += 1
                i = j
                continue

            # heredoc / nowdoc
            heredoc = self._scan_heredoc(source, i)
            if heredoc is not None:
                text, j = heredoc
                out.append(text)
                i = j
                continue

            # 变量（$ 或 ＄ 开头）
            if c in ("$", FULLWIDTH_DOLLAR):
                j = i + 1
                while j < n and self._is_ident_char(source[j]):
                    j += 1
                raw = source[i + 1:j].replace(FULLWIDTH_UNDERSCORE, "_")
                token = "$" + raw
                mapped = self.superglobals.get(token)
                if mapped is not None:
                    out.append(mapped)
                    self._counts["superglobal"] += 1
                else:
                    out.append(token)
                i = j
                continue

            # 标识符
            if self._is_ident_start(c):
                j = i + 1
                while j < n and self._is_ident_char(source[j]):
                    j += 1
                token = source[i:j]
                mapped = self._ident_map.get(token)
                if mapped is not None:
                    out.append(mapped)
                    if token in self.keywords:
                        self._counts["keyword"] += 1
                    elif token in self.functions:
                        self._counts["function"] += 1
                    elif token in self.constants or token.replace(FULLWIDTH_UNDERSCORE, "_") in self._ident_map:
                        self._counts["constant"] += 1
                else:
                    out.append(self._normalize_identifier(token))
                    if self.warn_unknown and any("\u4e00" <= ch <= "\u9fff" for ch in token):
                        # 只提示看起来像函数调用的未知中文标识符
                        k = j
                        while k < n and source[k].isspace():
                            k += 1
                        if k < n and source[k] in ("(", "（"):
                            warnings.append(f"未识别的中文函数或调用：{token}（可在自定义配置中补充映射）")
                i = j
                continue

            # 符号（最长匹配优先）
            matched = False
            for key, value in self._symbols_sorted:
                if source.startswith(key, i):
                    out.append(value)
                    self._counts["symbol"] += 1
                    i += len(key)
                    matched = True
                    break
            if matched:
                continue

            # 未知字符原样保留
            out.append(c)
            i += 1

        body = "".join(out)
        code = self._ensure_php_tag(body)

        # 去重警告
        seen = set()
        unique_warnings = []
        for w in warnings:
            if w not in seen:
                seen.add(w)
                unique_warnings.append(w)

        return CompileResult(code=code, warnings=unique_warnings, stats=dict(self._counts))

    # ------------------------------------------------------------------ #
    # 词法辅助
    # ------------------------------------------------------------------ #
    @staticmethod
    def _is_ident_start(c: str) -> bool:
        if c in FULLWIDTH_ASCII:
            return False
        return c.isalpha() or c == "_" or c in IDENT_EXTRA

    @staticmethod
    def _is_ident_char(c: str) -> bool:
        if c in FULLWIDTH_ASCII:
            return False
        return c.isalnum() or c == "_" or c in IDENT_EXTRA

    @staticmethod
    def _normalize_identifier(token: str) -> str:
        """未知标识符里的全角字母/数字/下划线归一化，中文原样保留"""
        if not any(ch in FULLWIDTH_ASCII or ch == FULLWIDTH_UNDERSCORE for ch in token):
            return token
        buf = []
        for ch in token:
            if ch in FULLWIDTH_ASCII:
                buf.append(chr(ord(ch) - 0xFEE0))
            elif ch == FULLWIDTH_UNDERSCORE:
                buf.append("_")
            else:
                buf.append(ch)
        return "".join(buf)

    @staticmethod
    def _normalize_string_char(ch: str) -> str:
        """字符串内的全角 ASCII 技术字符转半角，中文标点与汉字保留"""
        o = ord(ch)
        if 0xFF01 <= o <= 0xFF5E and ch not in STRING_KEEP_FULLWIDTH:
            return chr(o - 0xFEE0)
        return ch

    def _scan_comment(self, source: str, i: int) -> Optional[Tuple[str, int]]:
        n = len(source)
        two = source[i:i + 2]
        c = source[i]

        if two in ("//", "／／") or c in ("#", "＃"):
            j = source.find("\n", i)
            if j == -1:
                j = n
            marker_len = 2 if two in ("//", "／／") else 1
            marker = "//" if marker_len == 2 else "#"
            # 注释起始符归一化为 ASCII，注释内容保持原样
            return marker + source[i + marker_len:j], j

        if two in ("/*", "／＊"):
            end_candidates = ("*/", "＊／")
            j = i + 2
            while j < n:
                for e in end_candidates:
                    if source.startswith(e, j):
                        return "/*" + source[i + 2:j] + "*/", j + len(e)
                j += 1
            return "/*" + source[i + 2:], n

        return None

    def _scan_string(self, source: str, i: int) -> Tuple[str, int]:
        n = len(source)
        quote = source[i]
        target, closers = STRING_QUOTES[quote]
        buf = [target]
        j = i + 1

        while j < n:
            ch = source[j]

            # 全角反斜杠视为转义符，统一为半角
            if ch == FULLWIDTH_BACKSLASH:
                buf.append("\\")
                j += 1
                continue

            # ASCII 引号字符串：保留原转义序列
            if quote in ("'", '"', "`") and ch == "\\":
                buf.append("\\")
                if j + 1 < n:
                    buf.append(source[j + 1])
                    j += 2
                else:
                    j += 1
                continue

            # 中文引号字符串内部若出现与目标相同的 ASCII 引号，做转义
            if quote not in ("'", '"', "`") and ch == target:
                buf.append("\\" + target)
                j += 1
                continue

            if ch in closers:
                buf.append(target)
                j += 1
                break

            buf.append(self._normalize_string_char(ch))
            j += 1

        return "".join(buf), j

    def _scan_heredoc(self, source: str, i: int) -> Optional[Tuple[str, int]]:
        """识别 <<< 或 《《《 开头的 heredoc / nowdoc，整段原样保护"""
        n = len(source)
        if not (source.startswith("《《《", i) or source.startswith("<<<", i)):
            return None

        j = i + 3
        if j < n and source[j] == "'":
            # nowdoc 的标签可带单引号
            j += 1
        label_start = j
        while j < n and self._is_ident_char(source[j]):
            j += 1
        label = source[label_start:j]
        if not label:
            return None

        # PHP 不接受中文 heredoc 标签，自动换成安全的 ASCII 标签
        php_label = label
        if any(ord(ch) > 127 for ch in label):
            php_label = f"GANHD{self._heredoc_counter}"
            self._heredoc_counter += 1

        # 更新定界部分：中文书名号 -> 半角尖括号
        prefix = source[i:i + 3].replace("《", "<").replace("》", ">")
        if j < n and source[j] == "'":
            prefix += "'"
            j += 1

        # 必须读到换行
        line_end = source.find("\n", j)
        if line_end == -1:
            return None

        head = prefix + php_label + "\n"
        k = line_end + 1
        body_start = k
        while k <= n:
            line_end_k = source.find("\n", k)
            if line_end_k == -1:
                line_end_k = n
            line = source[k:line_end_k]
            stripped = line.strip().rstrip("；;").strip()
            if stripped == label:
                break
            if line_end_k == n:
                return None
            k = line_end_k + 1

        body = source[body_start:k]
        # PHP 8 要求 heredoc 结束标签必须带分号
        tail = php_label + ";"
        newline = "\n" if line_end_k < n else ""
        return head + body + tail + newline, line_end_k + 1 if line_end_k < n else n

    @staticmethod
    def _ensure_php_tag(code: str) -> str:
        """甘语源码无需写 <?php，编译器自动补齐"""
        stripped = code.lstrip()
        if stripped.startswith("<?php"):
            return code
        return "<?php\n" + code
