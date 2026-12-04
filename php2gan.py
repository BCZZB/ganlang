# -*- coding: utf-8 -*-
"""
反向翻译引擎：PHP -> 甘语 (PhpToGanCompiler)

把已有的 PHP 项目翻译成全中文的甘语源码，之后可以用甘语继续编辑，
再用 gan build 翻译回 PHP 运行。

设计要点：
  - 反向映射从现有 JSON 映射表自动生成，单例冲突时取「规范的」甘语写法
  - 字符串、注释、heredoc 内容原样保护
  - 英文变量名、自定义函数名、类名保留原样（避免猜测语义）
  - $this / $_GET 等超全局变量汉化
  - 移除 <?php / ?> 标签（甘语不需要）

对外 API：
  PhpToGanCompiler()
  compiler.compile(source)       -> ReverseResult
  compiler.compile_file(path)    -> ReverseResult
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from gan_compiler import MAP_FILES

FULLWIDTH_DOLLAR = "＄"

# 冲突时的人工偏好：php 写法 -> 规范甘语写法
REVERSE_PREFER: Dict[str, str] = {
    ",": "，", ";": "；", ":": "：", "(": "（", ")": "）",
    "{": "｛", "}": "｝", "[": "［", "]": "］",
    "<": "＜", ">": "＞", "=": "＝", "+": "＋", "-": "－",
    "*": "＊", "/": "／", "!": "！", "?": "？", ".": "．",
    "%": "％", "&": "＆", "|": "｜", "^": "＾", "~": "～",
    "@": "＠", "#": "＃", "\\": "＼",
    "->": "－＞", "=>": "＝＞", "::": "：：", "?->": "？－＞",
    "==": "＝＝", "===": "＝＝＝", "!=": "！＝", "!==": "！＝＝",
    ">=": "＞＝", "<=": "＜＝", "<<": "＜＜", ">>": "＞＞",
    "++": "＋＋", "--": "－－", "+=": "＋＝", "-=": "－＝",
    "*=": "＊＝", "/=": "／＝", ".=": "．＝", "?=": "？＝",
    "??": "？？", "??=": "？？＝", "&&": "＆＆", "||": "｜｜",
    "**": "＊＊", "**=": "＊＊＝", "<<<": "《《《",
    "<=>": "太空船", "...": "展开",
}

# 这些符号不反向成全角：变量/标识符扫描已处理，或保留半角可读性更好
REVERSE_SKIP_SYMBOLS = {"$", "_", "0", "1", "2", "3", "4", "5", "6", "7", "8", "9"}


@dataclass
class ReverseResult:
    code: str
    warnings: List[str] = field(default_factory=list)
    stats: Dict[str, int] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return bool(self.code)


class PhpToGanCompiler:
    """PHP -> 甘语 反向翻译器"""

    def __init__(self, map_dir: Optional[str] = None, config: Optional[Dict] = None) -> None:
        self.map_dir = map_dir or os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "maps"
        )
        self._forward_maps: Dict[str, Dict[str, str]] = {}
        self._load_maps()
        if config:
            self._apply_config(config)
        self._build_reverse_maps()
        self._counts: Dict[str, int] = {}
        self._heredoc_counter = 0

    # ------------------------------------------------------------------ #
    # 映射构建
    # ------------------------------------------------------------------ #
    def _load_maps(self) -> None:
        for name, filename in MAP_FILES.items():
            with open(os.path.join(self.map_dir, filename), "r", encoding="utf-8") as f:
                data = json.load(f)
            self._forward_maps[name] = {
                k: v for k, v in data.items() if not k.startswith("_")
            }

    def _apply_config(self, config: Dict) -> None:
        if config.get("extend", True):
            for name in MAP_FILES:
                extra = config.get(name, {})
                if isinstance(extra, dict):
                    self._forward_maps[name].update(extra)
        else:
            for name in MAP_FILES:
                if isinstance(config.get(name), dict):
                    self._forward_maps[name] = dict(config[name])

    @staticmethod
    def _invert(mapping: Dict[str, str], prefer: Optional[Dict[str, str]] = None) -> Dict[str, str]:
        prefer = prefer or {}
        inv: Dict[str, str] = {}
        for gan, php in mapping.items():
            if php in prefer:
                inv[php] = prefer[php]
                continue
            if php not in inv or len(gan) < len(inv[php]):
                inv[php] = gan
        return inv

    def _build_reverse_maps(self) -> None:
        m = self._forward_maps
        self.kw = self._invert(m["keywords"])
        self.fn = self._invert(m["functions"])
        self.sg = self._invert(m["superglobals"])
        self.ct = self._invert(m["constants"])
        self.sym = self._invert(m["symbols"], REVERSE_PREFER)

        # keywords 里纯符号的项（如 ...、=>）补进符号表
        for gan, php in m["keywords"].items():
            if php not in self.sym and all(not c.isalnum() for c in php):
                self.sym[php] = gan

        for skip in REVERSE_SKIP_SYMBOLS:
            self.sym.pop(skip, None)

        # 词表：关键字 / 内置函数 / 魔幻常量，按 php 写法长度降序
        self._word_map: Dict[str, str] = {}
        self._word_map.update(self.ct)
        self._word_map.update(self.kw)
        self._word_map.update(self.fn)
        # 纯符号型关键字（=>、==、... 等）交给符号表统一处理，
        # 否则边界判定会让同一符号出现两种甘语写法
        self._word_map = {
            php: gan for php, gan in self._word_map.items()
            if any(c.isalnum() for c in php)
        }
        self._words_sorted = sorted(
            self._word_map.items(), key=lambda kv: len(kv[0]), reverse=True
        )
        self._symbols_sorted = sorted(
            self.sym.items(), key=lambda kv: len(kv[0]), reverse=True
        )

    # ------------------------------------------------------------------ #
    # 编译入口
    # ------------------------------------------------------------------ #
    @classmethod
    def load_config_file(cls, path: str, map_dir: Optional[str] = None) -> "PhpToGanCompiler":
        with open(path, "r", encoding="utf-8-sig") as f:
            config = json.load(f)
        return cls(config=config, map_dir=map_dir)

    def compile_file(self, path: str) -> ReverseResult:
        with open(path, "r", encoding="utf-8-sig") as f:
            source = f.read()
        return self.compile(source)

    def compile(self, source: str) -> ReverseResult:
        self._counts = {"keyword": 0, "function": 0, "superglobal": 0, "constant": 0, "symbol": 0, "string": 0}
        self._heredoc_counter = 0
        out: List[str] = []
        warnings: List[str] = []
        i, n = 0, len(source)

        while i < n:
            # PHP 开闭标签：甘语不需要
            if source.startswith("<?php", i):
                i += 5
                continue
            if source.startswith("<?=", i):
                i += 3
                continue
            if source.startswith("?>", i):
                i += 2
                continue

            c = source[i]

            if c.isspace():
                j = i + 1
                while j < n and source[j].isspace():
                    j += 1
                out.append(source[i:j])
                i = j
                continue

            comment = self._scan_comment(source, i)
            if comment is not None:
                text, j = comment
                out.append(text)
                i = j
                continue

            if c in ("'", '"', "`"):
                text, j = self._scan_string(source, i)
                out.append(text)
                self._counts["string"] += 1
                i = j
                continue

            if source.startswith("<<<", i):
                heredoc = self._scan_heredoc(source, i)
                if heredoc is not None:
                    text, j = heredoc
                    out.append(text)
                    i = j
                    continue

            # 变量：$xxx -> ＄xxx；超全局变量 / $this 汉化
            if c == "$":
                j = i + 1
                while j < n and (source[j].isalnum() or source[j] == "_"):
                    j += 1
                token = source[i:j]
                mapped = self.sg.get(token)
                if mapped is not None:
                    out.append(FULLWIDTH_DOLLAR + mapped[1:])
                    self._counts["superglobal"] += 1
                elif token == "$this":
                    out.append(FULLWIDTH_DOLLAR + "这个")
                    self._counts["superglobal"] += 1
                else:
                    out.append(FULLWIDTH_DOLLAR + token[1:])
                i = j
                continue

            # 数字整体保留，不转全角（保证浮点、十六进制等语义）
            if c.isdigit():
                j = i + 1
                while j < n and (source[j].isalnum() or source[j] in "._xX"):
                    j += 1
                out.append(source[i:j])
                i = j
                continue

            # 词法项（关键字 / 内置函数 / 魔幻常量），按 php 写法最长匹配
            matched = False
            for php, gan in self._words_sorted:
                if source.startswith(php, i) and self._boundary(source, i + len(php)):
                    out.append(gan)
                    if php in self.kw:
                        self._counts["keyword"] += 1
                    elif php in self.fn:
                        self._counts["function"] += 1
                    elif php in self.ct:
                        self._counts["constant"] += 1
                    i += len(php)
                    matched = True
                    break
            if matched:
                continue

            # 普通标识符（自定义函数名 / 类名 / 变量名）原样保留
            if self._is_ident_start(c):
                j = i + 1
                while j < n and self._is_ident_char(source[j]):
                    j += 1
                out.append(source[i:j])
                i = j
                continue

            # 符号，最长匹配优先
            for php, gan in self._symbols_sorted:
                if source.startswith(php, i):
                    out.append(gan)
                    self._counts["symbol"] += 1
                    i += len(php)
                    matched = True
                    break
            if matched:
                continue

            out.append(c)
            i += 1

        # 去掉开头可能出现的空行
        code = "".join(out).lstrip("\n")
        return ReverseResult(code=code, warnings=warnings, stats=dict(self._counts))

    # ------------------------------------------------------------------ #
    # 词法辅助
    # ------------------------------------------------------------------ #
    @staticmethod
    def _is_ident_start(c: str) -> bool:
        return c.isalpha() or c == "_" or ord(c) > 127

    @staticmethod
    def _is_ident_char(c: str) -> bool:
        return c.isalnum() or c == "_" or ord(c) > 127

    def _boundary(self, source: str, pos: int) -> bool:
        return pos >= len(source) or not self._is_ident_char(source[pos])

    def _scan_comment(self, source: str, i: int) -> Optional[Tuple[str, int]]:
        n = len(source)
        two = source[i:i + 2]

        if two == "//":
            j = source.find("\n", i)
            if j == -1:
                j = n
            return "／／" + source[i + 2:j], j
        if source[i] == "#":
            j = source.find("\n", i)
            if j == -1:
                j = n
            return "＃" + source[i + 1:j], j
        if two == "/*":
            end = source.find("*/", i + 2)
            if end == -1:
                return "／＊" + source[i + 2:], n
            return "／＊" + source[i + 2:end] + "＊／", end + 2
        return None

    @staticmethod
    def _scan_string(source: str, i: int) -> Tuple[str, int]:
        n = len(source)
        quote = source[i]
        buf = [quote]
        j = i + 1
        while j < n:
            ch = source[j]
            if ch == "\\":
                buf.append(ch)
                if j + 1 < n:
                    buf.append(source[j + 1])
                    j += 2
                else:
                    j += 1
                continue
            buf.append(ch)
            j += 1
            if ch == quote:
                break
        return "".join(buf), j

    def _scan_heredoc(self, source: str, i: int) -> Optional[Tuple[str, int]]:
        n = len(source)
        j = i + 3
        nowdoc = False
        if j < n and source[j] == "'":
            nowdoc = True
            j += 1
        label_start = j
        while j < n and (source[j].isalnum() or source[j] == "_"):
            j += 1
        label = source[label_start:j]
        if not label:
            return None
        if nowdoc and j < n and source[j] == "'":
            j += 1

        line_end = source.find("\n", j)
        if line_end == -1:
            return None

        head = "《《《" + ("'" if nowdoc else "") + label + "\n"
        k = line_end + 1
        body_start = k
        while k <= n:
            line_end_k = source.find("\n", k)
            if line_end_k == -1:
                line_end_k = n
            line = source[k:line_end_k]
            stripped = line.strip().rstrip(";").strip()
            if stripped == label:
                break
            if line_end_k == n:
                return None
            k = line_end_k + 1

        body = source[body_start:k]
        tail = label + "；"
        newline = "\n" if line_end_k < n else ""
        return head + body + tail + newline, line_end_k + 1 if line_end_k < n else n
