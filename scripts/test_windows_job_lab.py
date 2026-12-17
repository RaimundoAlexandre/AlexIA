"""Windows Job Object proof of containment for trusted fixed test cases.

This is not an executor for arbitrary Python. Job Objects enforce resource
and process lifetime limits, not filesystem, network or user isolation.
A trusted child waits for a handshake before performing its fixed test.
"""
from __future__ import annotations

import ctypes as C
from ctypes import wintypes as W
import subprocess
import sys
import time
import unittest

import psutil


MIB = 1024 ** 2
if sys.platform == "win32":
    kernel = C.WinDLL("kernel32", use_last_error=True)

    class BasicLimits(C.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", C.c_longlong),
            ("PerJobUserTimeLimit", C.c_longlong),
            ("LimitFlags", W.DWORD),
            ("MinimumWorkingSetSize", C.c_size_t),
            ("MaximumWorkingSetSize", C.c_size_t),
            ("ActiveProcessLimit", W.DWORD),
            ("Affinity", C.c_size_t),
            ("PriorityClass", W.DWORD),
            ("SchedulingClass", W.DWORD),
        ]

    class IoCounters(C.Structure):
        _fields_ = [(name, C.c_ulonglong) for name in (
            "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
            "ReadTransferCount", "WriteTransferCount", "OtherTransferCount",
        )]

    class ExtendedLimits(C.Structure):
        _fields_ = [
            ("BasicLimitInformation", BasicLimits),
            ("IoInfo", IoCounters),
            ("ProcessMemoryLimit", C.c_size_t),
            ("JobMemoryLimit", C.c_size_t),
            ("PeakProcessMemoryUsed", C.c_size_t),
            ("PeakJobMemoryUsed", C.c_size_t),
        ]

    def bind(name, args, result):
        function = getattr(kernel, name)
        function.argtypes = args
        function.restype = result
        return function

    create_job = bind("CreateJobObjectW", [C.c_void_p, W.LPCWSTR], W.HANDLE)
    set_job = bind("SetInformationJobObject", [W.HANDLE, C.c_int, C.c_void_p, W.DWORD], W.BOOL)
    open_process = bind("OpenProcess", [W.DWORD, W.BOOL, W.DWORD], W.HANDLE)
    assign_process = bind("AssignProcessToJobObject", [W.HANDLE, W.HANDLE], W.BOOL)
    is_in_job = bind("IsProcessInJob", [W.HANDLE, W.HANDLE, C.POINTER(W.BOOL)], W.BOOL)
    close_handle = bind("CloseHandle", [W.HANDLE], W.BOOL)


def check(value):
    if not value:
        raise C.WinError(C.get_last_error())
    return value


class LabJob:
    def __init__(self, memory_mib=128, active_limit=3):
        # Unnamed and non-inheritable. No breakaway flags are set.
        self.handle = check(create_job(None, None))
        try:
            limits = ExtendedLimits()
            limits.BasicLimitInformation.LimitFlags = (
                0x00000008 |  # JOB_OBJECT_LIMIT_ACTIVE_PROCESS
                0x00000200 |  # JOB_OBJECT_LIMIT_JOB_MEMORY
                0x00002000    # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            )
            limits.BasicLimitInformation.ActiveProcessLimit = active_limit
            limits.JobMemoryLimit = memory_mib * MIB
            check(set_job(self.handle, 9, C.byref(limits), C.sizeof(limits)))
        except BaseException:
            self.close()
            raise

    def attach(self, pid):
        # Required assignment rights, plus query access for explicit verification.
        process = check(open_process(0x0100 | 0x0001 | 0x1000, False, pid))
        try:
            check(assign_process(self.handle, process))
            member = W.BOOL()
            check(is_in_job(process, self.handle, C.byref(member)))
            if not member.value:
                raise RuntimeError("Process was not verified as a member of the job.")
        finally:
            check(close_handle(process))

    def close(self):
        if self.handle is not None:
            handle, self.handle = self.handle, None
            check(close_handle(handle))

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


# These are trusted test programs, never generated or supplied by a user.
GATE = "import sys\nif sys.stdin.readline().strip() != 'GO':\n    sys.exit(10)\n"
CASES = {
    "normal": "print('READY', flush=True)\n",
    "memory": (
        "try:\n    value = bytearray(192 * 1024 ** 2)\n"
        "except MemoryError:\n    print('LIMIT', flush=True)\n"
        "else:\n    print('UNEXPECTED', flush=True)\n"
    ),
    "process": (
        "import subprocess\n"
        "try:\n"
        "    child = subprocess.Popen([sys.executable, '-I', '-S', '-c', 'pass'])\n"
        "except OSError:\n    print('LIMIT', flush=True)\n"
        "else:\n    child.wait(timeout=5)\n    print('UNEXPECTED', flush=True)\n"
    ),
    "tree": (
        "import subprocess, time\n"
        "child = subprocess.Popen([sys.executable, '-I', '-S', '-c', 'import time; time.sleep(30)'], "
        "stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n"
        "print(child.pid, flush=True)\n"
        "time.sleep(30)\n"
    ),
}


def launch_fixed(job, case):
    # The fixed trusted child cannot reach its test body until attachment succeeds.
    proc = subprocess.Popen(
        [sys.executable, "-I", "-S", "-c", GATE + CASES[case]],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding="utf-8", close_fds=True,
    )
    try:
        job.attach(proc.pid)
        return proc
    except BaseException:
        proc.kill()
        proc.communicate(timeout=5)
        raise


def cleanup(proc):
    if proc.poll() is None:
        proc.kill()
    try:
        proc.wait(timeout=5)
    finally:
        for stream in (proc.stdin, proc.stdout, proc.stderr):
            if stream is not None and not stream.closed:
                stream.close()


@unittest.skipUnless(sys.platform == "win32", "Windows Job Objects only")
class WindowsJobLabTests(unittest.TestCase):
    def completed_case(self, case, expected, **limits):
        with LabJob(**limits) as job:
            proc = launch_fixed(job, case)
            try:
                out, err = proc.communicate("GO\n", timeout=5)
                self.assertEqual(proc.returncode, 0, err)
                self.assertEqual(out.strip(), expected)
            finally:
                cleanup(proc)

    def test_normal_execution(self):
        self.completed_case("normal", "READY")

    def test_job_commit_memory_limit(self):
        self.completed_case("memory", "LIMIT", memory_mib=64)

    def test_active_process_limit(self):
        self.completed_case("process", "LIMIT", active_limit=1)

    def test_close_terminates_tree(self):
        with LabJob() as job:
            proc = launch_fixed(job, "tree")
            try:
                proc.stdin.write("GO\n")
                proc.stdin.flush()
                proc.stdin.close()
                parent = psutil.Process(proc.pid)
                deadline = time.monotonic() + 5.0
                descendants = []
                while time.monotonic() < deadline:
                    self.assertIsNone(proc.poll(), "Trusted parent exited before spawning its child.")
                    descendants = parent.children()
                    if descendants:
                        break
                    time.sleep(0.02)
                self.assertEqual(len(descendants), 1, "Expected exactly one descendant.")
                descendant = descendants[0]
                self.assertTrue(descendant.is_running())
                self.assertEqual(descendant.ppid(), proc.pid)
                # Close the last handle; OS must terminate both processes.
                job.close()
                proc.wait(timeout=5)
                descendant.wait(timeout=5)
                self.assertFalse(descendant.is_running())
            finally:
                job.close()
                cleanup(proc)


if __name__ == "__main__":
    unittest.main(verbosity=2)
