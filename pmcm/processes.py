"""Bounded stdout and stderr collection for explicitly started subprocesses."""

import os
import signal
import subprocess
from threading import Thread
import time

OUTPUT_LIMIT = 65_536


def capture(argv, cwd, timeout, env, *, limit=OUTPUT_LIMIT):
    clock = time.monotonic()
    group = os.name == "posix"
    buffers = [bytearray(), bytearray()]
    clipped = [False, False]
    status = "ERROR"
    exit_code = None
    process = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=group)

    def collect(pipe, index):
        try:
            while data := os.read(pipe.fileno(), 8192):
                available = max(0, limit - len(buffers[index]))
                buffers[index].extend(data[:available])
                clipped[index] |= len(data) > available
        except OSError:
            clipped[index] = True

    readers = [Thread(target=collect, args=(pipe, index), daemon=True)
               for index, pipe in enumerate((process.stdout, process.stderr))]
    for thread in readers:
        thread.start()

    def stop_owned_processes():
        try:
            if group:
                os.killpg(process.pid, signal.SIGKILL)
            elif process.poll() is None:
                process.kill()
        except ProcessLookupError:
            pass

    try:
        exit_code = process.wait(timeout=timeout)
        for thread in readers:
            thread.join(max(0, timeout - (time.monotonic() - clock)))
        if any(thread.is_alive() for thread in readers):
            status = "TIMED_OUT"
            stop_owned_processes()
        else:
            status = "PASSED" if exit_code == 0 else "FAILED"
    except subprocess.TimeoutExpired:
        status = "TIMED_OUT"
        stop_owned_processes()
    except KeyboardInterrupt:
        status = "INTERRUPTED"
        stop_owned_processes()
    finally:
        for thread in readers:
            thread.join(0.25)
        process.stdout.close()
        process.stderr.close()
        process.wait(timeout=2)
    return {"status": status, "exit_code": exit_code, "stdout": bytes(buffers[0]),
            "stderr": bytes(buffers[1]), "truncated": any(clipped)}
