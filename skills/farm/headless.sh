#!/bin/sh
# farm 无头 worker:启动与分段等待。永远用 `sh` 执行,外层 shell(fish/zsh/bash)只需解析纯单词。
# 在项目根目录运行,标记文件都在 .farm/ 下。
#   sh headless.sh run [--harness pi|omp] [--thinking <level>] <task> <model> [-c]
#                                            跑 pi/omp,写 .farm/<task>.pid(已启动)/.pgid(worker 进程组)/.log/.exit(退出码)
#   sh headless.sh wait <task> [seconds]     等一段(默认 100s),打印状态,退出码:
#     0 done <worker 退出码> | 2 running | 3 not-started(15s 内无 pid) | 4 dead(进程消失且无 .exit)
#   sh headless.sh stop <task>               结束 worker 的整个进程组:先 TERM,10s 后仍在就 KILL,退出码:
#     0 stopped | 0 killed | 1 not-running(已结束或从未启动)
set -u
d=.farm

# 结束进程组 $1:先 TERM,10s 后仍有进程就 KILL。返回 0 已结束 | 1 组不存在 | 2 用了 KILL
end_group() {
  kill -TERM -"$1" 2>/dev/null || return 1
  t=0
  while kill -0 -"$1" 2>/dev/null; do
    if [ "$t" -ge 10 ]; then
      kill -KILL -"$1" 2>/dev/null
      return 2
    fi
    sleep 1
    t=$((t + 1))
  done
  return 0
}

mode="${1:-}"
[ -n "$mode" ] || { echo "usage: sh headless.sh run [--harness pi|omp] [--thinking <level>] <task> <model> [-c] | wait <task> [seconds] | stop <task>" >&2; exit 64; }
shift

case "$mode" in
run)
  harness="pi"
  thinking=""
  while [ "$#" -gt 0 ]; do
    case "$1" in
    --harness)
      [ "$#" -ge 2 ] || { echo "missing value for --harness" >&2; exit 64; }
      harness="$2"
      shift 2
      ;;
    --thinking)
      [ "$#" -ge 2 ] || { echo "missing value for --thinking" >&2; exit 64; }
      thinking="$2"
      shift 2
      ;;
    --)
      shift
      break
      ;;
    -*)
      echo "unknown option: $1" >&2
      exit 64
      ;;
    *)
      break
      ;;
    esac
  done
  case "$harness" in
  pi|omp) ;;
  *)
    echo "unsupported headless harness: $harness (only pi and omp are allowed)" >&2
    exit 64
    ;;
  esac
  task="${1:-}"
  model="${2:-}"
  cont="${3:-}"
  [ -n "$task" ] && [ -n "$model" ] || { echo "usage: sh headless.sh run [--harness pi|omp] [--thinking <level>] <task> <model> [-c]" >&2; exit 64; }
  [ -z "$cont" ] || [ "$cont" = "-c" ] || { echo "unexpected trailing argument: $cont" >&2; exit 64; }
  mkdir -p "$d"
  echo $$ >"$d/$task.pid"
  # set -m:worker 作为后台作业自成进程组(组 id = worker 的 pid),stop 能连同它派生的进程一起结束
  set -m
  g=
  # 外层 sh 被关窗(HUP)或被 kill(INT/TERM)时先结束 worker 的进程组,再照常写退出码
  trap '[ -n "$g" ] && end_group "$g"' HUP INT TERM
  set -- -p
  [ -n "$cont" ] && set -- "$@" "$cont"
  set -- "$@" --model "$model"
  [ -n "$thinking" ] && set -- "$@" --thinking "$thinking"
  set -- "$@" "读 $(pwd)/$d/$task-brief.md 并执行,报告按其中要求落盘"
  "$harness" "$@" <"/dev/null" >"$d/$task.log" 2>&1 &
  g=$!
  echo "$g" >"$d/$task.pgid"
  wait "$g"
  echo $? >"$d/$task.exit"
  ;;
stop)
  task="${1:-}"
  [ -n "$task" ] || { echo "usage: sh headless.sh stop <task>" >&2; exit 64; }
  # 已写退出码说明 run 已收尾;不再按旧组 id 发信号,组 id 可能已被别的进程重用
  if [ -f "$d/$task.exit" ] || [ ! -f "$d/$task.pgid" ]; then
    echo not-running
    exit 1
  fi
  end_group "$(cat "$d/$task.pgid")"
  case $? in
  0) echo stopped ;;
  2) echo killed ;;
  *)
    echo not-running
    exit 1
    ;;
  esac
  ;;
wait)
  task="${1:-}"
  [ -n "$task" ] || { echo "usage: sh headless.sh wait <task> [seconds]" >&2; exit 64; }
  limit="${2:-100}"
  t=0
  while :; do
    if [ -f "$d/$task.exit" ]; then
      echo "done $(cat "$d/$task.exit")"
      exit 0
    fi
    if [ -f "$d/$task.pid" ]; then
      if ! kill -0 "$(cat "$d/$task.pid")" 2>/dev/null; then
        [ -f "$d/$task.exit" ] && continue
        echo dead
        exit 4
      fi
    elif [ "$t" -ge 15 ]; then
      echo not-started
      exit 3
    fi
    if [ "$t" -ge "$limit" ]; then
      echo running
      exit 2
    fi
    sleep 5
    t=$((t + 5))
  done
  ;;
*)
  echo "unknown mode: $mode" >&2
  exit 64
  ;;
esac
