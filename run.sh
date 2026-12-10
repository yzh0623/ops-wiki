#!/usr/bin/env bash
#
# ops-wiki 一键启动脚本 / one-shot start/stop/restart script
# 用法 / Usage:
#   ./run.sh start    启动 app + cloudflared 快速隧道 / start app and the quick tunnel
#   ./run.sh stop     停止隧道与 app / stop the tunnel and the app
#   ./run.sh restart  重启两者 / restart both
#   ./run.sh status   查看状态、PID 与公网地址 / show status, PIDs and public URL
#   ./run.sh url      打印当前公网地址 / print the current public URL
#   ./run.sh tunnel   只启动隧道（app 必须已运行）/ start only the tunnel
#
set -euo pipefail

# ---- 路径与运行参数 / paths and runtime options ----
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# 先加载本地配置（.env 不提交 Git；可用 OPS_WIKI_ENV_FILE 覆盖），
# 这样 .env 里的 CONDA_BASE / LOG_DIR 才能参与下面的默认值解析。
# Load local config first so CONDA_BASE / LOG_DIR from .env take effect below.
ENV_FILE="${OPS_WIKI_ENV_FILE:-${PROJECT_DIR}/.env}"
if [[ -f "${ENV_FILE}" ]]; then
    set -a
    # shellcheck disable=SC1090
    source "${ENV_FILE}"
    set +a
fi

CONDA_ENV="${CONDA_ENV:-wiki}"
# conda 根目录：环境变量/.env 指定优先，其次 `conda info --base`，
# 再探测常见安装位置，最后回退作者 Mac 路径。
# conda base: explicit env/.env value first, then `conda info --base`,
# then common install locations, finally the author's Mac path.
if [[ -z "${CONDA_BASE:-}" ]]; then
    if command -v conda >/dev/null 2>&1; then
        CONDA_BASE="$(conda info --base 2>/dev/null || true)"
    fi
    if [[ -z "${CONDA_BASE:-}" ]]; then
        for _candidate in "${HOME}/miniconda3" "${HOME}/anaconda3" \
            /opt/miniconda3 /opt/anaconda3 /usr/local/miniconda3; do
            if [[ -d "${_candidate}/envs" ]]; then
                CONDA_BASE="${_candidate}"
                break
            fi
        done
    fi
fi
CONDA_BASE="${CONDA_BASE:-/Users/paohe/miniconda3}"
PYTHON_BIN="${CONDA_BASE}/envs/${CONDA_ENV}/bin/python"

# conda 初始化脚本 / conda init（缺失不致命，仅影响 conda activate）
# conda init script (non-fatal if missing; only `conda activate` needs it)
if [[ -f "${CONDA_BASE}/etc/profile.d/conda.sh" ]]; then
    # shellcheck disable=SC1091
    source "${CONDA_BASE}/etc/profile.d/conda.sh"
fi

# 日志与状态目录 / log and state directory
LOG_DIR="${LOG_DIR:-${HOME}/Documents/logs/ops-wiki}"
mkdir -p "${LOG_DIR}"
chmod 700 "${LOG_DIR}" 2>/dev/null || true
umask 077

LOG_FILE="${LOG_DIR}/ops-wiki.log"
PID_FILE="${LOG_DIR}/ops-wiki.pid"
APP_START_FILE="${LOG_DIR}/ops-wiki.start"

TUNNEL_PID_FILE="${LOG_DIR}/ops-wiki-tunnel.pid"
TUNNEL_START_FILE="${LOG_DIR}/ops-wiki-tunnel.start"
TUNNEL_LOG="${LOG_DIR}/ops-wiki-tunnel.log"
TUNNEL_URL_FILE="${LOG_DIR}/ops-wiki-tunnel.url"

