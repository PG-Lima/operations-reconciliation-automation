from __future__ import annotations

import logging
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from src import robo_comparacao as robo


def _logger() -> logging.Logger:
    logger = logging.getLogger("robo2_monthly_tests")
    logger.handlers.clear()
    logger.addHandler(logging.NullHandler())
    return logger


def _write_movement_html(path: Path, dates: list[str]) -> None:
    frame = pd.DataFrame({
        "Contrato": [f"SYNTHETIC {index}" for index in range(len(dates))],
        "Data da Liberação": dates,
        "Situação do Arquivo": ["LIBERADO"] * len(dates),
        "Quantidade": [10] * len(dates),
        "Tipo da Carga": ["STANDARD"] * len(dates),
    })
    path.write_text(
        "<html><body>" + frame.to_html(index=False) + "</body></html>",
        encoding="utf-8",
    )


class WorkbookSelectionTests(unittest.TestCase):
    def test_greatest_release_date_wins_over_newer_file_modification(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            greatest_date = folder / "Planilha (1).xls"
            newest_mtime = folder / "Planilha (2).xls"
            _write_movement_html(greatest_date, ["27/11/2026", "28/11/2026"])
            _write_movement_html(newest_mtime, ["26/11/2026"])
            os.utime(greatest_date, (1_000_000_000, 1_000_000_000))
            os.utime(newest_mtime, (1_500_000_000, 1_500_000_000))

            chosen, rows, cutoff = robo.localizar_planilha_da_competencia(
                folder, date(2026, 11, 1), _logger()
            )

            self.assertEqual(chosen.name, "Planilha (1).xls")
            self.assertEqual(cutoff, date(2026, 11, 28))
            self.assertEqual(len(rows), 2)

    def test_file_modification_is_tie_breaker_for_equal_release_dates(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            older = folder / "Planilha (1).xls"
            newer = folder / "Planilha (2).xls"
            _write_movement_html(older, ["28/11/2026"])
            _write_movement_html(newer, ["27/11/2026", "28/11/2026"])
            os.utime(older, (1_000_000_000, 1_000_000_000))
            os.utime(newer, (1_500_000_000, 1_500_000_000))

            chosen, _, cutoff = robo.localizar_planilha_da_competencia(
                folder, date(2026, 11, 1), _logger()
            )

            self.assertEqual(chosen.name, "Planilha (2).xls")
            self.assertEqual(cutoff, date(2026, 11, 28))


class MonthlyReferenceSafetyTests(unittest.TestCase):
    def test_close_date_is_day_one_or_day_two_when_sunday(self) -> None:
        self.assertEqual(robo.data_fechamento_mensal(date(2026, 11, 15)), date(2026, 11, 2))
        self.assertEqual(robo.data_fechamento_mensal(date(2026, 12, 15)), date(2026, 12, 1))

    def test_catchup_promotes_once_and_does_not_repeat(self) -> None:
        logger = _logger()
        state = {"competence": date(2026, 10, 1), "promotions": 0}
        reference = pd.DataFrame({"empresa": ["SYNTHETIC CO"]})
        movements = pd.DataFrame({
            "empresa_movimento": ["SYNTHETIC CO"],
            "quantidade_liberada": [10.0],
            "dias_liberados": ["02, 28"],
            "registros_liberados": [2],
            "ultima_liberacao": [pd.Timestamp("2026-11-28")],
            "chave_empresa": ["SYNTHETIC CO"],
        })
        tabs = {"Menor": pd.DataFrame({"Empresa": ["SYNTHETIC CO"]})}
        metadata = {"data_corte": date(2026, 11, 28), "competencia": "11/2026"}

        with tempfile.TemporaryDirectory() as directory:
            workbook = Path(directory) / "Planilha (1).xls"
            workbook.write_text("synthetic fixture", encoding="utf-8")

            def load_reference(_logger):
                return reference, state["competence"]

            def promote(*_args, **_kwargs):
                state["competence"] = date(2026, 11, 1)
                state["promotions"] += 1

            with (
                patch.object(robo, "carregar_referencia", side_effect=load_reference),
                patch.object(
                    robo,
                    "localizar_planilha_da_competencia",
                    return_value=(workbook, pd.DataFrame({"fixture": [1]}), date(2026, 11, 28)),
                ),
                patch.object(robo, "consolidar_movimentacoes", return_value=movements),
                patch.object(robo, "montar_comparacao", return_value=(tabs, pd.DataFrame(), metadata)),
                patch.object(robo, "salvar_relatorio", return_value=Path(directory) / "report.xlsx"),
                patch.object(robo, "integrar_monday_criar_itens", return_value={"itens_criados": 0}),
                patch.object(robo, "salvar_referencia_da_competencia", side_effect=promote),
            ):
                _, competence = robo.avancar_referencia_ate_competencia_anterior(
                    Path(directory), date(2026, 12, 2), logger
                )
                self.assertEqual(competence, date(2026, 11, 1))
                _, competence = robo.avancar_referencia_ate_competencia_anterior(
                    Path(directory), date(2026, 12, 2), logger
                )

            self.assertEqual(competence, date(2026, 11, 1))
            self.assertEqual(state["promotions"], 1)

    def test_monday_failure_preserves_active_reference(self) -> None:
        logger = _logger()
        reference = pd.DataFrame({"empresa": ["SYNTHETIC CO"]})
        movements = pd.DataFrame({
            "empresa_movimento": ["SYNTHETIC CO"],
            "quantidade_liberada": [10.0],
            "dias_liberados": ["02, 28"],
            "registros_liberados": [2],
            "ultima_liberacao": [pd.Timestamp("2026-11-28")],
            "chave_empresa": ["SYNTHETIC CO"],
        })
        tabs = {"Menor": pd.DataFrame({"Empresa": ["SYNTHETIC CO"]})}
        metadata = {"data_corte": date(2026, 11, 28), "competencia": "11/2026"}

        with tempfile.TemporaryDirectory() as directory:
            workbook = Path(directory) / "Planilha (1).xls"
            workbook.write_text("synthetic fixture", encoding="utf-8")
            with (
                patch.object(
                    robo, "carregar_referencia",
                    return_value=(reference, date(2026, 10, 1)),
                ),
                patch.object(
                    robo, "localizar_planilha_da_competencia",
                    return_value=(workbook, pd.DataFrame({"fixture": [1]}), date(2026, 11, 28)),
                ),
                patch.object(robo, "consolidar_movimentacoes", return_value=movements),
                patch.object(robo, "montar_comparacao", return_value=(tabs, pd.DataFrame(), metadata)),
                patch.object(robo, "salvar_relatorio", return_value=Path(directory) / "report.xlsx"),
                patch.object(robo, "integrar_monday_criar_itens", return_value=None),
                patch.object(robo, "salvar_referencia_da_competencia") as promote,
            ):
                with self.assertRaisesRegex(RuntimeError, "integracao do Monday"):
                    robo.avancar_referencia_ate_competencia_anterior(
                        Path(directory), date(2026, 12, 7), logger
                    )
                promote.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
