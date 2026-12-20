#!/usr/bin/env bash
#
# ops-wiki 一键运维脚本 / one-shot ops script
# 用法 / Usage:
#   ./run.sh start    启动（首次自动生成 .env、安装依赖）/ start (bootstraps .env + deps)
#   ./run.sh stop     停止服务 / stop the app
#   ./run.sh restart  重启 / restart
#   ./run.sh status   查看状态、端口与日志 / show status, port and logs
#   ./run.sh setup    只做初始化（.env + 运行环境）/ initialise only (.env + runtime)
#   ./run.sh model    下载语义检索模型 / download the semantic-search model
#   ./run.sh python   用项目解释器执行脚本 / run a script with the project interpreter
#
# 所有可调项集中在项目根目录的 .env（首次运行会自动从 .env.example 生成）。
# Every tunable lives in the project-root .env (auto-created from .env.example).
#
set -euo pipefail

# ---- 路径与运行参数 / paths and runtime options ----
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# 先加载本地配置（.env 不提交 Git；可用 OPS_WIKI_ENV_FILE 覆盖），
# 这样 .env 里的 LOG_DIR / CONDA_BASE / PYTHON_BIN 才能参与默认值解析。
# Load local config first so LOG_DIR / CONDA_BASE / PYTHON_BIN from .env take effect.
ENV_FILE="${OPS_WIKI_ENV_FILE:-${PROJECT_DIR}/.env}"

load_env_file() {
    if [[ -f "${ENV_FILE}" ]]; then
        set -a
        # shellcheck disable=SC1090
        source "${ENV_FILE}"
        set +a
    fi
}

load_env_file

