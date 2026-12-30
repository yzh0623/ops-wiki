#!/usr/bin/env python3
'''
文档体系一致性检查 / Documentation consistency check:

    1. 必需文档（AGENTS / README / 宪法 / 架构 / specs / templates / PR 模板）存在且非空
       Required documents (AGENTS / README / constitution / architecture / specs /
       templates / PR template) exist and are non-trivial
    2. Markdown 相对链接可解析（忽略代码块、行内代码、锚点与外部链接）
       Markdown relative links resolve (ignoring code, inline code, anchors, URLs)
    3. 宪法包含版本号与必需条款（红线 / 质量门禁 / 治理）
       Constitution carries a semantic version and required clauses
    4. docs/adr/NNNN-*.md 命名规范、编号唯一、必需章节齐全
       ADRs follow NNNN naming, unique numbers and required sections
    5. templates/ 模板包含必需章节
       Templates contain required section markers
    6. specs/ 下特性目录包含 spec / plan / tasks 三件套与验收内容
       Feature folders under specs/ contain spec, plan and tasks
    7. 文档 / API 示例中不含真实 API Key 或明文 SECRET_KEY
       No real API key or plaintext SECRET_KEY in docs or API examples
    8. web/static/api-docs.json 是合法 JSON 且只登记只读方法
       web/static/api-docs.json is valid JSON and only registers read-only methods
    9. AGENTS.md 引用宪法 / 架构 / specs / templates / observations / .codebuddy 规则
       AGENTS.md references constitution / architecture / specs / templates /
       observations / .codebuddy rules
   10. docs/observations.csv 表头、列数、严重级别、状态等取值合法
       docs/observations.csv header, column count and enum values are valid
   11. .codebuddy/rules/ 模块规则存在
       Module rules under .codebuddy/rules/ exist
    12. 宪法包含 §13（事实 / 外部依赖 / 审批矩阵）与 §14（Vibe Coding 纪律 / 问题观察）
       Constitution contains §13 and §14 governance clauses
   13. pytest 配置与 tests/ 自动化测试目录存在
       pytest config and tests/ automation suite exist

用法 / Usage: python scripts/check_docs.py
'''
from __future__ import annotations

import csv
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent.parent

errors: list[str] = []
stats = {'markdown': 0, 'links': 0, 'adrs': 0, 'specs': 0, 'observations': 0, 'tests': 0}

# 必需文件及最小字符数（非空 + 防止占位文件）/ required files and minimum size
REQUIRED_FILES = {
    'AGENTS.md': 800,
    'README.md': 500,
    'README.en.md': 500,
    'docs/constitution.md': 2000,
    'docs/architecture.md': 1000,
    'specs/README.md': 300,
    'templates/spec-template.md': 300,
    'templates/plan-template.md': 300,
    'templates/tasks-template.md': 200,
    'templates/adr-template.md': 200,
    'scripts/verify.sh': 100,
    '.github/pull_request_template.md': 100,
    'docs/observations.csv': 50,
    '.codebuddy/rules/README.md': 100,
    'pytest.ini': 30,
    'tests/conftest.py': 300,
}

CONSTITUTION_MARKERS = [
    '# ops-wiki 项目宪法',
    '**版本**：',
    '## 10. 红线清单',
    '## 11. 质量门禁与回归矩阵',
    '## 12. 修订与治理',
    '## 13. 项目事实、外部依赖与审批矩阵',
    '## 14. Vibe Coding 工作纪律与问题观察',
    '### 13.5 需要人工批准的动作',
    '### 14.2 规则晋升标准与落位',
    'docs/observations.csv',
    '架构提案',
    '只读 API',
    '文档保护',
    'Vditor',
    'Ink & Paper',
]

AGENTS_MARKERS = [
    'docs/constitution.md',
    'docs/architecture.md',
    'specs/README.md',
    'templates/',
    'scripts/verify.sh',
    'docs/observations.csv',
    '.codebuddy/rules',
    '审批',
]

