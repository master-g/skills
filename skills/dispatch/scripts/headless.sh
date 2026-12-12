#!/bin/sh
# dispatch 无头 worker（仅允许 pi / omp）：启动、分段等待（含假死检测）、进程组收尾。
# 永远用 `sh` 执行，外层 shell（fish/zsh/bash）只需解析纯单词。
# 在工作目录（项目根或 worktree 根）运行，状态文件落在 .dispatch/ 下。
#   sh headless.sh run [--harness pi|omp] [--thinking <level>] [--json] [--brief <path>] <task> <model> [-c]
#   sh headless.sh wait <task> [seconds] [stall_seconds]
#     退出码：0 done <code> | 2 running | 3 not-started | 4 dead | 5 stalled
#   sh headless.sh stop <task>
#     退出码：0 stopped / killed | 1 not-running
set -u
d=.dispatch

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

valid_task() {
  case "$1" in
  ""|*/*|*..*|*[!a-zA-Z0-9._-]*) return 1 ;;
  *) return 0 ;;
  esac
}

mode="${1:-}"
[ -n "$mode" ] || { echo "usage: sh headless.sh run [--harness pi|omp] [--thinking <level>] [--json] [--brief <path>] <task> <model> [-c] | wait <task> [seconds] [stall_seconds] | stop <task>" >&2; exit 64; }
shift

case "$mode" in
run)
  harness="pi"
  thinking=""
  json_mode=""
  brief_path=""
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
    --json)
      json_mode="1"
      shift
      ;;
    --brief)
      [ "$#" -ge 2 ] || { echo "missing value for --brief" >&2; exit 64; }
      brief_path="$2"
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
  valid_task "$task" || { echo "invalid task name: $task" >&2; exit 64; }
  [ -n "$model" ] || { echo "usage: sh headless.sh run [--harness pi|omp] [--thinking <level>] [--json] [--brief <path>] <task> <model> [-c]" >&2; exit 64; }
  [ -z "$cont" ] || [ "$cont" = "-c" ] || { echo "unexpected trailing argument: $cont" >&2; exit 64; }

  mkdir -p "$d/sessions/$task"
  # 原子先清旧标记，避免漏删上一轮 .exit 导致 wait 假阳性早退
  rm -f "$d/$task.exit" "$d/$task.pgid" "$d/$task.pid"
  echo $$ >"$d/$task.pid"

  [ -n "$brief_path" ] || brief_path="$(pwd)/$d/$task-brief.md"

  set -m
  g=
  trap '[ -n "$g" ] && end_group "$g"' HUP INT TERM
  set -- -p --session-dir "$(pwd)/$d/sessions/$task"
  [ -n "$json_mode" ] && set -- "$@" --mode json
  [ -n "$cont" ] && set -- "$@" "$cont"
  set -- "$@" --model "$model"
  [ -n "$thinking" ] && set -- "$@" --thinking "$thinking"
  set -- "$@" "读 $brief_path 并执行，报告按其中要求落盘"
  "$harness" "$@" <"/dev/null" >"$d/$task.log" 2>&1 &
  g=$!
  echo "$g" >"$d/$task.pgid"
  wait "$g"
  echo $? >"$d/$task.exit"
  ;;
stop)
  task="${1:-}"
  valid_task "$task" || { echo "invalid task name: $task" >&2; exit 64; }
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
  valid_task "$task" || { echo "invalid task name: $task" >&2; exit 64; }
  limit="${2:-100}"
  stall="${3:-0}"
  t=0
  last_size=-1
  idle_for=0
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
      if [ "$stall" -gt 0 ] && [ -f "$d/$task.log" ]; then
        cur_size=$(wc -c < "$d/$task.log" | tr -d ' ')
        if [ "$cur_size" = "$last_size" ]; then
          idle_for=$((idle_for + 1))
          if [ "$idle_for" -ge "$stall" ]; then
            echo "stalled ${idle_for}s bytes=${cur_size}"
            exit 5
          fi
        else
          last_size="$cur_size"
          idle_for=0
        fi
      fi
    elif [ "$t" -ge 15 ]; then
      echo not-started
      exit 3
    fi
    if [ "$t" -ge "$limit" ]; then
      echo running
      exit 2
    fi
    sleep 1
    t=$((t + 1))
  done
  ;;
*)
  echo "unknown mode: $mode" >&2
  exit 64
  ;;
esac