# 日志与状态目录默认放在项目内 .run/（已忽略 Git）；相对路径按项目根解析
# Default log/state dir lives under .run/ (git-ignored); relative paths use project root
LOG_DIR="${LOG_DIR:-.run/logs}"
if [[ "${LOG_DIR}" != /* ]]; then
    LOG_DIR="${PROJECT_DIR}/${LOG_DIR}"
fi

# 首次运行自动生成 .env 与随机 SECRET_KEY（幂等，已有密钥不改动）
# Auto-create .env and a random SECRET_KEY on first run (idempotent once set)
init_env_file() {
    local py="${BOOTSTRAP_PYTHON:-}"
    local out
    if [[ -z "${py}" ]]; then
        if command -v python3 >/dev/null 2>&1; then
            py="python3"
        elif command -v python >/dev/null 2>&1; then
            py="python"
        fi
    fi
    if [[ -z "${py}" ]] || ! command -v "${py}" >/dev/null 2>&1; then
        echo "启动失败：找不到 Python 3，请先安装 Python 3.10–3.12 / cannot find Python 3" >&2
        return 1
    fi
    if ! out=$("${py}" "${PROJECT_DIR}/scripts/init_security_env.py" \
        --env-file "${ENV_FILE}" --log-dir "${LOG_DIR}" 2>&1); then
        echo "${out}" >&2
        return 1
    fi
    if [[ "${out}" == *"Wrote"* ]]; then
        echo "${out}"
    fi
    # 重新加载刚生成的密钥与配置 / reload the freshly generated values
    load_env_file
    LOG_DIR="${LOG_DIR:-.run/logs}"
    if [[ "${LOG_DIR}" != /* ]]; then
        LOG_DIR="${PROJECT_DIR}/${LOG_DIR}"
    fi
}

mkdir -p "${LOG_DIR}"
chmod 700 "${LOG_DIR}" 2>/dev/null || true
umask 077

LOG_FILE="${LOG_DIR}/ops-wiki.log"
PID_FILE="${LOG_DIR}/ops-wiki.pid"
APP_START_FILE="${LOG_DIR}/ops-wiki.start"

# 监听地址由 .env 的 OPS_WIKI_HOST 决定（代码默认 127.0.0.1）。
# The bind address comes from OPS_WIKI_HOST (code default 127.0.0.1).
HOST="${OPS_WIKI_HOST:-127.0.0.1}"
PORT="${OPS_WIKI_PORT:-5100}"
MODE="${OPS_WIKI_MODE:-gunicorn}"

# 解释器解析：显式 PYTHON_BIN > conda 环境 > 项目内 .venv
# Interpreter resolution: explicit PYTHON_BIN > conda env > project .venv
CONDA_ENV="${CONDA_ENV:-wiki}"
PYTHON_BIN="${PYTHON_BIN:-}"
CONDA_BASE="${CONDA_BASE:-}"

detect_conda_base() {
    if [[ -n "${CONDA_BASE}" ]]; then
        return 0
    fi
    if command -v conda >/dev/null 2>&1; then
        CONDA_BASE="$(conda info --base 2>/dev/null || true)"
    fi
    if [[ -z "${CONDA_BASE}" ]]; then
        local candidate
        for candidate in "${HOME}/miniconda3" "${HOME}/anaconda3" \
            /opt/miniconda3 /opt/anaconda3 /usr/local/miniconda3 /usr/local/anaconda3; do
            if [[ -d "${candidate}/envs" ]]; then
                CONDA_BASE="${candidate}"
                break
            fi
        done
    fi
}

# conda 初始化脚本（存在时加载，供 conda activate/create 使用）
# Load conda's shell hook when available (for conda create/activate)
load_conda_hook() {
    detect_conda_base
    if [[ -n "${CONDA_BASE}" && -f "${CONDA_BASE}/etc/profile.d/conda.sh" ]]; then
        # shellcheck disable=SC1091
        source "${CONDA_BASE}/etc/profile.d/conda.sh"
    fi
}

resolve_python() {
    if [[ -n "${PYTHON_BIN}" && -x "${PYTHON_BIN}" ]]; then
        return 0
    fi
    detect_conda_base
    if [[ -n "${CONDA_BASE}" && -x "${CONDA_BASE}/envs/${CONDA_ENV}/bin/python" ]]; then
        PYTHON_BIN="${CONDA_BASE}/envs/${CONDA_ENV}/bin/python"
        return 0
    fi
    if [[ -x "${PROJECT_DIR}/.venv/bin/python" ]]; then
        PYTHON_BIN="${PROJECT_DIR}/.venv/bin/python"
        return 0
    fi
    return 1
}

python_has_deps() {
    [[ -n "${PYTHON_BIN}" && -x "${PYTHON_BIN}" ]] || return 1
    "${PYTHON_BIN}" - <<'PY' >/dev/null 2>&1
import importlib.util
import sys
modules = [
    'flask', 'flask_login', 'flask_sqlalchemy', 'cryptography',
    'sqlite_vec', 'requests', 'torch', 'transformers', 'docx', 'openpyxl',
]
missing = [name for name in modules if importlib.util.find_spec(name) is None]
sys.exit(1 if missing else 0)
PY
}

requirements_file() {
    if [[ "$(uname -s)" == "Darwin" && "$(uname -m)" == "arm64" ]]; then
        echo "${PROJECT_DIR}/requirements-mac-arm.txt"
    else
        echo "${PROJECT_DIR}/requirements.txt"
    fi
}

install_requirements() {
    local req
    req="$(requirements_file)"
    echo "正在安装依赖（${req##*/}），首次安装可能需要几分钟 / Installing dependencies ..."
    "${PYTHON_BIN}" -m pip install -r "${req}"
}

