"""Test di build image, run build, prompt e main."""

import os
import tempfile
import unittest
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar
from unittest.mock import patch

import command_runner as cr
import telegram_maker_multi as tm

FAILED = cr.CommandError(1, ["docker"])


@contextmanager
def in_temp_dir():
    """Esegue il blocco dentro una cartella temporanea, poi torna alla precedente."""
    previous = os.getcwd()
    with tempfile.TemporaryDirectory() as tmp:
        os.chdir(tmp)
        try:
            yield Path(tmp)
        finally:
            os.chdir(previous)


@dataclass
class FakeResult:
    """Risultato finto di run_command."""

    stdout: str = ""


def completed(stdout=""):
    """Risultato finto di run_command."""
    return FakeResult(stdout)


class TestBuildImage(unittest.TestCase):
    """Test della build dell'immagine Docker."""

    INFO: ClassVar[dict] = {"Size": 2 * 1024**3, "Created": "ieri"}

    def build(self, force=False, exists=True, build_error=None):
        """Esegue build_docker_image con Docker simulato."""
        with (
            patch("os.path.isdir", return_value=True),
            patch.object(tm, "docker_image_exists", return_value=exists),
            patch.object(tm, "get_docker_image_info", return_value=self.INFO),
            patch.object(tm, "_docker_build", side_effect=build_error) as docker_build,
            self.assertLogs(level="INFO"),
        ):
            return tm.build_docker_image(force_rebuild=force), docker_build

    def test_missing_dockerfile_dir(self):
        """Senza la cartella del Dockerfile la build non parte."""
        with in_temp_dir(), self.assertLogs(level="ERROR"):
            self.assertFalse(tm.build_docker_image())

    def test_existing_image_reused(self):
        """Un'immagine già presente non viene ricostruita."""
        result, docker_build = self.build()
        self.assertTrue(result)
        docker_build.assert_not_called()

    def test_force_rebuild(self):
        """Con force_rebuild l'immagine viene ricostruita."""
        result, docker_build = self.build(force=True)
        self.assertTrue(result)
        docker_build.assert_called_once_with(
            "tdesktop:centos_env", "tdesktop/Telegram/build/docker/centos_env"
        )

    def test_missing_image_built(self):
        """Un'immagine assente viene costruita."""
        result, docker_build = self.build(exists=False)
        self.assertTrue(result)
        docker_build.assert_called_once()

    def test_unreadable_image_rebuilt(self):
        """Un'immagine senza metadati viene ricostruita."""
        with (
            patch("os.path.isdir", return_value=True),
            patch.object(tm, "docker_image_exists", return_value=True),
            patch.object(tm, "get_docker_image_info", return_value=None),
            patch.object(tm, "_docker_build") as docker_build,
            self.assertLogs(level="INFO"),
        ):
            self.assertTrue(tm.build_docker_image())
        docker_build.assert_called_once()

    def test_build_fails(self):
        """Una build fallita restituisce False."""
        result, _ = self.build(exists=False, build_error=FAILED)
        self.assertFalse(result)

    def test_docker_build_command(self):
        """Il comando docker build usa tag e percorso indicati."""
        with (
            patch("os.path.isdir", return_value=True),
            patch.object(
                tm, "get_docker_image_info", return_value={"Size": 1, "Created": "oggi"}
            ),
            patch.object(tm, "run_command") as run,
            self.assertLogs(level="INFO"),
        ):
            self.assertTrue(tm.build_docker_image(force_rebuild=True))
        cmd = run.call_args.args[0]
        self.assertEqual(cmd[:2], ["docker", "build"])
        self.assertEqual(
            cmd[-3:],
            ["-t", "tdesktop:centos_env", "tdesktop/Telegram/build/docker/centos_env"],
        )


class TestRunBuild(unittest.TestCase):
    """Test della compilazione nel container."""

    @contextmanager
    def build_env(self, error=None):
        """Docker simulato per run_build; restituisce il comando e i log."""
        with (
            patch.object(tm, "run_command", side_effect=error) as run,
            patch.object(tm, "get_system_cpus", return_value=8),
            patch.object(tm, "verify_build_output", return_value=False),
            self.assertLogs(level="INFO") as logs,
        ):
            yield run, logs

    def test_invalid_credentials(self):
        """Credenziali non valide: nessun comando viene lanciato."""
        with self.build_env() as (run, _):
            result = tm.run_build("12; rm -rf /", "abcdef123456")
        self.assertFalse(result)
        run.assert_not_called()

    def test_command_and_limits(self):
        """Memoria, CPU e flag finiscono nel comando docker run."""
        options = tm.BuildOptions(
            memory_limit="8g", cpus="4", extra_flags="-DA=1 -DB=2"
        )
        with self.build_env() as (run, _):
            result = tm.run_build("12345", "abcdef123456", options)
        cmd = run.call_args.args[0]
        self.assertTrue(result)
        self.assertEqual(cmd[cmd.index("-m") + 1], "8g")
        self.assertEqual(cmd[cmd.index("--cpus") + 1], "4")
        self.assertIn("-DTDESKTOP_API_ID=12345", cmd)
        self.assertIn("-DTDESKTOP_API_HASH=abcdef123456", cmd)
        self.assertEqual(cmd[-2:], ["-DA=1", "-DB=2"])

    def test_credentials_masked(self):
        """Nei log compare solo il prefisso delle credenziali."""
        with self.build_env() as (_, logs):
            tm.run_build("12345", "abcdef123456")
            logged = "\n".join(logs.output)
        self.assertIn("API ID: 123***", logged)
        self.assertNotIn("12345", logged)
        self.assertNotIn("abcdef123456", logged)

    def test_docker_failure(self):
        """Un errore di docker run restituisce False."""
        with self.build_env(error=FAILED):
            result = tm.run_build("12345", "abcdef123456")
        self.assertFalse(result)


