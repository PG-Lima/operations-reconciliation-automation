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
    logger = logging.getLogger("robo2_public_tests")
    logger.handlers.clear()
    logger.addHandler(logging.NullHandler())
    return logger


def _reference(company: str, load_type: str, expected: float, days: str) -> dict:
    return {
        "empresa": company,
        "tipo_carga": load_type,
        "quantidade_esperada": expected,
        "dias_previstos": days,
        "chave_empresa": robo.normalizar_empresa(company),
        "chave_tipo_carga": robo.normalizar_texto(load_type),
    }


def _movement(company: str, load_type: str, quantity: float, released: str) -> dict:
    released_at = pd.Timestamp(released)
    return {
        "chave_empresa": robo.normalizar_empresa(company),
        "chave_tipo_carga": robo.normalizar_texto(load_type),
        "empresa_movimento": company,
        "tipo_carga": load_type,
        "quantidade_liberada": quantity,
        "dias_liberados": f"{released_at.day:02d}",
        "primeira_liberacao": released_at,
        "ultima_liberacao": released_at,
        "registros_liberados": 1,
    }


class NormalizationAndCalendarTests(unittest.TestCase):
    def test_company_normalization_ignores_accents_and_punctuation(self) -> None:
        self.assertEqual(
            robo.normalizar_empresa("  Ácme Serviços, S.A. "),
            robo.normalizar_empresa("ACME SERVICOS S A"),
        )

    def test_text_normalization_collapses_whitespace(self) -> None:
        self.assertEqual(robo.normalizar_texto("  Vale   Cesta "), "vale cesta")

    def test_brazilian_number_format_is_parsed(self) -> None:
        self.assertEqual(robo.converter_quantidade("1.234,50"), 1234.5)

    def test_release_days_are_sorted_and_deduplicated(self) -> None:
        self.assertEqual(robo.parse_dias("10, 02, 10, 35, 01"), [1, 2, 10])

    def test_next_month_handles_december(self) -> None:
        self.assertEqual(robo.proximo_mes(date(2026, 12, 1)), date(2027, 1, 1))

    def test_monthly_close_moves_day_one_only_when_it_is_sunday(self) -> None:
        self.assertEqual(robo.data_fechamento_mensal(date(2026, 11, 17)), date(2026, 11, 2))
        self.assertEqual(robo.data_fechamento_mensal(date(2026, 12, 17)), date(2026, 12, 1))


class CompanyAndLoadTypeReconciliationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.logger = _logger()

    def test_consolidates_by_company_and_load_type(self) -> None:
        releases = pd.DataFrame({
            "chave_empresa": ["SYNTHETIC CO"] * 3,
            "chave_tipo_carga": ["salary", "salary", "voucher"],
            "contrato": ["SYNTHETIC CO"] * 3,
            "tipo da carga": ["SALARY", "SALARY", "VOUCHER"],
            "quantidade_numerica": [10.0, 5.0, 8.0],
            "data_liberacao_dt": pd.to_datetime(
                ["2026-12-01", "2026-12-05", "2026-12-05"]
            ),
        })
        result = robo.consolidar_movimentacoes(releases, date(2026, 12, 10), self.logger)
        amounts = dict(zip(result["chave_tipo_carga"], result["quantidade_liberada"]))
        self.assertEqual(amounts, {"salary": 15.0, "voucher": 8.0})

    def test_salary_does_not_offset_voucher_for_same_company(self) -> None:
        reference = pd.DataFrame([
            _reference("SYNTHETIC CO", "SALARY", 20.0, "01"),
            _reference("SYNTHETIC CO", "VOUCHER", 10.0, "01"),
        ])
        movements = pd.DataFrame([
            _movement("SYNTHETIC CO", "SALARY", 15.0, "2026-12-01"),
            _movement("SYNTHETIC CO", "VOUCHER", 10.0, "2026-12-01"),
        ])
        tabs, new_loads, _ = robo.montar_comparacao(
            reference, movements, date(2026, 12, 2), self.logger,
            data_avaliacao=date(2026, 12, 2),
        )
        self.assertEqual(tabs["Menor"]["Tipo de Carga"].tolist(), ["SALARY"])
        self.assertEqual(tabs["Igual"]["Tipo de Carga"].tolist(), ["VOUCHER"])
        self.assertTrue(new_loads.empty)

    def test_last_scheduled_day_remains_waiting(self) -> None:
        reference = pd.DataFrame([_reference("SYNTHETIC CO", "VOUCHER", 10.0, "10")])
        movements = pd.DataFrame(columns=[
            "chave_empresa", "chave_tipo_carga", "empresa_movimento", "tipo_carga",
            "quantidade_liberada", "dias_liberados", "primeira_liberacao",
            "ultima_liberacao", "registros_liberados",
        ])
        tabs, _, metadata = robo.montar_comparacao(
            reference, movements, date(2026, 12, 10), self.logger,
            data_avaliacao=date(2026, 12, 10),
        )
        self.assertEqual(metadata["data_avaliacao"], date(2026, 12, 10))
        self.assertEqual(len(tabs["Aguardando"]), 1)
        self.assertEqual(len(tabs["Não pagou"]), 0)

    def test_unpaid_is_classified_after_deadline(self) -> None:
        reference = pd.DataFrame([_reference("SYNTHETIC CO", "VOUCHER", 10.0, "05")])
        movements = pd.DataFrame(columns=[
            "chave_empresa", "chave_tipo_carga", "empresa_movimento", "tipo_carga",
            "quantidade_liberada", "dias_liberados", "primeira_liberacao",
            "ultima_liberacao", "registros_liberados",
        ])
        tabs, _, _ = robo.montar_comparacao(
            reference, movements, date(2026, 12, 6), self.logger,
            data_avaliacao=date(2026, 12, 6),
        )
        self.assertEqual(len(tabs["Não pagou"]), 1)
        self.assertEqual(tabs["Não pagou"].iloc[0]["Quantidade liberada"], 0)

    def test_new_company_type_is_listed_as_new_load(self) -> None:
        reference = pd.DataFrame([_reference("SYNTHETIC CO", "SALARY", 10.0, "01")])
        movements = pd.DataFrame([_movement("SYNTHETIC CO", "VOUCHER", 4.0, "2026-12-03")])
        tabs, new_loads, _ = robo.montar_comparacao(
            reference, movements, date(2026, 12, 6), self.logger
        )
        self.assertIn("Novas cargas", tabs)
        self.assertEqual(new_loads.iloc[0]["Tipo de Carga"], "VOUCHER")

    def test_reference_with_missing_load_type_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workbook_path = Path(directory) / "reference.xlsx"
            frame = pd.DataFrame({
                "Empresa (Contrato)": ["SYNTHETIC CO"],
                "Tipo da Carga": [""],
                "Quantidade consolidada (nov/2026)": [10.0],
                "Dias de liberação observados": ["01"],
            })
            with pd.ExcelWriter(workbook_path, engine="openpyxl") as writer:
                frame.to_excel(
                    writer, sheet_name=robo.ABA_REFERENCIA, index=False, startrow=4
                )
            with patch.object(robo, "ARQUIVO_REFERENCIA", workbook_path):
                with self.assertRaisesRegex(ValueError, "empresa sem Tipo da Carga"):
                    robo.carregar_referencia(self.logger)


class MondaySafetyTests(unittest.TestCase):
    def test_active_dropdown_labels_are_normalized(self) -> None:
        column = {
            "type": "dropdown",
            "settings": {"labels": [
                {"id": 1, "label": "SALARY"},
                {"id": 2, "label": "INACTIVE", "is_deactivated": True},
            ]},
        }
        labels = robo._mapa_labels_coluna(column)
        self.assertEqual(labels["salary"], "SALARY")
        self.assertNotIn("inactive", labels)

    def test_dropdown_payload_uses_labels(self) -> None:
        column = {"type": "dropdown"}
        self.assertEqual(
            robo._valor_coluna_tipo_carga(column, "SALARY"),
            {"labels": ["SALARY"]},
        )

    def test_monday_integration_is_disabled_without_network_call(self) -> None:
        with (
            patch.object(robo, "MONDAY_CREATE_ITEMS_ENABLED", False),
            patch.object(robo, "monday_graphql") as graphql,
        ):
            result = robo.integrar_monday_criar_itens(
                {"Menor": pd.DataFrame()},
                {"competencia": "12/2026"},
                _logger(),
            )
        self.assertEqual(result, {"mode": "disabled", "created": 0, "skipped": 0})
        graphql.assert_not_called()

    def test_official_monday_endpoint_is_accepted(self) -> None:
        self.assertEqual(
            robo.validar_endpoint_monday("https://api.monday.com/v2"),
            "https://api.monday.com/v2",
        )

    def test_non_official_host_is_rejected_before_request(self) -> None:
        with (
            patch.object(robo, "MONDAY_API_URL", "https://example.invalid/v2"),
            patch.object(robo.urllib.request, "urlopen") as urlopen,
        ):
            with self.assertRaisesRegex(ValueError, "credenciais para"):
                robo.monday_graphql("synthetic-token", "query { me { id } }", {}, _logger())
        urlopen.assert_not_called()

    def test_plain_http_is_rejected_before_request(self) -> None:
        with (
            patch.object(robo, "MONDAY_API_URL", "http://api.monday.com/v2"),
            patch.object(robo.urllib.request, "urlopen") as urlopen,
        ):
            with self.assertRaisesRegex(ValueError, "credenciais para"):
                robo.monday_graphql("synthetic-token", "query { me { id } }", {}, _logger())
        urlopen.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