# 首次运行时准备解释器与依赖（已有可用环境则快速跳过）
# Prepare the interpreter and dependencies on first run (fast no-op when ready)
bootstrap_runtime() {
    if resolve_python && python_has_deps; then
        return 0
    fi

    if ! resolve_python; then
        load_conda_hook
        if command -v conda >/dev/null 2>&1; then
            if [[ -z "${CONDA_BASE}" ]]; then
                CONDA_BASE="$(conda info --base 2>/dev/null || true)"
            fi
            echo "正在创建 conda 环境 ${CONDA_ENV} ... / Creating conda env ${CONDA_ENV} ..."
            if conda create -y -n "${CONDA_ENV}" python=3.12; then
                if [[ -n "${CONDA_BASE}" && -x "${CONDA_BASE}/envs/${CONDA_ENV}/bin/python" ]]; then
                    PYTHON_BIN="${CONDA_BASE}/envs/${CONDA_ENV}/bin/python"
                fi
            else
                echo "conda 环境创建失败，改用项目内 .venv / conda create failed, falling back to .venv" >&2
            fi
        fi
        if [[ -z "${PYTHON_BIN}" || ! -x "${PYTHON_BIN}" ]]; then
            local base_py="" candidate
            # 优先选择 3.10–3.12（固定依赖的 torch 2.2.2 有对应 wheel）
            # Prefer Python 3.10–3.12 so the pinned torch 2.2.2 wheel is available
            for candidate in python3.12 python3.11 python3.10 python3 python; do
                if command -v "${candidate}" >/dev/null 2>&1 && \
                    "${candidate}" -c 'import sys; raise SystemExit(0 if (3, 10) <= sys.version_info[:2] <= (3, 12) else 1)' 2>/dev/null; then
                    base_py="$(command -v "${candidate}")"
                    break
                fi
            done
            if [[ -z "${base_py}" ]]; then
                if command -v python3 >/dev/null 2>&1 && \
                    python3 -c 'import sys; raise SystemExit(0 if sys.version_info[:2] >= (3, 10) else 1)' 2>/dev/null; then
                    base_py="$(command -v python3)"
                    echo "提示：未找到 Python 3.10–3.12，改用 $(python3 --version 2>&1)；如依赖安装失败请安装 Python 3.12 或使用 conda。"
                fi
            fi
            if [[ -z "${base_py}" ]]; then
                echo "启动失败：没有可用的 Python 3.10+（推荐 3.12）/ no Python 3.10+ available" >&2
                return 1
            fi
            echo "正在创建虚拟环境 .venv ... / Creating virtualenv .venv ..."
            "${base_py}" -m venv "${PROJECT_DIR}/.venv"
            PYTHON_BIN="${PROJECT_DIR}/.venv/bin/python"
        fi
    fi

    if ! python_has_deps; then
        install_requirements
    fi
    if ! python_has_deps; then
        echo "启动失败：依赖安装后仍缺失，请手动执行 pip install -r requirements.txt" >&2
        return 1
    fi
    return 0
}

# ---- 工具函数 / helpers ----
rotate_log() {
    local file="$1"
    [[ -f "${file}" ]] || return 0
    local size
    size=$(wc -c < "${file}" | tr -d ' ')
    if [[ "${size:-0}" -gt $((10 * 1024 * 1024)) ]]; then
        mv -f "${file}" "${file}.1"
    fi
}

pid_start_time() {
    ps -p "$1" -o lstart= 2>/dev/null | sed 's/^ *//'
}

read_pid() {
    local file="$1" pid
    [[ -f "${file}" ]] || return 1
    pid=$(cat "${file}" 2>/dev/null || true)
    [[ "${pid}" =~ ^[0-9]+$ ]] || return 1
    printf '%s' "${pid}"
}

is_running() {
    local pid cmd
    pid=$(read_pid "${PID_FILE}") || return 1
    kill -0 "${pid}" 2>/dev/null || return 1
    cmd=$(ps -p "${pid}" -o command= 2>/dev/null || true)
    echo "${cmd}" | grep -q 'wsgi' || return 1
    if [[ -f "${APP_START_FILE}" ]]; then
        [[ "$(pid_start_time "${pid}")" == "$(cat "${APP_START_FILE}")" ]] || return 1
    fi
    return 0
}

wait_for_app() {
    local i
    for i in $(seq 1 30); do
        if curl --noproxy '*' -fsS --max-time 2 \
            "http://127.0.0.1:${PORT}/api/health" >/dev/null 2>&1; then
            return 0
        fi
        sleep 1
    done
    return 1
}

port_in_use() {
    if command -v lsof >/dev/null 2>&1; then
        lsof -nP -iTCP:"${PORT}" -sTCP:LISTEN >/dev/null 2>&1
        return $?
    fi
    if command -v ss >/dev/null 2>&1; then
        ss -ltn 2>/dev/null | grep -qE "[:.]${PORT}[[:space:]]"
        return $?
    fi
    return 1
}

