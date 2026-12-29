"""Test di command_runner."""

import os
import unittest
from unittest.mock import patch

import command_runner as cr


class FakeKey:
    """Chiave minima di un selettore, con descrittore e sink."""

    def __init__(self, fd, data):
        """Inizializza la chiave con descrittore e dati associati."""
        self.fd = fd
        self.data = data


class FakeSelector:
    """Selettore deterministica: restituisce i descrittori in sequenza."""

    def __init__(self, events):
        """Inizializza il selettore con la sequenza di eventi da restituire."""
        self.events = list(events)
        self.map = {}
        self.closed = False

    def register(self, fd, event, data):
        """Registra un descrittore con i relativi dati."""
        self.map[fd] = FakeKey(fd, data)

    def get_map(self):
        """Restituisce la mappa dei descrittori registrati."""
        return self.map

    def select(self):
        """Restituisce gli eventi registrati."""
        if not self.events:
            return []
        fd = self.events.pop(0)
        key = self.map.get(fd)
        return [(key, 0)] if key is not None else []

    def unregister(self, fd):
        """Rimuove un descrittore dalla mappa."""
        self.map.pop(fd, None)

    def close(self):
        """Segna il selettore come chiuso."""
        self.closed = True


class CommandRunnerTests(unittest.TestCase):
    """Copertura degli helper di esecuzione sicura dei comandi."""

    @classmethod
    def setUpClass(cls):
        for name, value in (
            ("WNOHANG", 1),
            ("POSIX_SPAWN_DUP2", 1),
            ("POSIX_SPAWN_OPEN", 2),
        ):
            if not hasattr(cr.os, name):
                setattr(cr.os, name, value)
        for name in ("posix_spawn", "waitpid"):
            if not hasattr(cr.os, name):
                setattr(cr.os, name, lambda *args, **kwargs: None)
        if not hasattr(cr.signal, "SIGKILL"):
            cr.signal.SIGKILL = 9
        if not hasattr(cr.os, "waitstatus_to_exitcode"):

            def exitcode(status):
                signal_number = status & 0x7F
                return -signal_number if signal_number else (status >> 8) & 0xFF

            cr.os.waitstatus_to_exitcode = exitcode

    def test_close_none(self):
        """Verifica close none."""
        self.assertFalse(cr._close(None))

    def test_close_success(self):
        """Verifica close success."""
        with patch.object(cr.os, "close") as close:
            self.assertTrue(cr._close(7))
        close.assert_called_once_with(7)

    def test_close_already_closed(self):
        """Verifica close already closed."""
        with patch.object(cr.os, "close", side_effect=OSError):
            self.assertFalse(cr._close(7))

    def test_write_success(self):
        """Verifica write success."""
        with patch.object(cr.os, "write", return_value=3) as write:
            self.assertTrue(cr._write(7, b"abc"))
        write.assert_called_once_with(7, b"abc")

    def test_write_broken_pipe(self):
        """Verifica write broken pipe."""
        with patch.object(cr.os, "write", side_effect=BrokenPipeError):
            self.assertFalse(cr._write(7, b"abc"))

    def test_signal_success(self):
        """Verifica signal success."""
        with patch.object(cr.os, "kill") as kill:
            self.assertTrue(cr._signal(123, 15))
        kill.assert_called_once_with(123, 15)

    def test_signal_missing_process(self):
        """Verifica signal missing process."""
        with patch.object(cr.os, "kill", side_effect=ProcessLookupError):
            self.assertFalse(cr._signal(123, 15))

    def test_terminate_stops_after_sigterm(self):
        """Verifica terminate stops after sigterm."""
        with (
            patch.object(cr, "_signal"),
            patch.object(cr.time, "monotonic", side_effect=[0, 0.1]),
            patch.object(cr.os, "waitpid", return_value=(123, 0)) as waitpid,
        ):
            self.assertEqual(cr._terminate(123), 0)
        waitpid.assert_called_with(123, cr.os.WNOHANG)

    def test_terminate_escalates_to_sigkill(self):
        """Verifica terminate escalates to sigkill."""
        with (
            patch.object(cr, "_signal") as signal,
            patch.object(cr.time, "monotonic", side_effect=[0, 0.1, 10]),
            patch.object(cr.time, "sleep"),
            patch.object(cr.os, "waitpid", side_effect=[(0, 0), (123, 9)]),
        ):
            self.assertEqual(cr._terminate(123), 9)
        self.assertEqual(signal.call_count, 2)
        signal.assert_any_call(123, getattr(cr.signal, "SIGKILL", 9))

    def test_wait_without_timeout(self):
        """Verifica wait without timeout."""
        with patch.object(cr.os, "waitpid", return_value=(123, 5 << 8)) as waitpid:
            self.assertEqual(cr._wait(123, None), 5 << 8)
        waitpid.assert_called_once_with(123, 0)

    def test_wait_immediate_with_timeout(self):
        """Verifica wait immediate with timeout."""
        with patch.object(cr.os, "waitpid", return_value=(123, 0)) as waitpid:
            self.assertEqual(cr._wait(123, 5), 0)
        waitpid.assert_called_once_with(123, cr.os.WNOHANG)

    def test_wait_polls_then_finishes(self):
        """Verifica wait polls then finishes."""
        with (
            patch.object(cr.time, "monotonic", side_effect=[0, 0.1, 0.2]),
            patch.object(cr.time, "sleep"),
            patch.object(cr.os, "waitpid", side_effect=[(0, 0), (123, 0)]) as waitpid,
        ):
            self.assertEqual(cr._wait(123, 5), 0)
        self.assertEqual(waitpid.call_count, 2)

    def test_wait_expires_and_terminates(self):
        """Verifica wait expires and terminates."""
        with (
            patch.object(cr.time, "monotonic", side_effect=[0, 10]),
            patch.object(cr.os, "waitpid", return_value=(0, 0)),
            patch.object(cr, "_terminate", return_value=9) as terminate,
        ):
            self.assertEqual(cr._wait(123, 1), 9)
        terminate.assert_called_once_with(123)

    def test_collect_reads_until_eof(self):
        """Verifica collect reads until eof."""
        data = {10: [b"abc", b""]}
        selector = FakeSelector([10, 10])
        sink = []
        with (
            patch.object(cr.selectors, "DefaultSelector", return_value=selector),
            patch.object(cr.os, "read", side_effect=lambda fd, size: data[fd].pop(0)),
            patch.object(cr, "_close") as close,
        ):
            cr._collect({10: sink})
        self.assertEqual(sink, [b"abc"])
        close.assert_called_once_with(10)
        self.assertTrue(selector.closed)

    def test_collect_closes_on_error(self):
        """Verifica collect closes on error."""
        selector = FakeSelector([10])
        with (
            patch.object(cr.selectors, "DefaultSelector", return_value=selector),
            patch.object(cr.os, "read", side_effect=OSError("lettura fallita")),
            patch.object(cr, "_close") as close,
            self.assertRaises(OSError),
        ):
            cr._collect({10: []})
        close.assert_called_once_with(10)

    def test_validate_accepts_arguments(self):
        """Verifica validate accepts arguments."""
        cr._validate(["/bin/echo"], None, False)

    def test_validate_rejects_empty_argv(self):
        with self.assertRaises(ValueError):
            cr._validate([], None, False)

    def test_validate_rejects_relative_executable(self):
        with self.assertRaises(ValueError):
            cr._validate(["echo"], None, False)

    def test_validate_rejects_text_input_without_text(self):
        with self.assertRaises(TypeError):
            cr._validate(["/bin/echo"], "dati", False)

    def test_validate_rejects_invalid_input_type(self):
        with self.assertRaises(TypeError):
            cr._validate(["/bin/echo"], 42, True)

    def test_configure_streams_creates_pipes(self):
        pipes = iter([(40, 41), (42, 43)])
        actions = []
        readers = {}
        write_fds = []
        with (
            patch.object(cr.os, "pipe", side_effect=lambda: next(pipes)),
            patch.object(cr.os, "close") as close,
        ):
            out_read, err_read = cr._configure_streams(
                actions, readers, write_fds, None, None, True
            )
        self.assertEqual((out_read, err_read), (40, 42))
        self.assertEqual(write_fds, [41, 43])
        self.assertEqual(readers, {40: [], 42: []})
        self.assertEqual(len(actions), 2)
        close.assert_not_called()

    def test_configure_streams_handles_devnull_and_fd(self):
        actions = []
        with patch.object(cr.os, "pipe") as pipe:
            out_read, err_read = cr._configure_streams(
                actions, {}, [], cr.DEVNULL, 9, False
            )
        self.assertIsNone(out_read)
        self.assertIsNone(err_read)
        pipe.assert_not_called()
        self.assertEqual(actions[0][0], cr.os.POSIX_SPAWN_OPEN)
        self.assertEqual(actions[1], (cr.os.POSIX_SPAWN_DUP2, 9, 2))

    def test_spawn_uses_given_environment(self):
        with patch.object(cr.os, "posix_spawn", return_value=777) as spawn:
            result = cr._spawn(["/bin/echo"], [], {"A": "B"})
        self.assertEqual(result, 777)
        self.assertEqual(spawn.call_args.args[2], {"A": "B"})
        self.assertEqual(spawn.call_args.args[0], "/bin/echo")
        self.assertEqual(spawn.call_args.args[1], ["/bin/echo"])
        self.assertEqual(spawn.call_args.kwargs["file_actions"], [])

    def test_make_result_decodes_chunks(self):
        readers = {10: [b"ciao ", b"mondo"], 11: [b"errore"]}
        result = cr._make_result(["/bin/echo"], readers, 10, 11, 0)
        self.assertEqual(result.stdout, "ciao mondo")
        self.assertEqual(result.stderr, "errore")
        self.assertEqual(result.returncode, 0)

    def test_make_result_without_capture(self):
        readers = {10: [b"ciao"]}
        result = cr._make_result(["/bin/echo"], readers, None, None, 0)
        self.assertEqual(result.stdout, "")
        self.assertEqual(result.stderr, "")

    def test_run_with_capture_and_stdin(self):
        pipes = iter([(40, 41), (42, 43), (44, 45)])
        with (
            patch.object(cr.os, "pipe", side_effect=lambda: next(pipes)),
            patch.object(cr.os, "posix_spawn", return_value=777) as spawn,
            patch.object(cr.os, "waitpid", return_value=(777, 0)),
            patch.object(cr.os, "write") as write,
            patch.object(cr.os, "close"),
            patch.object(cr.threading, "Thread") as thread,
        ):
            result = cr.run(
                ["/bin/cat"], capture_output=True, text=True, input_data="dati"
            )
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.args, ["/bin/cat"])
        self.assertEqual(result.stdout, "")
        write.assert_called_once()
        spawn.assert_called_once()
        thread.assert_called_once()

    def test_run_raises_command_error(self):
        with (
            patch.object(cr.os, "posix_spawn", return_value=777),
            patch.object(cr.os, "waitpid", return_value=(777, 3 << 8)),
            self.assertRaises(cr.CommandError) as raised,
        ):
            cr.run(["/bin/false"], check=True)
        self.assertEqual(raised.exception.returncode, 3)

    def test_run_raises_command_timeout(self):
        with (
            patch.object(cr.os, "posix_spawn", return_value=777),
            patch.object(cr.os, "waitpid", return_value=(777, 15)),
            patch.object(cr.os, "waitstatus_to_exitcode", return_value=-15),
            self.assertRaises(cr.CommandTimeout) as raised,
        ):
            cr.run(["/bin/sleep"], timeout=1)
        self.assertEqual(raised.exception.seconds, 1)

    def test_run_closes_fds_when_spawn_fails(self):
        pipes = iter([(40, 41), (42, 43), (44, 45)])
        with (
            patch.object(cr.os, "pipe", side_effect=lambda: next(pipes)),
            patch.object(cr.os, "posix_spawn", side_effect=OSError("spawn failed")),
            patch.object(cr.os, "close") as close,
            self.assertRaises(OSError),
        ):
            cr.run(["/bin/cat"], capture_output=True, input_data=b"dati")
        closed = {call.args[0] for call in close.call_args_list}
        self.assertIn(40, closed)
        self.assertIn(42, closed)
        self.assertIn(45, closed)


@unittest.skipUnless(
    os.name == "posix" and os.path.exists("/bin/sh"), "serve una shell POSIX reale"
)
class CommandRunnerIntegrationTests(unittest.TestCase):
    """Esecuzione reale con /bin/sh, senza stub delle primitive POSIX."""

    def test_capture_output_real_process(self):
        result = cr.run(
            ["/bin/sh", "-c", "printf uscita; printf errore >&2; exit 3"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(result.returncode, 3)
        self.assertEqual(result.stdout, "uscita")
        self.assertEqual(result.stderr, "errore")

    def test_large_stdin_and_stdout_do_not_block(self):
        payload = b"x" * (4 * 1024 * 1024)
        result = cr.run(
            ["/bin/sh", "-c", "cat"],
            capture_output=True,
            input_data=payload,
            timeout=60,
        )
        self.assertEqual(result.returncode, 0)
        self.assertEqual(len(result.stdout), len(payload))


if __name__ == "__main__":
    unittest.main()