class TestPrompts(unittest.TestCase):
    """Test dei passaggi interattivi."""

    def test_download_source(self):
        """Risposta positiva: il sorgente viene clonato."""
        with (
            patch.object(tm, "ask_yes_no", return_value=True),
            patch.object(tm, "clone_telegram_source", return_value=True) as clone,
        ):
            tm.handle_source_download()
        clone.assert_called_once()

    def test_download_fails(self):
        """Clone fallito: uscita con codice 1."""
        with (
            patch.object(tm, "ask_yes_no", return_value=True),
            patch.object(tm, "clone_telegram_source", return_value=False),
            self.assertRaises(SystemExit),
        ):
            tm.handle_source_download()

    def test_patch_accounts(self):
        """Senza download si può cambiare il limite di account."""
        with (
            patch.object(tm, "ask_yes_no", side_effect=[False, True]),
            patch("builtins.input", return_value="7"),
            patch.object(tm, "modify_max_accounts", return_value=True) as modify,
        ):
            tm.handle_source_download()
        modify.assert_called_once_with("7")

    def test_patch_accounts_fails(self):
        """Modifica fallita: uscita con codice 1."""
        with (
            patch.object(tm, "ask_yes_no", side_effect=[False, True]),
            patch("builtins.input", return_value="x"),
            patch.object(tm, "modify_max_accounts", return_value=False),
            self.assertRaises(SystemExit),
        ):
            tm.handle_source_download()

    def test_nothing_to_do(self):
        """Due risposte negative non fanno nulla."""
        with (
            patch.object(tm, "ask_yes_no", return_value=False),
            patch.object(tm, "clone_telegram_source") as clone,
            patch.object(tm, "modify_max_accounts") as modify,
        ):
            tm.handle_source_download()
        clone.assert_not_called()
        modify.assert_not_called()

    def docker_build(self, answers, inputs):
        """Esegue handle_docker_build con risposte simulate."""
        options = tm.BuildOptions(memory_limit="4g", cpus="2", extra_flags="-DX=1")
        with (
            patch.object(tm, "build_docker_image", return_value=True),
            patch.object(tm, "ask_yes_no", side_effect=answers),
            patch("builtins.input", side_effect=inputs),
            patch.object(tm, "run_build", return_value=True) as run_build,
        ):
            tm.handle_docker_build(force_rebuild=False, options=options)
        return run_build

    def test_build_with_defaults(self):
        """Senza opzioni avanzate restano i valori della riga di comando."""
        run_build = self.docker_build([False, True], ["111", "hash"])
        run_build.assert_called_once_with(
            "111",
            "hash",
            tm.BuildOptions(memory_limit="4g", cpus="2", extra_flags="-DX=1"),
        )

    def test_advanced_options(self):
        """Le opzioni avanzate sostituiscono solo i valori digitati."""
        run_build = self.docker_build([True, True], ["111", "hash", "8g", "", ""])
        run_build.assert_called_once_with(
            "111",
            "hash",
            tm.BuildOptions(memory_limit="8g", cpus="2", extra_flags="-DX=1"),
        )

    def test_build_cancelled(self):
        """Senza conferma la build non parte."""
        with self.assertLogs(level="INFO"):
            run_build = self.docker_build([False, False], ["111", "hash"])
        run_build.assert_not_called()

    def test_image_build_fails(self):
        """Immagine non costruita: uscita con codice 1."""
        with (
            patch.object(tm, "build_docker_image", return_value=False),
            self.assertRaises(SystemExit),
        ):
            tm.handle_docker_build(force_rebuild=False, options=tm.BuildOptions())

    def test_build_fails(self):
        """Build fallita: uscita con codice 1."""
        with (
            patch.object(tm, "build_docker_image", return_value=True),
            patch.object(tm, "ask_yes_no", side_effect=[False, True]),
            patch("builtins.input", side_effect=["111", "hash"]),
            patch.object(tm, "run_build", return_value=False),
            self.assertRaises(SystemExit),
        ):
            tm.handle_docker_build(force_rebuild=False, options=tm.BuildOptions())


class TestMain(unittest.TestCase):
    """Test del flusso principale."""

    def run_main(self, answers, argv=("prog",)):
        """Esegue main con risposte simulate e passi sostituiti."""
        with (
            patch("sys.argv", list(argv)),
            patch.object(tm, "setup_logging", return_value="build.log"),
            patch.object(tm, "ask_yes_no", side_effect=answers),
            patch.object(tm, "install_dependencies") as install,
            patch.object(tm, "handle_source_download"),
            patch.object(tm, "handle_docker_build") as build,
            self.assertLogs(level="INFO"),
        ):
            tm.main()
        return install, build

    def test_full_flow(self):
        """Con due sì partono installazione e build con le opzioni date."""
        install, build = self.run_main(
            [True, True], ("prog", "--force-rebuild", "--memory", "8g", "--cpus", "6")
        )
        install.assert_called_once()
        build.assert_called_once_with(
            force_rebuild=True, options=tm.BuildOptions("8g", "6", "")
        )

    def test_everything_skipped(self):
        """Con due no non parte nulla."""
        install, build = self.run_main([False, False])
        install.assert_not_called()
        build.assert_not_called()


if __name__ == "__main__":
    unittest.main()
