#!/usr/bin/env bash
# ops-wiki 统一验证门禁 / Unified verification gate
#
# 检查项 / Checks:
#   1. 文档体系检查（scripts/check_docs.py）
#   2. 国际化一致性检查（scripts/check_i18n.py）
#   3. 自动化测试（pytest）
#   4. Python 语法编译（src / scripts / wsgi.py）
#   5. Shell 语法检查（run.sh / scripts/verify.sh）
#   6. 仓库卫生检查（禁止跟踪 .env / 数据 / 模型 / SQLite）
#   7. 本地字体检查（无 Google Fonts 引用 + 思源宋体文件存在）
#
#
# 用法 / Usage: ./scripts/verify.sh
# 退出码 / Exit code: 0 全部通过；非 0 存在失败项。
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT}" || exit 1

resolve_python() {
    local cand resolved
    if [[ -n "${PYTHON_BIN:-}" ]]; then
        cand="${PYTHON_BIN}"
        if command -v "${cand}" >/dev/null 2>&1 && "${cand}" -c 'import flask' >/dev/null 2>&1; then
            command -v "${cand}"
            return 0
        fi
    fi
    if [[ -x "${ROOT}/.venv/bin/python" ]] && "${ROOT}/.venv/bin/python" -c 'import flask' >/dev/null 2>&1; then
        echo "${ROOT}/.venv/bin/python"
        return 0
    fi
    for cand in python3 python; do
        if command -v "${cand}" >/dev/null 2>&1 && "${cand}" -c 'import flask' >/dev/null 2>&1; then
            command -v "${cand}"
            return 0
        fi
    done
    # 回退到 run.sh（自动探测 conda wiki 环境 / .venv，必要时初始化运行时）
    if [[ -x "${ROOT}/run.sh" ]]; then
        resolved="$("${ROOT}/run.sh" python -c 'import sys; print(sys.executable)' 2>/dev/null | tail -n 1)"
        if [[ -n "${resolved}" && -x "${resolved}" ]]; then
            echo "${resolved}"
            return 0
        fi
    fi
    return 1
}

PY="$(resolve_python)" || {
    echo "验证失败：找不到可用的项目 Python 解释器（请先运行 ./run.sh setup）" >&2
    exit 1
}

echo "==> ops-wiki verify"
echo "==> 项目目录: ${ROOT}"
echo "==> 解释器:   ${PY}"

failures=0
total=0

run_step() {
    local label="$1"
    shift
    total=$((total + 1))
    echo
    echo "==> [${total}] ${label}"
    if "$@"; then
        echo "    PASS: ${label}"
    else
        echo "    FAIL: ${label}"
        failures=$((failures + 1))
    fi
}

check_repo_hygiene() {
    if ! command -v git >/dev/null 2>&1 || ! git -C "${ROOT}" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
        echo "    (非 git 工作树，跳过已跟踪文件卫生检查)"
        return 0
    fi
    local forbidden
    forbidden="$(git -C "${ROOT}" ls-files \
        | grep -E '(^|/)\.env$|^(data|imgs|models|\.run)/|\.sqlite3?(-wal|-shm)?$' \
        | grep -v '^\.env\.example$' || true)"
    if [[ -n "${forbidden}" ]]; then
        echo "    发现不应提交到 Git 的文件：" >&2
        echo "${forbidden}" | sed 's/^/      /' >&2
        return 1
    fi
    return 0
}

check_local_fonts() {
    local hits fontdir f
    hits="$(grep -RInE 'fonts\.googleapis\.com|fonts\.gstatic\.com' \
        "${ROOT}/web/templates" "${ROOT}/web/static/css" "${ROOT}/web/static/js" \
        "${ROOT}/src/ops_wiki/core" 2>/dev/null || true)"
    if [[ -n "${hits}" ]]; then
        echo "    发现 Google Fonts / 外部字体域名引用：" >&2
        echo "${hits}" | sed 's/^/      /' >&2
        return 1
    fi
    fontdir="${ROOT}/web/static/vendor/fonts/source-han-serif"
    for f in NotoSerifSC-Regular.woff2 NotoSerifSC-Bold.woff2 OFL.txt; do
        if [[ ! -s "${fontdir}/${f}" ]]; then
            echo "    缺少本地字体文件: web/static/vendor/fonts/source-han-serif/${f}" >&2
            return 1
        fi
    done
    return 0
}

run_step "文档体系检查 (check_docs.py)" \
    "${PY}" "${ROOT}/scripts/check_docs.py"
run_step "国际化检查 (check_i18n.py)" \
    "${PY}" "${ROOT}/scripts/check_i18n.py"
run_step "自动化测试 (pytest)" \
    "${PY}" -m pytest
run_step "Python 语法编译 (src / scripts / wsgi.py)" \
    "${PY}" -m compileall -q "${ROOT}/src" "${ROOT}/scripts" "${ROOT}/wsgi.py"
if command -v bash >/dev/null 2>&1; then
    run_step "Shell 语法检查 (run.sh / verify.sh)" \
        bash -n "${ROOT}/run.sh" "${ROOT}/scripts/verify.sh"
fi
run_step "仓库卫生检查 (禁止跟踪 .env / 数据 / 模型 / SQLite)" \
    check_repo_hygiene
run_step "本地字体检查 (无 Google Fonts 引用 + 思源宋体就绪)" \
    check_local_fonts

echo
if [[ "${failures}" -gt 0 ]]; then
    echo "验证失败：${failures}/${total} 项未通过"
    exit 1
fi
echo "验证通过：${total}/${total} 项全部通过"
exit 0