# 监听地址由 .env 的 OPS_WIKI_HOST 决定（代码默认 127.0.0.1）。
# 当前云服务器部署按用户要求绑 0.0.0.0，便于从家庭网络直接访问；
# 访问安全由云安全组 / 强口令 / HTTPS 承担，不要擅自改回 loopback。
# The bind address comes from OPS_WIKI_HOST (code default 127.0.0.1). The current
# cloud deployment intentionally binds 0.0.0.0 so the owner can reach it from
# home; perimeter security is handled by the cloud security group / TLS.
HOST="${OPS_WIKI_HOST:-127.0.0.1}"
PORT="${OPS_WIKI_PORT:-5100}"
MODE="${OPS_WIKI_MODE:-gunicorn}"
TUNNEL_ENABLED="${OPS_WIKI_TUNNEL:-1}"
CLOUDFLARED_BIN="${CLOUDFLARED_BIN:-${PROJECT_DIR}/cloudflared}"
TUNNEL_METRICS_PORT="${OPS_WIKI_TUNNEL_METRICS_PORT:-20242}"

# gunicorn 参数：worker 固定 1（embedding 常驻 ~2.7GB，事件也在进程内存）；
# gthread + 多线程保证 LibreOffice/导入等长请求不阻塞其它请求。
# Gunicorn: one worker (2.7GB embedding + in-memory events); gthread provides
# concurrency so long imports do not block every other request.
WORKERS=1
THREADS="${OPS_WIKI_THREADS:-8}"
TIMEOUT="${OPS_WIKI_TIMEOUT:-300}"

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