ARCHITECTURE_MARKERS = [
    '**证据约定**',
    '### 2.1 本地存储与外部依赖',
    '### 2.2 运行平台、部署与预算事实',
    '### 3.1 项目扫描清单',
    '自动化测试现状',
]

OBS_HEADER = [
    'id', 'first_seen', 'task_id', 'fingerprint', 'severity',
    'occurrences', 'evidence', 'status', 'handled_by', 'rule_target',
]
OBS_SEVERITIES = {'P0', 'P1', 'P2', 'P3'}
OBS_STATUSES = {'open', 'suggested', 'promoted', 'closed'}
OBS_HANDLED_BY = {'agent', 'human', 'owner', 'unassigned'}
OBS_RULE_TARGETS = {
    'test', 'linter', 'hook', 'settings', 'sandbox', 'iam',
    'module-rule', 'skill', 'agents', 'constitution', 'none',
}

TEMPLATE_SECTIONS = {
    'templates/spec-template.md': ['## 1. 背景与问题', '## 6. 验收标准'],
    'templates/plan-template.md': ['## 1. 宪法合规检查', '## 5. 测试与回归计划'],
    'templates/tasks-template.md': ['## 阶段'],
    'templates/adr-template.md': ['## 背景', '## 决策', '## 后果'],
}

ADR_SECTIONS = ['## 背景', '## 决策', '## 后果', '## 约束与合规']

LINK_RE = re.compile(r'!?\[[^\]]*\]\(([^)\s]+)(?:\s+["\'][^"\']*["\'])?\)')
HTML_COMMENT_RE = re.compile(r'<!--.*?-->', re.S)
INLINE_CODE_RE = re.compile(r'`[^`\n]*`')
FENCE_RE = re.compile(r'^\s*(`{3,}|~{3,})')
ADR_NAME_RE = re.compile(r'^(\d{4})-([a-z0-9]+(?:-[a-z0-9]+)*)\.md$')

# 真实 Key：owk_ + token_urlsafe(32) 约 43 字符；占位值 owk_your_key_here 远短于此
# Real keys are ~43 chars after "owk_"; placeholder owk_your_key_here is much shorter
REAL_KEY_RE = re.compile(r'owk_[A-Za-z0-9_-]{24,}')
PLAINTEXT_SECRET_RE = re.compile(
    r'OPS_WIKI_SECRET_KEY\s*=\s*["\']?([A-Za-z0-9+/=_-]{24,})'
)


def read_text(path: Path) -> str:
    return path.read_text(encoding='utf-8', errors='replace')


def rel(path: Path) -> str:
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def iter_markdown_files() -> list[Path]:
    files: list[Path] = []
    seen: set[Path] = set()
    explicit = [
        ROOT / 'AGENTS.md',
        ROOT / 'README.md',
        ROOT / 'README.en.md',
        ROOT / '.github' / 'pull_request_template.md',
    ]
    for path in explicit:
        if path.is_file() and path not in seen:
            seen.add(path)
            files.append(path)
    for folder in ('docs', 'specs', 'templates', '.agents', '.codebuddy'):
        base = ROOT / folder
        if not base.is_dir():
            continue
        for path in sorted(base.rglob('*.md')):
            if path not in seen:
                seen.add(path)
                files.append(path)
    return files


def check_required_files() -> None:
    for name, min_chars in REQUIRED_FILES.items():
        path = ROOT / name
        if not path.is_file():
            errors.append(f'缺少必需文件: {name}')
            continue
        text = read_text(path).strip()
        if len(text) < min_chars:
            errors.append(
                f'{name} 内容过短（{len(text)} 字符，至少需要 {min_chars}）')


def check_readme_refs() -> None:
    for name in ('README.md', 'README.en.md'):
        path = ROOT / name
        if not path.is_file():
            continue
        text = read_text(path)
        for ref in ('docs/constitution.md', 'docs/architecture.md',
                    'docs/adr', 'specs/', 'templates/',
                    'docs/observations.csv', '.codebuddy/rules'):
            if ref not in text:
                errors.append(f'{name} 缺少文档体系引用: {ref}')