# ---- app 生命周期 / app lifecycle ----
start_app() {
    if is_running; then
        # 旧版本没有 start-time 文件：补一份，后续就能识别 PID 复用
        # Legacy processes lack a start-time file; record one for future checks
        if [[ ! -f "${APP_START_FILE}" ]]; then
            pid_start_time "$(cat "${PID_FILE}")" > "${APP_START_FILE}"
        fi
        echo "ops-wiki 已在运行 (PID $(cat "${PID_FILE}"))"
        return 0
    fi

    if port_in_use; then
        echo "启动失败：端口 ${PORT} 已被其它进程占用" >&2
        return 1
    fi

    rotate_log "${LOG_FILE}"
    echo "正在启动 ops-wiki (mode=${MODE}, bind=${HOST}:${PORT}) ..."
    cd "${PROJECT_DIR}"
    find "${PROJECT_DIR}" -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true

    # gunicorn 参数：worker 固定 1（embedding 常驻内存，事件也在进程内存）；
    # gthread + 多线程保证导入等长请求不阻塞其它请求。
    # Gunicorn: one worker (embedding + in-memory events); gthread provides
    # concurrency so long imports do not block every other request.
    local workers=1
    local threads="${OPS_WIKI_THREADS:-8}"
    local timeout="${OPS_WIKI_TIMEOUT:-300}"
    local cmd
    if [[ "${MODE}" == "gunicorn" ]]; then
        cmd=(
            "${PYTHON_BIN}" -m gunicorn
            -w "${workers}"
            -k gthread --threads "${threads}"
            --timeout "${timeout}" --graceful-timeout 30
            --access-logfile - --error-logfile -
            --access-logformat '%({x-forwarded-for}i)s %(t)s "%(m)s %(U)s" %(s)s %(b)s'
            -b "${HOST}:${PORT}" wsgi:app
        )
    else
        cmd=("${PYTHON_BIN}" wsgi.py)
    fi

    export OPS_WIKI_HOST="${HOST}"
    export OPS_WIKI_PORT="${PORT}"
    nohup "${cmd[@]}" >> "${LOG_FILE}" 2>&1 &
    local pid=$!
    echo "${pid}" > "${PID_FILE}"
    pid_start_time "${pid}" > "${APP_START_FILE}"

    if wait_for_app; then
        echo "启动成功! PID=${pid}"
        echo "本机地址: http://127.0.0.1:${PORT}"
        echo "配置文件: ${ENV_FILE}"
        echo "日志文件: ${LOG_FILE}"
        return 0
    fi

    echo "启动失败，请查看日志: ${LOG_FILE}" >&2
    tail -n 30 "${LOG_FILE}" 2>/dev/null || true
    return 1
}

stop_app() {
    if ! is_running; then
        rm -f "${PID_FILE}" "${APP_START_FILE}"
        echo "ops-wiki 未运行"
        return 0
    fi

    local pid
    pid=$(cat "${PID_FILE}")
    echo "正在停止 ops-wiki (PID ${pid}) ..."
    kill "${pid}" 2>/dev/null || true
    for _ in $(seq 1 10); do
        kill -0 "${pid}" 2>/dev/null || break
        sleep 1
    done
    if kill -0 "${pid}" 2>/dev/null; then
        echo "进程未退出，强制结束"
        kill -9 "${pid}" 2>/dev/null || true
    fi
    rm -f "${PID_FILE}" "${APP_START_FILE}"
    echo "已停止"
}

status() {
    if is_running; then
        echo "ops-wiki: 运行中 (PID $(cat "${PID_FILE}"), mode=${MODE}, ${HOST}:${PORT})"
    else
        echo "ops-wiki: 未运行"
    fi
    echo "配置:    ${ENV_FILE}"
    echo "数据:    ${OPS_WIKI_DATA_DIR:-./data}"
    echo "日志:    ${LOG_FILE}"
}

ensure_ready() {
    init_env_file
    mkdir -p "${LOG_DIR}"
    chmod 700 "${LOG_DIR}" 2>/dev/null || true
    bootstrap_runtime
}

download_model() {
    init_env_file
    bootstrap_runtime
    "${PYTHON_BIN}" "${PROJECT_DIR}/scripts/download_model.py" "$@"
}

setup_only() {
    ensure_ready
    echo "初始化完成 / Setup complete."
    echo "配置: ${ENV_FILE}"
    echo "解释器: ${PYTHON_BIN}"
    echo "下一步 / Next: ./run.sh start"
}

start() {
    ensure_ready || return 1
    start_app
}

stop() {
    stop_app
}

case "${1:-start}" in
    setup)
        shift
        setup_only "$@"
        ;;
    model)
        shift
        download_model "$@"
        ;;
    python)
        shift
        ensure_ready
        exec "${PYTHON_BIN}" "$@"
        ;;
    start)
        start
        ;;
    stop)
        stop
        ;;
    restart)
        stop
        start
        ;;
    status)
        status
        ;;
    *)
        echo "用法 / Usage: $0 {setup|start|stop|restart|status|model|python}" >&2
        exit 1
        ;;
esac
