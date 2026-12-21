#!/bin/sh
# dispatch 无头 worker（允许 codex / pi / omp）：启动、分段等待（含假死检测）、进程组收尾。
# 永远用 `sh` 执行，外层 shell（fish/zsh/bash）只需解析纯单词。
# 在工作目录（项目根或 worktree 根）运行，状态文件落在 .dispatch/ 下。
#   sh headless.sh run [--harness codex|pi|omp] [--thinking <level>] [--json] [--brief <path>] [--image <path>]... <task> <model> [-c]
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

extract_codex_session() {
  log_file="$1"
  [ -f "$log_file" ] || return 1
  sid=$(sed -n 's/.*"thread_id"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$log_file" | head -n 1)
  if [ -z "$sid" ]; then
    sid=$(sed -n 's/^[[:space:]]*session id:[[:space:]]*\([a-zA-Z0-9_-][a-zA-Z0-9_-]*\).*/\1/p' "$log_file" | head -n 1)
  fi
  [ -n "$sid" ] || return 1
  printf '%s\n' "$sid"
}

mode="${1:-}"
[ -n "$mode" ] || { echo "usage: sh headless.sh run [--harness codex|pi|omp] [--thinking <level>] [--json] [--brief <path>] [--image <path>]... <task> <model> [-c] | wait <task> [seconds] [stall_seconds] | stop <task>" >&2; exit 64; }
shift

case "$mode" in
run)
  harness="pi"
  thinking=""
  json_mode=""
  brief_path=""
  images=""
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
    --image)
      [ "$#" -ge 2 ] || { echo "missing value for --image" >&2; exit 64; }
      [ -n "$2" ] || { echo "empty value for --image" >&2; exit 64; }
      if [ -n "$images" ]; then
        images="$images
$2"
      else
        images="$2"
      fi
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
  codex|pi|omp) ;;
  *)
    echo "unsupported headless harness: $harness (only codex, pi and omp are allowed)" >&2
    exit 64
    ;;
  esac
  if [ -n "$images" ] && [ "$harness" != "codex" ]; then
    echo "--image is only supported with --harness codex" >&2
    exit 64
  fi
  task="${1:-}"
  model="${2:-}"
  cont="${3:-}"
  valid_task "$task" || { echo "invalid task name: $task" >&2; exit 64; }
  [ -n "$model" ] || { echo "usage: sh headless.sh run [--harness codex|pi|omp] [--thinking <level>] [--json] [--brief <path>] [--image <path>]... <task> <model> [-c]" >&2; exit 64; }
  [ -z "$cont" ] || [ "$cont" = "-c" ] || { echo "unexpected trailing argument: $cont" >&2; exit 64; }

  mkdir -p "$d"
  codex_sid=""
  if [ "$harness" = "codex" ]; then
    if [ -n "$cont" ]; then
      if [ -f "$d/$task.session" ]; then
        codex_sid=$(cat "$d/$task.session" | tr -d '\r\n')
      fi
      if [ -z "$codex_sid" ]; then
        codex_sid=$(extract_codex_session "$d/$task.log" || true)
        [ -n "$codex_sid" ] && printf '%s\n' "$codex_sid" >"$d/$task.session"
      fi
      if [ -z "$codex_sid" ]; then
        echo "missing codex session id for task $task (cannot resume without $d/$task.session)" >&2
        exit 64
      fi
    else
      rm -f "$d/$task.session"
    fi
  else
    mkdir -p "$d/sessions/$task"
  fi
  # 原子先清旧标记，避免漏删上一轮 .exit 导致 wait 假阳性早退
  rm -f "$d/$task.exit" "$d/$task.pgid" "$d/$task.pid"
  echo $$ >"$d/$task.pid"

  [ -n "$brief_path" ] || brief_path="$(pwd)/$d/$task-brief.md"
  prompt="读 $brief_path 并执行，报告按其中要求落盘"

  set -m
  g=
  trap '[ -n "$g" ] && end_group "$g"' HUP INT TERM
  if [ "$harness" = "codex" ]; then
    if [ -n "$cont" ]; then
      set -- exec resume --skip-git-repo-check -m "$model"
    else
      set -- exec --approve-for-me --skip-git-repo-check -m "$model"
    fi
    [ -n "$thinking" ] && set -- "$@" -c "model_reasoning_effort=$thinking"
    [ -n "$json_mode" ] && set -- "$@" --json
    if [ -n "$images" ]; then
      old_ifs="$IFS"
      IFS='
'
      set -f
      for img in $images; do
        set -- "$@" -i "$img"
      done
      set +f
      IFS="$old_ifs"
    fi
    if [ -n "$cont" ]; then
      set -- "$@" -- "$codex_sid" "$prompt"
    else
      set -- "$@" -- "$prompt"
    fi
  else
    set -- -p --session-dir "$(pwd)/$d/sessions/$task"
    [ -n "$json_mode" ] && set -- "$@" --mode json
    [ -n "$cont" ] && set -- "$@" "$cont"
    set -- "$@" --model "$model"
    [ -n "$thinking" ] && set -- "$@" --thinking "$thinking"
    set -- "$@" "$prompt"
  fi
  "$harness" "$@" <"/dev/null" >"$d/$task.log" 2>&1 &
  g=$!
  echo "$g" >"$d/$task.pgid"
  wait "$g"
  rc=$?
  if [ "$harness" = "codex" ] && [ -z "$cont" ]; then
    new_sid=$(extract_codex_session "$d/$task.log" || true)
    [ -n "$new_sid" ] && printf '%s\n' "$new_sid" >"$d/$task.session"
  fi
  echo "$rc" >"$d/$task.exit"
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