def check_agents() -> None:
    path = ROOT / 'AGENTS.md'
    if not path.is_file():
        return
    text = read_text(path)
    for marker in AGENTS_MARKERS:
        if marker not in text:
            errors.append(f'AGENTS.md 缺少必需引用 / 规则: {marker}')


def check_observations_csv() -> None:
    path = ROOT / 'docs' / 'observations.csv'
    if not path.is_file():
        return
    try:
        with path.open(encoding='utf-8', newline='') as handle:
            rows = list(csv.reader(handle))
    except OSError as exc:
        errors.append(f'docs/observations.csv 无法读取: {exc}')
        return
    if not rows:
        errors.append('docs/observations.csv 为空（至少需要表头）')
        return
    header = [cell.strip() for cell in rows[0]]
    if header != OBS_HEADER:
        errors.append(
            'docs/observations.csv 表头必须为: ' + ','.join(OBS_HEADER))
        return
    data_rows = 0
    date_re = re.compile(r'^\d{4}-\d{2}-\d{2}$')
    for lineno, row in enumerate(rows[1:], start=2):
        if not any(cell.strip() for cell in row):
            continue
        data_rows += 1
        if len(row) != len(OBS_HEADER):
            errors.append(
                f'docs/observations.csv:{lineno} 列数应为 {len(OBS_HEADER)}，实际 {len(row)}')
            continue
        (obs_id, first_seen, task_id, fingerprint, severity,
         occurrences, evidence, status, handled_by, rule_target) = [
            cell.strip() for cell in row]
        if not re.match(r'^OBS-\d{3,}$', obs_id):
            errors.append(f'docs/observations.csv:{lineno} id 必须形如 OBS-NNN')
        if not date_re.match(first_seen):
            errors.append(f'docs/observations.csv:{lineno} first_seen 必须为 YYYY-MM-DD')
        if not re.match(r'^TASK-\d+$', task_id):
            errors.append(f'docs/observations.csv:{lineno} task_id 必须形如 TASK-NNN')
        if not fingerprint or any(ch.isspace() for ch in fingerprint):
            errors.append(f'docs/observations.csv:{lineno} fingerprint 必须为无空格短 slug')
        if severity not in OBS_SEVERITIES:
            errors.append(
                f'docs/observations.csv:{lineno} severity 必须为 P0/P1/P2/P3')
        if not occurrences.isdigit() or int(occurrences) < 1:
            errors.append(f'docs/observations.csv:{lineno} occurrences 必须为正整数')
        if not evidence:
            errors.append(f'docs/observations.csv:{lineno} evidence 不能为空')
        if status not in OBS_STATUSES:
            errors.append(
                f'docs/observations.csv:{lineno} status 必须为 open/suggested/promoted/closed')
        if handled_by not in OBS_HANDLED_BY:
            errors.append(
                f'docs/observations.csv:{lineno} handled_by 必须为 agent/human/owner/unassigned')
        if rule_target not in OBS_RULE_TARGETS:
            errors.append(
                f'docs/observations.csv:{lineno} rule_target 取值不在允许集合')
    stats['observations'] = data_rows


def check_tests() -> None:
    config_path = ROOT / 'pytest.ini'
    if config_path.is_file():
        text = read_text(config_path)
        if 'testpaths' not in text or 'pythonpath' not in text:
            errors.append('pytest.ini 缺少 testpaths / pythonpath 配置')
    tests_dir = ROOT / 'tests'
    if not tests_dir.is_dir():
        errors.append('缺少目录: tests')
        return
    test_files = sorted(tests_dir.glob('test_*.py'))
    stats['tests'] = len(test_files)
    if not test_files:
        errors.append('tests/ 至少需要 1 个 test_*.py 自动化测试')


