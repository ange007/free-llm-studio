"""docs/research/2026-10-13-vm105-recovery.md: rig-serial-log turns the serial socket into a timestamped, rotated file."""
import os
import socket
import tempfile
import threading

import conftest

HOST = conftest.REPO_ROOT + "/devtools-stacks/host-scripts"


def _load():
    return conftest._load_module_from_path(HOST + "/rig-serial-log", "rig_serial_log", {})


def test_crlf_lines_are_stamped_and_the_partial_tail_waits():
    mod = _load()
    lines, tail = mod.format_lines(b"", b"[ 1.0] boot\r\n[ 2.0] half", now=0)
    assert lines == [b"1970-01-01T00:00:00Z [ 1.0] boot\n"] and tail == b"[ 2.0] half"
    lines, tail = mod.format_lines(tail, b" done\r\n\r\n", now=0)
    assert lines == [b"1970-01-01T00:00:00Z [ 2.0] half done\n"] and tail == b""


def test_sink_rotates_and_keeps_a_bounded_number_of_files(tmp_path):
    mod = _load()
    sink = mod.Sink(str(tmp_path / "vm105.log"), max_bytes=100, keep=2)
    for i in range(30):
        sink.write(("line %02d " % i + "x" * 20 + "\n").encode())
    names = sorted(os.listdir(tmp_path))
    assert names == ["vm105.log", "vm105.log.1", "vm105.log.2"]
    assert all(os.path.getsize(tmp_path / n) <= 100 for n in names)


def test_pump_writes_what_a_socket_sends_and_marks_open_and_close(tmp_path):
    mod = _load()
    # AF_UNIX has a short path limit; the runner's per-test directory can exceed it.
    with tempfile.TemporaryDirectory(prefix="tmp-rig-serial-") as folder, socket.socket(socket.AF_UNIX) as srv:
        path = os.path.join(folder, "s.sock")
        srv.bind(path)
        srv.listen(1)

        def serve():
            conn, _ = srv.accept()
            with conn:
                conn.sendall(b"Linux version 6.12\r\nKernel panic - not syncing\r\n")

        thread = threading.Thread(target=serve)
        thread.start()
        sink = mod.Sink(str(tmp_path / "log" / "vm105.log"))
        mod.pump(path, sink)
        thread.join()
    text = open(tmp_path / "log" / "vm105.log").read()
    assert "serial opened" in text and "Linux version 6.12" in text and "Kernel panic" in text
    assert text.rstrip().endswith("serial closed ---")
