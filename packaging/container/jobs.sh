# Jobs that run side by side on the host, each with a log of its own. Sourced by
# packaging/package-test.sh, tests/system/resilience/run.sh and tests/system/mpos/groups.sh,
# which set two names first:
#   JOBS_BY    the word before each line these functions print
#   JOBS_LOGS  the folder of the logs; each job writes $JOBS_LOGS/<name>.log
# shellcheck shell=bash

declare -A job_pid=() job_what=() job_start=() job_end=()

start_job() {
    # start_job NAME WHAT COMMAND...: run COMMAND in the background. Put `setsid` before a
    # script whose own commands can take long, so that stop_jobs reaches them too.
    local name=$1 what=$2
    shift 2
    echo "$JOBS_BY: start: $what (its log: $JOBS_LOGS/$name.log)"
    "$@" >"$JOBS_LOGS/$name.log" 2>&1 &
    job_pid[$name]=$!
    job_what[$name]=$what
    job_start[$name]=$SECONDS
}

await_jobs() {
    # await_jobs NAME...: wait for the named jobs and print each log whole as its job
    # ends. Keeps "exit STATUS, N s" in job_end[NAME]. Returns the exit status of the last
    # job that failed, or 0.
    local -A name_of=()
    local name pid status failed=0
    for name in "$@"; do name_of[${job_pid[$name]}]=$name; done
    while [ ${#name_of[@]} -gt 0 ]; do
        status=0
        wait -n -p pid "${!name_of[@]}" || status=$?
        name=${name_of[$pid]}
        unset "name_of[$pid]" "job_pid[$name]"
        job_end[$name]="exit $status, $((SECONDS - job_start[$name])) s"
        echo "$JOBS_BY: end: ${job_what[$name]} (${job_end[$name]}); its log:"
        cat "$JOBS_LOGS/$name.log"
        if [ "$status" != 0 ]; then
            echo "$JOBS_BY: FAIL: ${job_what[$name]} (${job_end[$name]})"
            failed=$status
        fi
    done
    return "$failed"
}

stop_jobs() {
    # stop_jobs: end every job that still runs, and wait for it. bash runs a trap only after
    # its foreground command returns. So a job started with setsid gets the signal as a
    # group, its `sleep` or `docker exec` included, and its own trap then runs at once.
    #
    # A stop can come twice: to the whole process group, and once more from make. A second
    # TERM between the trap and the first command of the clean-up ends the clean-up, and the
    # containers stay. So each script ignores both signals first of all, in the trap itself:
    #     trap 'trap "" INT TERM; exit 143' TERM
    # One that bash noted before that still ends one `wait` at once, so ask again.
    local pid
    for pid in "${job_pid[@]}"; do
        kill -TERM -- "-$pid" 2>/dev/null || kill -TERM "$pid" 2>/dev/null || true
    done
    while [ -n "$(jobs -rp)" ]; do wait || true; done
}