def check_codebuddy_rules() -> None:
    rules_dir = ROOT / '.codebuddy' / 'rules'
    if not rules_dir.is_dir():
        errors.append('缺少目录: .codebuddy/rules')
        return
    rule_files = [
        path for path in rules_dir.glob('*.md')
        if path.name != 'README.md'
    ]
    if not rule_files:
        errors.append('.codebuddy/rules 至少需要 1 个模块规则文件')


def check_constitution() -> None:
    path = ROOT / 'docs' / 'constitution.md'
    if not path.is_file():
        return
    text = read_text(path)
    for marker in CONSTITUTION_MARKERS:
        if marker not in text:
            errors.append(f'docs/constitution.md 缺少必需内容: {marker}')
    if not re.search(r'\*\*版本\*\*：\d+\.\d+\.\d+', text):
        errors.append('docs/constitution.md 缺少语义化版本（**版本**：X.Y.Z）')


def check_architecture() -> None:
    path = ROOT / 'docs' / 'architecture.md'
    if not path.is_file():
        return
    text = read_text(path)
    for marker in ARCHITECTURE_MARKERS:
        if marker not in text:
            errors.append(f'docs/architecture.md 缺少必需内容: {marker}')


def check_adrs() -> None:
    adr_dir = ROOT / 'docs' / 'adr'
    if not adr_dir.is_dir():
        errors.append('缺少目录: docs/adr')
        return
    adr_files = sorted(p for p in adr_dir.iterdir()
                       if p.is_file() and p.suffix == '.md' and p.name != 'README.md')
    stats['adrs'] = len(adr_files)
    if not adr_files:
        errors.append('docs/adr 至少需要 1 篇 ADR')
        return
    numbers: dict[str, str] = {}
    for path in adr_files:
        match = ADR_NAME_RE.match(path.name)
        if not match:
            errors.append(f'{rel(path)}: 文件名必须为 NNNN-kebab-case.md')
            continue
        number = match.group(1)
        if number in numbers:
            errors.append(f'{rel(path)}: ADR 编号 {number} 与 {numbers[number]} 冲突')
        numbers[number] = path.name

        text = read_text(path)
        title_re = re.compile(rf'^#\s+{re.escape(number)}\.\s+\S', re.M)
        if not title_re.search(text):
            errors.append(f'{rel(path)}: 标题必须形如 "# {number}. <标题>"')
        for section in ADR_SECTIONS:
            if section not in text:
                errors.append(f'{rel(path)}: 缺少必需章节 {section}')
        if '**状态**' not in text:
            errors.append(f'{rel(path)}: 缺少 **状态** 字段')


def check_templates() -> None:
    for name, markers in TEMPLATE_SECTIONS.items():
        path = ROOT / name
        if not path.is_file():
            continue
        text = read_text(path)
        for marker in markers:
            if marker not in text:
                errors.append(f'{name} 缺少必需章节: {marker}')


def check_specs() -> None:
    specs_dir = ROOT / 'specs'
    if not specs_dir.is_dir():
        errors.append('缺少目录: specs')
        return
    for item in sorted(specs_dir.iterdir()):
        if not item.is_dir() or item.name.startswith('.'):
            continue
        stats['specs'] += 1
        for name in ('spec.md', 'plan.md', 'tasks.md'):
            if not (item / name).is_file():
                errors.append(f'{rel(item)}: 缺少 {name}')
        spec = item / 'spec.md'
        if spec.is_file():
            text = read_text(spec)
            if not re.search(r'^#\s+\S', text, re.M):
                errors.append(f'{rel(spec)}: 缺少一级标题')
            if '验收' not in text:
                errors.append(f'{rel(spec)}: 缺少验收标准内容')