is_tunnel_running() {
    local pid cmd
    pid=$(read_pid "${TUNNEL_PID_FILE}") || return 1
    kill -0 "${pid}" 2>/dev/null || return 1
    cmd=$(ps -p "${pid}" -o command= 2>/dev/null || true)
    echo "${cmd}" | grep -q 'cloudflared' || return 1
    [[ -f "${TUNNEL_START_FILE}" ]] || return 1
    [[ "$(pid_start_time "${pid}")" == "$(cat "${TUNNEL_START_FILE}")" ]] || return 1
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

wait_for_public() {
    local url="$1" i
    for i in $(seq 1 30); do
        if curl --noproxy '*' -fsS --max-time 5 \
            "${url}/api/health" >/dev/null 2>&1; then
            return 0
        fi
        sleep 1
    done
    return 1
}

port_in_use() {
    command -v lsof >/dev/null 2>&1 || return 1
    lsof -nP -iTCP:"${PORT}" -sTCP:LISTEN >/dev/null 2>&1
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
        echo "启动失败：端口 ${PORT} 已被其它进程占用"
        return 1
    fi

    rotate_log "${LOG_FILE}"
    echo "正在启动 ops-wiki (mode=${MODE}, bind=${HOST}:${PORT}) ..."
    conda activate "${CONDA_ENV}" >/dev/null 2>&1 || true
    cd "${PROJECT_DIR}"
    find "${PROJECT_DIR}" -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true

    local cmd
    if [[ "${MODE}" == "gunicorn" ]]; then
        cmd=(
            "${PYTHON_BIN}" -m gunicorn
            -w "${WORKERS}"
            -k gthread --threads "${THREADS}"
            --timeout "${TIMEOUT}" --graceful-timeout 30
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
        echo "日志文件: ${LOG_FILE}"
        return 0
    fi

    echo "启动失败，请查看日志: ${LOG_FILE}"
    tail -n 30 "${LOG_FILE}" 2>/dev/null || true
    return 1
}

stop_tunnel() {
    if is_tunnel_running; then
        local pid
        pid=$(cat "${TUNNEL_PID_FILE}")
        echo "正在停止 cloudflared 隧道 (PID ${pid}) ..."
        kill "${pid}" 2>/dev/null || true
        for _ in $(seq 1 8); do
            kill -0 "${pid}" 2>/dev/null || break
            sleep 1
        done
        if kill -0 "${pid}" 2>/dev/null; then
            kill -9 "${pid}" 2>/dev/null || true
        fi
    fi
    rm -f "${TUNNEL_PID_FILE}" "${TUNNEL_START_FILE}" "${TUNNEL_URL_FILE}"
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

# ---- tunnel lifecycle ----
start_tunnel() {
    if [[ "${TUNNEL_ENABLED}" != "1" ]]; then
        echo "隧道已禁用 (OPS_WIKI_TUNNEL=0)"
        return 0
    fi

    if is_tunnel_running; then
        local existing
        existing=$(cat "${TUNNEL_URL_FILE}" 2>/dev/null || true)
        if [[ -n "${existing}" ]]; then
            echo "隧道已在运行: ${existing}"
            return 0
        fi
        stop_tunnel
    fi

    if ! is_running; then
        echo "隧道未启动：ops-wiki app 未运行"
        return 1
    fi
    if [[ ! -x "${CLOUDFLARED_BIN}" ]]; then
        echo "隧道未启动：找不到可执行的 cloudflared (${CLOUDFLARED_BIN})"
        return 1
    fi
    if ! wait_for_app; then
        echo "隧道未启动：本地 /api/health 未就绪"
        return 1
    fi

    rotate_log "${TUNNEL_LOG}"
    : > "${TUNNEL_LOG}"

    local attempt=1 max_attempts=3
    while [[ "${attempt}" -le "${max_attempts}" ]]; do
        echo "正在启动 cloudflared 快速隧道 (尝试 ${attempt}/${max_attempts}) ..."
        nohup "${CLOUDFLARED_BIN}" \
            tunnel --metrics "127.0.0.1:${TUNNEL_METRICS_PORT}" \
            --no-autoupdate --url "http://127.0.0.1:${PORT}" \
            >> "${TUNNEL_LOG}" 2>&1 < /dev/null &
        local pid=$!
        echo "${pid}" > "${TUNNEL_PID_FILE}"
        pid_start_time "${pid}" > "${TUNNEL_START_FILE}"

        local url="" i
        for i in $(seq 1 120); do
            kill -0 "${pid}" 2>/dev/null || break
            url=$(grep -oE 'https://[A-Za-z0-9][A-Za-z0-9-]*\.trycloudflare\.com' \
                "${TUNNEL_LOG}" 2>/dev/null | tail -n 1 || true)
            [[ -n "${url}" ]] && break
            sleep 0.5
        done

        if [[ -n "${url}" ]] && kill -0 "${pid}" 2>/dev/null; then
            printf '%s\n' "${url}" > "${TUNNEL_URL_FILE}"
            chmod 600 "${TUNNEL_URL_FILE}"
            if wait_for_public "${url}"; then
                echo "外网地址: ${url}"
            else
                echo "隧道已建立，但公网健康检查未通过（可稍后重试）: ${url}"
            fi
            return 0
        fi

        stop_tunnel
        if [[ "${attempt}" -lt "${max_attempts}" ]] && grep -q '429' "${TUNNEL_LOG}" 2>/dev/null; then
            # quick tunnel 429 是共享服务的动态限流；退避太短会延长限流
            # Quick-tunnel 429 is a shared-service rate limit; short retries extend it
            local delay=$((attempt * 60))
            echo "cloudflared 临时限流（429），${delay}s 后重试 ..."
            sleep "${delay}"
            attempt=$((attempt + 1))
            : > "${TUNNEL_LOG}"
            continue
        fi

        echo "cloudflared 启动失败，最后日志："
        tail -n 30 "${TUNNEL_LOG}" 2>/dev/null || true
        return 1
    done
    return 1
}

status() {
    if is_running; then
        echo "ops-wiki: 运行中 (PID $(cat "${PID_FILE}"), mode=${MODE}, ${HOST}:${PORT})"
    else
        echo "ops-wiki: 未运行"
    fi
    if is_tunnel_running; then
        local url
        url=$(cat "${TUNNEL_URL_FILE}" 2>/dev/null || true)
        echo "隧道:    运行中 (PID $(cat "${TUNNEL_PID_FILE}"))"
        echo "外网:    ${url:-（URL 尚未解析）}"
    else
        echo "隧道:    未运行"
    fi
    echo "日志:    ${LOG_FILE}"
    echo "隧道日志: ${TUNNEL_LOG}"
}

print_url() {
    if [[ -f "${TUNNEL_URL_FILE}" ]]; then
        cat "${TUNNEL_URL_FILE}"
    else
        echo "暂无公网地址（隧道未运行或尚未解析完成）" >&2
        return 1
    fi
}

start() {
    start_app || return 1
    start_tunnel || return 1
}

stop() {
    stop_tunnel
    stop_app
}

case "${1:-start}" in
    start)   start ;;
    stop)    stop ;;
    restart) stop; start ;;
    status)  status ;;
    url)     print_url ;;
    tunnel)  start_tunnel ;;
    *)
        echo "用法: $0 {start|stop|restart|status|url|tunnel}"
        exit 1
        ;;
esac