def strip_code(text: str) -> str:
    '''去掉围栏代码块、HTML 注释与行内代码，避免误报链接。
    Strip fenced code blocks, HTML comments and inline code to avoid false link hits.'''
    lines: list[str] = []
    fence_marker: str | None = None
    for line in text.splitlines():
        match = FENCE_RE.match(line)
        if match:
            marker = match.group(1)[0]
            if fence_marker is None:
                fence_marker = marker
            elif fence_marker == marker:
                fence_marker = None
            lines.append('')
            continue
        lines.append('' if fence_marker else line)
    cleaned = '\n'.join(lines)
    cleaned = HTML_COMMENT_RE.sub('', cleaned)
    return INLINE_CODE_RE.sub('', cleaned)


def check_links() -> None:
    files = iter_markdown_files()
    stats['markdown'] = len(files)
    for path in files:
        text = strip_code(read_text(path))
        for match in LINK_RE.finditer(text):
            target = match.group(1).strip()
            if not target:
                continue
            lower = target.lower()
            if lower.startswith(('#', 'http://', 'https://', 'mailto:',
                                 'tel:', 'data:', 'javascript:')):
                continue
            # 模板占位符（<...> / {...} / *）跳过
            if any(ch in target for ch in '<>{}*'):
                continue
            stats['links'] += 1
            path_part = unquote(target.split('#', 1)[0].split('?', 1)[0])
            if not path_part:
                continue
            if path_part.startswith('/'):
                candidate = ROOT / path_part.lstrip('/')
            else:
                candidate = path.parent / path_part
            try:
                candidate = candidate.resolve()
            except OSError:
                errors.append(f'{rel(path)}: 无法解析链接 {target}')
                continue
            if not candidate.exists():
                errors.append(f'{rel(path)}: 断链 {target}')


def check_secrets() -> None:
    targets = iter_markdown_files()
    for name in ('web/static/api-docs.json', '.env.example', 'docs/observations.csv'):
        path = ROOT / name
        if path.is_file():
            targets.append(path)
    for path in targets:
        text = read_text(path)
        if REAL_KEY_RE.search(text):
            errors.append(f'{rel(path)}: 疑似包含真实 API Key（owk_ 长串）')
        if PLAINTEXT_SECRET_RE.search(text):
            errors.append(f'{rel(path)}: 疑似包含明文 OPS_WIKI_SECRET_KEY')


def check_api_docs() -> None:
    path = ROOT / 'web' / 'static' / 'api-docs.json'
    if not path.is_file():
        errors.append('缺少 web/static/api-docs.json')
        return
    try:
        data = json.loads(read_text(path))
    except json.JSONDecodeError as exc:
        errors.append(f'web/static/api-docs.json 不是合法 JSON: {exc}')
        return
    if not isinstance(data, dict) or 'groups' not in data:
        errors.append('web/static/api-docs.json 缺少 groups 字段')
        return

    def walk(node) -> None:
        if isinstance(node, dict):
            method = node.get('method')
            if isinstance(method, str) and method.strip():
                if method.strip().upper() not in ('GET', 'HEAD', 'OPTIONS'):
                    errors.append(
                        f'web/static/api-docs.json 登记了非只读方法: {method}')
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(data)


def main() -> int:
    check_required_files()
    check_readme_refs()
    check_agents()
    check_constitution()
    check_architecture()
    check_adrs()
    check_templates()
    check_specs()
    check_observations_csv()
    check_codebuddy_rules()
    check_tests()
    check_links()
    check_secrets()
    check_api_docs()

    if errors:
        print(f'文档检查失败，共 {len(errors)} 项问题：')
        for item in errors:
            print(f'  - {item}')
        return 1

    print(
        '文档检查通过：'
        f'Markdown {stats["markdown"]} 个 / 相对链接 {stats["links"]} 条 / '
        f'ADR {stats["adrs"]} 篇 / 特性规格目录 {stats["specs"]} 个 / '
        f'观察记录 {stats["observations"]} 条 / 自动化测试文件 {stats["tests"]} 个 / '
        '宪法 §13–§14 与 AGENTS 短规则完整 / .codebuddy 模块规则存在 / '
        'observations.csv 合法 / api-docs.json 仅登记只读方法'
    )
    return 0


if __name__ == '__main__':
    sys.exit(main())
