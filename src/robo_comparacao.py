"""Operational load reconciliation robot - daily comparison and monthly reference close.

Fluxo operacional:
- localiza os arquivos Planilha* na pasta compartilhada Planilhas do OneDrive;
- na rotina diaria e no fechamento mensal, seleciona a planilha da competencia
  pela maior Data da Liberacao valida entre os registros LIBERADO;
  a data de modificacao desempata quando as datas de liberacao sao iguais;
- consolida quantidades por Contrato + Tipo da Carga e Data da Liberacao;
- compara os movimentos por empresa + tipo de carga e classifica cada combinacao;
- saves the report in the configured synced document-library folder;
- on the first day of each month, closes the previous competence before comparing the current one;
  se o dia 1 cair em domingo, o fechamento ocorre na segunda-feira, dia 2;
- se o computador estiver desligado na data prevista, o fechamento sera
  realizado na primeira execucao posterior;
- o fechamento gera o relatorio final e cria no Monday os itens Menor e Nao pagou,
  arquiva a referencia anterior e promove a consolidacao do mes anterior;
- a virada utiliza a planilha do mes anterior com a maior Data da Liberacao;
  nao exige movimento no ultimo dia calendario: dia 28, por exemplo,
  pode ser a maior data efetivamente registrada;
- se nao houver planilha valida para fechar o mes, a referencia principal e
  preservada e a comparacao da nova competencia nao prossegue.

  
O envio por e-mail nao faz parte do escopo desta versao. Os itens do Monday sao
criados para as classificacoes Menor e Nao pagou, por empresa + tipo de carga +
competencia. Para Menor, a coluna data da ultima carga recebe a ultima Data da
Liberacao; para Nao pagou, fica vazia ate haver liberacao. A coluna Tipo de Carga
recebe o tipo correspondente. A deduplicacao e feita por empresa + tipo +
competencia, exclusivamente no grupo configurado. Pagamentos posteriores atualizam
apenas o relatorio, sem alterar o item ja criado no Monday.
"""

from __future__ import annotations

# GUIA RAPIDO PARA MANUTENCAO
# 1) Ajustes de caminhos/competencias: consulte CONFIGURACAO e as funcoes OneDrive.
# 2) Regras de calculo: consulte CONSOLIDACAO E COMPARACAO antes de alterar classificacoes.
# 3) Virada mensal: mantenha a ordem de fechamento e a validacao da referencia.
# 4) Monday: validate the operator-owned board/group; never store tokens in code, JSON or logs.
# 5) Antes de publicar mudancas: compile, rode unittest e a simulacao isolada de fechamento.


import calendar
import getpass
import json
import logging
import os
import re
import shutil
import sys
import unicodedata
import urllib.error
import urllib.request
from urllib.parse import urlsplit
from datetime import date, datetime
from io import StringIO
from pathlib import Path
from typing import Any

import pandas as pd
from dotenv import load_dotenv
from openpyxl import load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side


# ============================================================
# CONFIGURACAO
# ============================================================

# A execução direta em src/ usa a raiz do checkout; o comando instalado usa
# o diretório de trabalho ou ROBO_PROJECT_ROOT, evitando escrever no site-packages.
CAMINHO_MODULO = Path(__file__).resolve()
PASTA_PROJETO = Path(
    os.getenv(
        "ROBO_PROJECT_ROOT",
        str(CAMINHO_MODULO.parent.parent if CAMINHO_MODULO.parent.name == "src" else Path.cwd()),
    )
).expanduser().resolve()
load_dotenv(PASTA_PROJETO / ".env")
PASTA_DADOS = PASTA_PROJETO / "dados"
PASTA_ENTRADA = PASTA_DADOS / "entrada_origem"
PASTA_REFERENCIAS = PASTA_DADOS / "referencias"
PASTA_HISTORICO_REFERENCIAS = PASTA_REFERENCIAS / "historico"
PASTA_LOGS = PASTA_PROJETO / "logs"
PASTA_RELATORIOS = PASTA_PROJETO / "relatorios"

NOME_PASTA_ORIGEM = os.getenv("SHARED_FOLDER_NAME", "Shared Operational Data").strip()
CAMINHO_REFERENCIA_CONFIGURADO = Path(
    os.getenv("REFERENCE_WORKBOOK_PATH", str(PASTA_REFERENCIAS / "active_reference.xlsx"))
).expanduser()
ARQUIVO_REFERENCIA = (
    CAMINHO_REFERENCIA_CONFIGURADO
    if CAMINHO_REFERENCIA_CONFIGURADO.is_absolute()
    else PASTA_PROJETO / CAMINHO_REFERENCIA_CONFIGURADO
).resolve()
ABA_REFERENCIA = "Referencia_Principal"
ABA_NOVAS_CARGAS = "Novas cargas"
LINHA_CABECALHO_REFERENCIA = 4  # linha 5 do Excel

PADRAO_ARQUIVO = re.compile(
    r"^Planilha(?:\s*\(\s*\d+\s*\)|\s*-\s*\d{4}-\d{2}-\d{2}T\d{6}(?:\.\d+)?)?\.(?:xls|xlsx|xlsm)$",
    re.IGNORECASE,
)

EXTENSOES_SUPORTADAS = (".xls", ".xlsx", ".xlsm")

# Monday: the destination board is configured by the operator. Authentication is local,
# sem armazenar o token no codigo e sem envia-lo para o log.
MONDAY_API_URL = os.getenv("MONDAY_API_URL", "https://api.monday.com/v2").strip()
MONDAY_API_VERSION = os.getenv("MONDAY_API_VERSION", "2026-10").strip()
# All board, group, and column identifiers belong to the operator's own workspace.
# The integration is disabled by default and fails closed until configured.
MONDAY_BOARD_ID = os.getenv("MONDAY_BOARD_ID", "").strip()
MONDAY_BOARD_NAME = os.getenv("MONDAY_BOARD_NAME", "").strip()
MONDAY_GROUP_TITLE = os.getenv("MONDAY_GROUP_TITLE", "").strip()
MONDAY_GROUP_ID = os.getenv("MONDAY_GROUP_ID", "").strip()
MONDAY_LAST_LOAD_DATE_COLUMN_ID = os.getenv("MONDAY_LAST_LOAD_DATE_COLUMN_ID", "").strip()
MONDAY_LOAD_TYPE_COLUMN_ID = os.getenv("MONDAY_LOAD_TYPE_COLUMN_ID", "").strip()
MONDAY_LOAD_TYPE_COLUMN_TITLE = os.getenv("MONDAY_LOAD_TYPE_COLUMN_TITLE", "Tipo de Carga").strip()
MONDAY_CREATE_ITEMS_ENABLED = os.getenv("MONDAY_CREATE_ITEMS_ENABLED", "false").strip().casefold() in {"1", "true", "yes", "on"}
MONDAY_KEYRING_SERVICE = "load-reconciliation-robot"
MONDAY_KEYRING_USERNAME = "monday_api_token"

MESES_PT = {
    1: "jan", 2: "fev", 3: "mar", 4: "abr", 5: "mai", 6: "jun",
    7: "jul", 8: "ago", 9: "set", 10: "out", 11: "nov", 12: "dez",
}

MESES_PT_NUM = {v: k for k, v in MESES_PT.items()
                }
MESES_PT_NOME = {
    1: "Janeiro",
    2: "Fevereiro",
    3: "Marco",
    4: "Abril",
    5: "Maio",
    6: "Junho",
    7: "Julho",
    8: "Agosto",
    9: "Setembro",
    10: "Outubro",
    11: "Novembro",
    12: "Dezembro",
}



COLUNAS_RELATORIO = [
    "Empresa",
    "Tipo de Carga",
    "Quantidade esperada",
    "Quantidade liberada",
    "Quantidade faltante",
    "Quantidade excedente",
    "Dias previstos",
    "Último dia previsto",
    "Dias liberados",
    "Primeira liberação",
    "Última liberação",
    "Registros liberados",
    "Situação",
    "Observação",
]

COLUNAS_NOVAS = [
    "Empresa",
    "Tipo de Carga",
    "Quantidade liberada",
    "Dias liberados",
    "Primeira liberação",
    "Última liberação",
    "Registros liberados",
    "Situação",
    "Observação",
]


# ============================================================
# LOG
# ============================================================

# CONFIGURACAO DE LOGS
# Cria a pasta de logs e registra cada execucao em dois destinos:
# arquivo diario (para auditoria posterior) e terminal (para acompanhamento).
# Retorna o logger compartilhado pelas demais etapas do robo.
def configurar_logs() -> logging.Logger:
    PASTA_LOGS.mkdir(parents=True, exist_ok=True)
    caminho = PASTA_LOGS / f"robo_comparacao_{datetime.now():%Y%m%d}.log"

    logger = logging.getLogger("robo_comparacao")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    formato = logging.Formatter(
        "%(asctime)s | %(levelname)s | %(message)s",
        datefmt="%d/%m/%Y %H:%M:%S",
    )

    arquivo = logging.FileHandler(caminho, encoding="utf-8")
    arquivo.setFormatter(formato)
    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(formato)
    logger.addHandler(arquivo)
    logger.addHandler(console)
    return logger


# ============================================================
# ONEDRIVE E SELECAO DA PLANILHA
# ============================================================

# DESCOBERTA DO ONEDRIVE
# Procura as raizes sincronizadas por variaveis de ambiente do OneDrive
# e tambem pelas pastas OneDrive* no perfil do usuario.
# Remove caminhos repetidos antes de devolver a lista de candidatos.
def obter_raizes_onedrive() -> list[Path]:
    candidatas: list[Path] = []
# O OneDrive corporativo pode expor sua raiz por variaveis diferentes conforme a maquina/conta.
    for variavel in ("OneDriveCommercial", "OneDrive", "OneDriveConsumer"):
        valor = os.environ.get(variavel)
        if valor and Path(valor).is_dir():
            candidatas.append(Path(valor))

    try:
        candidatas.extend(p for p in Path.home().glob("OneDrive*") if p.is_dir())
    except OSError:
        pass

    resultado: list[Path] = []
    vistos: set[str] = set()
    for raiz in candidatas:
        try:
            chave = os.path.normcase(str(raiz.resolve()))
        except OSError:
            chave = os.path.normcase(str(raiz))
        if chave not in vistos:
            vistos.add(chave)
            resultado.append(raiz)
    return resultado


# LOCALIZACAO DA BIBLIOTECA COMPARTILHADA
# Procura a pasta compartilhada configurada em cada raiz encontrada, incluindo um nivel
# adicional de subpastas. Interrompe com erro claro se nao houver sincronizacao.
def localizar_pasta_compartilhada(logger: logging.Logger) -> Path:
    for raiz in obter_raizes_onedrive():
        possibilidades = [raiz / NOME_PASTA_ORIGEM]
        try:
            possibilidades.extend(raiz.glob(f"*/{NOME_PASTA_ORIGEM}"))
        except OSError:
            pass

        for pasta in possibilidades:
            if pasta.is_dir():
                logger.info("Pasta sincronizada encontrada: %s", pasta)
                return pasta

    raise FileNotFoundError(
        f"Pasta '{NOME_PASTA_ORIGEM}' nao encontrada no OneDrive. "
        "Verifique se a biblioteca esta sincronizada neste computador."
    )


# SELECAO SIMPLES POR DATA DE MODIFICACAO
# Considera apenas arquivos com nome Planilha e extensao suportada.
# Seleciona o arquivo com maior data de modificacao; esta funcao e utilitaria
# e nao substitui o seletor por competencia usado no fluxo diario/mensal.
def localizar_planilha_mais_recente(pasta: Path, logger: logging.Logger) -> Path:
    arquivos: list[Path] = []
    for item in pasta.iterdir():
        if not item.is_file() or not PADRAO_ARQUIVO.match(item.name):
            continue
        try:
            if item.stat().st_size > 0:
                arquivos.append(item)
        except OSError as erro:
            logger.warning("Nao foi possivel consultar %s: %s", item.name, erro)

    if not arquivos:
        raise FileNotFoundError(
            "Nenhum arquivo com nome Planilha (numero) e extensao suportada foi encontrado."
        )

    selecionado = max(
        arquivos,
        key=lambda p: (p.stat().st_mtime_ns, p.name.casefold()),
    )
    modificado = datetime.fromtimestamp(selecionado.stat().st_mtime)
    logger.info("Arquivos candidatos encontrados: %d", len(arquivos))
    logger.info("Planilha mais recente: %s", selecionado.name)
    logger.info("Modificada em: %s", modificado.strftime("%d/%m/%Y %H:%M:%S"))
    return selecionado


# COPIA LOCAL DA FONTE
# Mantem uma copia de trabalho em dados/entrada_origem para rastreabilidade.
# A gravacao passa por arquivo temporario e os.replace para evitar deixar
# uma copia parcial se a operacao for interrompida.
def copiar_planilha(origem: Path, logger: logging.Logger) -> Path:
    PASTA_ENTRADA.mkdir(parents=True, exist_ok=True)
    destino = PASTA_ENTRADA / f"planilha_mais_recente{origem.suffix.lower()}"
# O arquivo temporario permite validar a copia antes de substituir a versao local anterior.
    temporario = destino.with_name(destino.stem + ".tmp" + destino.suffix)

    try:
        logger.info("Copiando a planilha mais recente para dados/entrada_origem...")
        shutil.copy2(origem, temporario)
        if temporario.stat().st_size == 0 or temporario.stat().st_size != origem.stat().st_size:
            raise RuntimeError("A copia local nao passou na verificacao de tamanho.")
        os.replace(temporario, destino)

        # Mantem somente a copia corrente gerenciada pelo robo.
        for ext in EXTENSOES_SUPORTADAS:
            alternativa = PASTA_ENTRADA / f"planilha_mais_recente{ext}"
            if alternativa != destino and alternativa.exists():
                alternativa.unlink()

        metadata = {
            "arquivo_origem": origem.name,
            "modificado_em": datetime.fromtimestamp(origem.stat().st_mtime).astimezone().isoformat(),
            "copiado_em": datetime.now().astimezone().isoformat(),
            "tamanho_bytes": destino.stat().st_size,
        }
        temp_meta = PASTA_ENTRADA / "planilha_mais_recente.tmp.json"
        temp_meta.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temp_meta, PASTA_ENTRADA / "planilha_mais_recente.json")

        logger.info("Copia local confirmada: %s", destino)
        return destino
    finally:
        if temporario.exists():
            temporario.unlink()


# ============================================================
# NORMALIZACAO E LEITURA
# ============================================================

# NORMALIZACAO GERAL DE TEXTO
# Padroniza caixa, acentos e espacos para comparacoes consistentes.
# O texto exibido no relatorio nao e alterado por esta funcao; ela gera chaves.
def normalizar_texto(valor: object) -> str:
    texto = str(valor or "").strip().casefold()
    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    texto = re.sub(r"\s+", " ", texto)
    return texto


# CHAVE DE COMPARACAO DA EMPRESA
# Remove pontuacao e padroniza o nome para cruzar referencia e movimentacoes
# mesmo quando existem diferencas de acentuacao, caixa ou espacos.
def normalizar_empresa(valor: object) -> str:
    texto = normalizar_texto(valor).upper()
    texto = re.sub(r"[^A-Z0-9]", " ", texto)
    return re.sub(r"\s+", " ", texto).strip()


# CONVERSAO NUMERICA
# Aceita valores numericos e textos no padrao brasileiro (por exemplo, 1.234,56).
# Valores vazios ou invalidos interrompem a leitura para evitar somas incorretas.
def converter_quantidade(valor: object) -> float:
    if pd.isna(valor):
        raise ValueError("Quantidade vazia encontrada em registro LIBERADO.")
    if isinstance(valor, (int, float)) and not isinstance(valor, bool):
        return float(valor)

    texto = str(valor).strip().replace(" ", "")
    if not texto:
        raise ValueError("Quantidade vazia encontrada em registro LIBERADO.")

    if "," in texto:
        # Formato brasileiro: 1.234,56 -> 1234.56; 12,0 -> 12.0
        texto = texto.replace(".", "").replace(",", ".")
    numero = pd.to_numeric(texto, errors="coerce")
    if pd.isna(numero):
        raise ValueError(f"Quantidade invalida encontrada: {valor!r}")
    return float(numero)


# LEITURA E VALIDACAO DA PLANILHA DE MOVIMENTACOES
# Detecta exportacoes HTML do Excel mesmo quando usam extensao .xls;
# para arquivos Excel binarios/modernos, seleciona xlrd ou openpyxl.
# Depois valida as colunas, mantem apenas LIBERADO e converte quantidade/data.
# A linha Total e registros sem contrato sao descartados antes da consolidacao.
def ler_planilha_movimentacoes(arquivo: Path, logger: logging.Logger) -> pd.DataFrame:
    bruto = arquivo.read_bytes()
    inicio = bruto[:1000].lstrip().lower()

    if (
        inicio.startswith(b"<html")
        or inicio.startswith(b"<!doctype html")
        or b"urn:schemas-microsoft-com:office:excel" in inicio
    ):
        texto = bruto.decode("utf-8-sig", errors="replace")
        tabelas = pd.read_html(
            StringIO(texto), flavor="lxml", header=0, keep_default_na=False
        )
        if not tabelas:
            raise ValueError("O arquivo HTML do Excel nao contem tabela legivel.")
        df = tabelas[0]
        logger.info("Formato detectado: HTML do Excel (.xls com conteudo HTML).")
    else:
        extensao = arquivo.suffix.lower()
        if extensao == ".xls":
            df = pd.read_excel(arquivo, engine="xlrd")
        elif extensao in (".xlsx", ".xlsm"):
            df = pd.read_excel(arquivo, engine="openpyxl")
        else:
            raise ValueError(f"Formato nao suportado: {extensao}")
        logger.info("Formato detectado: arquivo Excel.")

# O mapa permite localizar colunas mesmo quando a planilha varia acentos/caixa no cabecalho.
    mapa = {normalizar_texto(coluna): coluna for coluna in df.columns}
    obrigatorias = [
        "contrato",
        "data da liberacao",
        "situacao do arquivo",
        "tipo da carga",
        "quantidade",
    ]
    faltantes = [coluna for coluna in obrigatorias if coluna not in mapa]
    if faltantes:
        raise ValueError(
            f"Colunas obrigatorias ausentes: {faltantes}. Colunas lidas: {list(df.columns)}"
        )

    renomear = {mapa[chave]: chave for chave in obrigatorias}
    df = df.rename(columns=renomear).copy()

    # Apenas registros efetivamente liberados. A linha Total fica de fora.
    df["situacao do arquivo"] = df["situacao do arquivo"].astype(str).str.strip().str.upper()
    liberados = df.loc[df["situacao do arquivo"].eq("LIBERADO")].copy()
    logger.info("Linhas lidas na tabela (incluindo resumo): %d", len(df))
    logger.info("Registros com situacao LIBERADO: %d", len(liberados))

    liberados["contrato"] = liberados["contrato"].astype(str).str.strip()
    liberados = liberados[
        liberados["contrato"].ne("")
        & liberados["contrato"].str.casefold().ne("nan")
        & liberados["contrato"].str.casefold().ne("total")
    ].copy()

    liberados["chave_empresa"] = liberados["contrato"].map(normalizar_empresa)
    if liberados["chave_empresa"].eq("").any():
        raise ValueError("Existem registros LIBERADO sem nome de Contrato.")

    liberados["quantidade_numerica"] = liberados["quantidade"].apply(converter_quantidade)
    liberados["data_liberacao_dt"] = pd.to_datetime(
        liberados["data da liberacao"], dayfirst=True, errors="coerce"
    )
    if liberados["data_liberacao_dt"].isna().any():
        amostras = liberados.loc[
            liberados["data_liberacao_dt"].isna(), "data da liberacao"
        ].head(5).tolist()
        raise ValueError(f"Datas de liberacao invalidas em registros LIBERADO: {amostras}")

    liberados["tipo da carga"] = liberados["tipo da carga"].astype(str).str.strip()
    tipos_vazios = liberados["tipo da carga"].eq("") | liberados["tipo da carga"].str.casefold().isin({"nan", "none"})
    if tipos_vazios.any():
        empresas = liberados.loc[tipos_vazios, "contrato"].head(5).tolist()
        raise ValueError(
            "Existem registros LIBERADO sem Tipo da Carga. "
            f"Exemplos de empresas: {empresas}"
        )
    liberados["chave_tipo_carga"] = liberados["tipo da carga"].map(normalizar_texto)
    if liberados["chave_tipo_carga"].eq("").any():
        raise ValueError("Existem registros LIBERADO com Tipo da Carga inválido.")

    return liberados


# LEITURA DA REFERENCIA PRINCIPAL
# Abre a aba configurada, localiza as colunas por prefixo e normaliza os nomes.
# A competencia e extraida do titulo da coluna Quantidade consolidada (mes/ano).
# Tambem detecta empresas duplicadas apos normalizacao para evitar cruzamentos ambiguos.
def carregar_referencia(logger: logging.Logger) -> tuple[pd.DataFrame, date | None]:
    """Carrega a referência mensal no grão empresa + tipo de carga."""
    if not ARQUIVO_REFERENCIA.exists():
        raise FileNotFoundError(
            f"Referencia principal nao encontrada: {ARQUIVO_REFERENCIA}"
        )

    ref = pd.read_excel(
        ARQUIVO_REFERENCIA,
        sheet_name=ABA_REFERENCIA,
        header=LINHA_CABECALHO_REFERENCIA,
        engine="openpyxl",
    )
    mapa = {normalizar_texto(coluna): coluna for coluna in ref.columns}

    coluna_empresa = next(
        (original for normalizada, original in mapa.items() if normalizada.startswith("empresa")),
        None,
    )
    coluna_tipo = next(
        (original for normalizada, original in mapa.items() if normalizada.startswith("tipo da carga")),
        None,
    )
    coluna_qtd = next(
        (original for normalizada, original in mapa.items() if normalizada.startswith("quantidade consolidada")),
        None,
    )
    coluna_dias = next(
        (original for normalizada, original in mapa.items() if normalizada.startswith("dias de liberacao observados")),
        None,
    )
    coluna_carteira = next(
        (original for normalizada, original in mapa.items() if normalizada.startswith("carteira")),
        None,
    )

    if not coluna_empresa or not coluna_tipo or not coluna_qtd or not coluna_dias:
        raise ValueError(
            "A referência precisa conter Empresa, Tipo da Carga, Quantidade consolidada "
            "e Dias de liberação observados. A referência antiga agrupada somente por empresa "
            "não pode ser usada para comparar tipo por tipo."
        )

    colunas = [coluna_empresa, coluna_tipo, coluna_qtd, coluna_dias]
    if coluna_carteira:
        colunas.append(coluna_carteira)
    ref = ref[colunas].copy()
    nomes = ["empresa", "tipo_carga", "quantidade_esperada", "dias_previstos"]
    if coluna_carteira:
        nomes.append("carteira")
    ref.columns = nomes

    # Preserve missing cells explicitly before normalizing text. In newer
    # pandas versions, astype(str) can preserve missing values as <NA>, so
    # checking only for the literal text "nan" is not sufficient.
    ref["empresa"] = ref["empresa"].astype("string").fillna("").str.strip()
    ref["tipo_carga"] = ref["tipo_carga"].astype("string").fillna("").str.strip()
    ref = ref[
        ref["empresa"].ne("")
        & ref["empresa"].str.casefold().ne("nan")
        & ref["empresa"].str.casefold().ne("total")
    ].copy()

    tipos_invalidos = (
        ref["tipo_carga"].eq("")
        | ref["tipo_carga"].str.casefold().isin({"nan", "none", "<na>"})
    )
    if tipos_invalidos.any():
        empresas = ref.loc[tipos_invalidos, "empresa"].head(10).tolist()
        raise ValueError(
            "A referência contém empresa sem Tipo da Carga. "
            f"Exemplos: {empresas}. A comparação foi interrompida para evitar somar tipos diferentes."
        )

    ref["chave_empresa"] = ref["empresa"].map(normalizar_empresa)
    ref["chave_tipo_carga"] = ref["tipo_carga"].map(normalizar_texto)
    ref["quantidade_esperada"] = pd.to_numeric(ref["quantidade_esperada"], errors="coerce")

    invalidas = ref["quantidade_esperada"].isna() | ref["chave_empresa"].eq("") | ref["chave_tipo_carga"].eq("")
    if invalidas.any():
        raise ValueError("A referência contém quantidade ou chave empresa/tipo inválida.")

    duplicadas = ref.duplicated(subset=["chave_empresa", "chave_tipo_carga"], keep=False)
    if duplicadas.any():
        exemplos = ref.loc[duplicadas, ["empresa", "tipo_carga"]].drop_duplicates().head(10).to_dict("records")
        raise ValueError(
            "A referência contém combinações empresa + tipo duplicadas após normalização: "
            f"{exemplos}"
        )

    ref_competencia = None
    match = re.search(r"\(([a-z]{3})/(\d{4})\)", normalizar_texto(coluna_qtd))
    if match:
        mes_txt, ano_txt = match.groups()
        mes_num = MESES_PT_NUM.get(mes_txt[:3])
        if mes_num:
            ref_competencia = date(int(ano_txt), mes_num, 1)

    if coluna_carteira is None:
        ref["carteira"] = ""

    logger.info(
        "Referencia carregada: %d combinacoes empresa + tipo de carga.", len(ref)
    )
    logger.info("Coluna de quantidade esperada: %s", coluna_qtd)
    if ref_competencia:
        logger.info(
            "Competencia da referencia identificada: %02d/%04d",
            ref_competencia.month, ref_competencia.year,
        )
    return ref, ref_competencia




# ============================================================
# CONSOLIDACAO E COMPARACAO
# ============================================================

# INTERPRETACAO DOS DIAS PREVISTOS
# Extrai numeros de uma celula textual, elimina dias fora de 1 a 31 e ordena sem repeticao.
def parse_dias(valor: object) -> list[int]:
    encontrados = re.findall(r"\d{1,2}", str(valor or ""))
    dias = sorted({int(item) for item in encontrados if 1 <= int(item) <= 31})
    return dias


# CALCULO DE COMPETENCIA
# Retorna o primeiro dia do mes seguinte, incluindo a transicao dezembro/janeiro.
def proximo_mes(data: date) -> date:
    if data.month == 12:
        return date(data.year + 1, 1, 1)
    return date(data.year, data.month + 1, 1)


# DATA DE CORTE REAL
# Define o corte pela maior Data da Liberacao valida dos registros LIBERADO.
# Quando uma competencia e informada, rejeita dados cujo maior dia pertença a outro mes.
def obter_data_corte_por_liberacao(
    liberados: pd.DataFrame,
    logger: logging.Logger,
    competencia_esperada: date | None = None,
) -> date:
    """Usa a maior Data da Liberação válida como corte real dos dados.

    A data de modificação do arquivo serve apenas para escolher qual arquivo
    Planilha* é o mais recente. O conteúdo da planilha determina o corte da
    comparação.
    """
    if liberados.empty or "data_liberacao_dt" not in liberados.columns:
        raise ValueError(
            "A planilha nao possui registros LIBERADO com Data da Liberacao valida; "
            "nao e possivel determinar a data de corte."
        )

    datas_validas = pd.to_datetime(
        liberados["data_liberacao_dt"], errors="coerce"
    ).dropna()
    if datas_validas.empty:
        raise ValueError(
            "Nenhuma Data da Liberacao valida foi encontrada nos registros LIBERADO."
        )

    data_corte = datas_validas.max().date()
    if competencia_esperada is not None and (
        data_corte.year, data_corte.month
    ) != (competencia_esperada.year, competencia_esperada.month):
        raise ValueError(
            "A maior Data da Liberacao encontrada nao pertence a competencia esperada. "
            f"Maior data: {data_corte:%d/%m/%Y}; "
            f"competencia esperada: {competencia_esperada:%m/%Y}. "
            "A referencia nao sera alterada."
        )

    logger.info(
        "Data de corte definida pela maior Data da Liberacao valida: %s",
        data_corte.strftime("%d/%m/%Y"),
    )
    return data_corte


# CONSOLIDACAO MENSAL POR EMPRESA + TIPO DE CARGA
# Filtra o intervalo do primeiro dia da competencia ate o corte e agrega cada tipo separadamente.
# A coluna Mes da Carga nao determina a competencia; vale Data da Liberacao.
def consolidar_movimentacoes(
    liberados: pd.DataFrame,
    data_corte: date,
    logger: logging.Logger,
) -> pd.DataFrame:
    """Soma quantidades por empresa + tipo de carga na competência."""
    inicio_mes = date(data_corte.year, data_corte.month, 1)
    corte_ts = pd.Timestamp(data_corte)
    inicio_ts = pd.Timestamp(inicio_mes)

    atual = liberados.loc[
        (liberados["data_liberacao_dt"] >= inicio_ts)
        & (liberados["data_liberacao_dt"] <= corte_ts)
    ].copy()

    colunas_vazias = [
        "chave_empresa", "chave_tipo_carga", "empresa_movimento", "tipo_carga",
        "quantidade_liberada", "dias_liberados", "primeira_liberacao",
        "ultima_liberacao", "registros_liberados",
    ]
    if atual.empty:
        logger.warning("Nenhuma liberacao encontrada na competencia ate a data de corte.")
        return pd.DataFrame(columns=colunas_vazias)

    atual["dia_liberacao"] = atual["data_liberacao_dt"].dt.day
    agregado = atual.groupby(
        ["chave_empresa", "chave_tipo_carga"], as_index=False, sort=True
    ).agg(
        empresa_movimento=("contrato", "first"),
        tipo_carga=("tipo da carga", "first"),
        quantidade_liberada=("quantidade_numerica", "sum"),
        primeira_liberacao=("data_liberacao_dt", "min"),
        ultima_liberacao=("data_liberacao_dt", "max"),
        registros_liberados=("quantidade_numerica", "size"),
        dias_liberados=("dia_liberacao", lambda valores: ", ".join(f"{d:02d}" for d in sorted(set(valores)))),
    )

    logger.info("Competencia analisada: %02d/%04d", data_corte.month, data_corte.year)
    logger.info(
        "Periodo de liberacao: %s a %s",
        inicio_mes.strftime("%d/%m/%Y"), data_corte.strftime("%d/%m/%Y"),
    )
    logger.info("Combinacoes empresa + tipo com movimento: %d", len(agregado))
    logger.info("Empresas distintas com movimento: %d", agregado["chave_empresa"].nunique())
    logger.info("Quantidade total liberada no periodo: %.2f", agregado["quantidade_liberada"].sum())
    return agregado




# COMPARACAO ENTRE REFERENCIA E MOVIMENTACOES
# Cruza cada combinacao empresa + tipo da referencia com a mesma combinacao do mes atual.
# A classificacao respeita o ultimo dia previsto: antes/dele permanece Aguardando;
# depois do prazo, o resultado passa a Menor, Igual, Maior ou Nao pagou.
# Combinacoes empresa + tipo inexistentes na referencia sao separadas na aba Novas cargas.
def montar_comparacao(
    referencia: pd.DataFrame,
    movimentos: pd.DataFrame,
    data_corte: date,
    logger: logging.Logger,
    data_avaliacao: date | None = None,
) -> tuple[dict[str, pd.DataFrame], pd.DataFrame, dict[str, Any]]:
    """Compara cada combinação empresa + tipo de carga separadamente."""
    data_avaliacao = data_avaliacao or data_corte
    movimentos_para_merge = movimentos.rename(
        columns={"tipo_carga": "tipo_carga_movimento"}
    )
    cruzamento = referencia.merge(
        movimentos_para_merge,
        on=["chave_empresa", "chave_tipo_carga"],
        how="left",
        validate="one_to_one",
    )

    cruzamento["quantidade_liberada"] = pd.to_numeric(
        cruzamento["quantidade_liberada"], errors="coerce"
    ).fillna(0.0)
    cruzamento["dias_liberados"] = cruzamento["dias_liberados"].fillna("")
    cruzamento["registros_liberados"] = pd.to_numeric(
        cruzamento["registros_liberados"], errors="coerce"
    ).fillna(0).astype(int)
    cruzamento["primeira_liberacao"] = pd.to_datetime(
        cruzamento["primeira_liberacao"], errors="coerce"
    )
    cruzamento["ultima_liberacao"] = pd.to_datetime(
        cruzamento["ultima_liberacao"], errors="coerce"
    )

    linhas_por_status: dict[str, list[dict[str, Any]]] = {
        "Aguardando": [],
        "Menor": [],
        "Igual": [],
        "Maior": [],
        "Não pagou": [],
    }

    for _, linha in cruzamento.iterrows():
        esperado_val = linha["quantidade_esperada"]
        esperado = float(esperado_val) if pd.notna(esperado_val) else None
        liberado = float(linha["quantidade_liberada"] or 0)
        dias = parse_dias(linha["dias_previstos"])
        ultimo_dia_mes = calendar.monthrange(data_corte.year, data_corte.month)[1]
        dias_efetivos = sorted({min(d, ultimo_dia_mes) for d in dias})
        ultimo_dia = max(dias_efetivos) if dias_efetivos else None
        data_limite = (
            date(data_corte.year, data_corte.month, ultimo_dia)
            if ultimo_dia is not None else None
        )
        dias_texto = ", ".join(f"{d:02d}" for d in dias)
        dias_liberados = str(linha["dias_liberados"] or "")
        empresa_nome = str(linha["empresa"])
        tipo_nome = str(linha["tipo_carga"])

        observacao = ""
        if esperado is None or esperado < 0 or not dias:
            situacao = "Aguardando"
            observacao = "Revisar referência: quantidade esperada ou dias previstos ausentes/inválidos."
        elif data_limite is not None and data_avaliacao <= data_limite:
            situacao = "Aguardando"
            dias_futuros = [
                d for d in dias_efetivos
                if date(data_corte.year, data_corte.month, d) > data_avaliacao
            ]
            if dias_futuros:
                observacao = "Ainda há dia(s) previsto(s) por ocorrer: " + ", ".join(f"{d:02d}" for d in dias_futuros)
            elif data_avaliacao == data_limite:
                observacao = "Último dia previsto é hoje; a comparação será feita a partir do próximo dia."
            else:
                observacao = "Aguardando o encerramento do último dia previsto."
            if liberado > esperado:
                observacao += (
                    f" A quantidade já está {liberado - esperado:g} acima da referência, "
                    "mas a classificação continuará Aguardando até o dia seguinte "
                    "ao último dia previsto; depois será classificada como Maior."
                )
        else:
            if abs(liberado - esperado) < 1e-9:
                situacao = "Igual"
                observacao = "Quantidade liberada igual à referência para este tipo de carga."
            elif liberado > esperado:
                situacao = "Maior"
                observacao = "Quantidade acima da referência deste tipo; registrar para a próxima referência mensal, sem alterar a atual."
            elif liberado == 0:
                situacao = "Não pagou"
                observacao = "Prazo encerrado e nenhuma liberação deste tipo encontrada na competência."
            else:
                situacao = "Menor"
                observacao = "Prazo encerrado e quantidade deste tipo abaixo da referência."

        faltante = max((esperado or 0) - liberado, 0)
        excedente = max(liberado - (esperado or 0), 0)
        registro = {
            "Empresa": empresa_nome,
            "Tipo de Carga": tipo_nome,
            "Quantidade esperada": esperado,
            "Quantidade liberada": liberado,
            "Quantidade faltante": faltante,
            "Quantidade excedente": excedente,
            "Dias previstos": dias_texto,
            "Último dia previsto": data_limite,
            "Dias liberados": dias_liberados,
            "Primeira liberação": linha["primeira_liberacao"],
            "Última liberação": linha["ultima_liberacao"],
            "Registros liberados": int(linha["registros_liberados"]),
            "Situação": situacao,
            "Observação": observacao,
        }
        linhas_por_status[situacao].append(registro)

    abas = {
        nome: pd.DataFrame(linhas, columns=COLUNAS_RELATORIO)
        for nome, linhas in linhas_por_status.items()
    }

    pares_referencia = set(zip(referencia["chave_empresa"], referencia["chave_tipo_carga"]))
    mascara_novas = [
        (empresa, tipo) not in pares_referencia
        for empresa, tipo in zip(movimentos["chave_empresa"], movimentos["chave_tipo_carga"])
    ]
    novas = movimentos.loc[mascara_novas].copy()
    if novas.empty:
        novas_df = pd.DataFrame(columns=COLUNAS_NOVAS)
    else:
        novas_df = pd.DataFrame({
            "Empresa": novas["empresa_movimento"],
            "Tipo de Carga": novas["tipo_carga"],
            "Quantidade liberada": novas["quantidade_liberada"],
            "Dias liberados": novas["dias_liberados"],
            "Primeira liberação": novas["primeira_liberacao"],
            "Última liberação": novas["ultima_liberacao"],
            "Registros liberados": novas["registros_liberados"],
            "Situação": "Sem referência",
            "Observação": "Combinação empresa + tipo de carga não consta na referência vigente. Não comparada.",
        }).sort_values(["Empresa", "Tipo de Carga"], kind="stable")

    abas[ABA_NOVAS_CARGAS] = novas_df
    totais_status = {
        nome: len(df) for nome, df in abas.items() if nome != ABA_NOVAS_CARGAS
    }
    pares_movimento_referenciados = [
        (empresa, tipo) in pares_referencia
        for empresa, tipo in zip(movimentos["chave_empresa"], movimentos["chave_tipo_carga"])
    ]
    movimentos_referenciados = movimentos.loc[pares_movimento_referenciados] if not movimentos.empty else movimentos

    metadata = {
        "data_corte": data_corte,
        "data_avaliacao": data_avaliacao,
        "competencia": f"{data_corte.month:02d}/{data_corte.year}",
        "empresas_referencia": len(referencia),  # compatibilidade: agora representa combinações empresa + tipo
        "empresas_com_movimento": int((cruzamento["registros_liberados"] > 0).sum()),
        "empresas_sem_movimento": int((cruzamento["registros_liberados"] == 0).sum()),
        "novas_cargas": len(novas_df),  # combinacoes novas de empresa + tipo
        "total_combinacoes_com_movimento": int(len(movimentos)),
        "empresas_distintas_referencia": int(referencia["chave_empresa"].nunique()),
        "empresas_distintas_movimento": int(movimentos["chave_empresa"].nunique()) if not movimentos.empty else 0,
        "total_liberado": float(movimentos["quantidade_liberada"].sum()) if not movimentos.empty else 0.0,
        "total_liberado_referenciadas": float(movimentos_referenciados["quantidade_liberada"].sum()) if not movimentos_referenciados.empty else 0.0,
        "total_liberado_novas": float(novas["quantidade_liberada"].sum()) if not novas.empty else 0.0,
        "totais_status": totais_status,
    }

    logger.info("Resultado por combinação empresa + tipo: %s", totais_status)
    logger.info("Combinações sem referência: %d", len(novas_df))
    return abas, novas_df, metadata




# ============================================================
# REFERENCIA: VALIDACAO DA COMPETENCIA
# ============================================================

# VALIDACAO DE CONSISTENCIA ENTRE COMPETENCIAS
# Confirma que a referencia utilizada corresponde ao mes imediatamente anterior
# ao mes dos dados. Em caso de divergencia, interrompe a comparacao.
def validar_competencia_referencia(ref_competencia: date | None, data_corte: date, logger: logging.Logger) -> None:
    if ref_competencia is None:
        logger.warning(
            "Nao consegui identificar a competencia no cabecalho da quantidade da referencia. "
            "A validacao automatica da referencia foi ignorada."
        )
        return

    competencia_esperada = date(data_corte.year, data_corte.month, 1)
    if data_corte.month == 1:
        competencia_esperada = date(data_corte.year - 1, 12, 1)
    else:
        competencia_esperada = date(data_corte.year, data_corte.month - 1, 1)

    if ref_competencia != competencia_esperada:
        raise ValueError(
            "A referencia nao corresponde ao mes imediatamente anterior. "
            f"Referencia: {MESES_PT[ref_competencia.month]}/{ref_competencia.year}; "
            f"planilha atual: {MESES_PT[data_corte.month]}/{data_corte.year}; "
            f"esperado: {MESES_PT[competencia_esperada.month]}/{competencia_esperada.year}. "
            "Confira a referencia antes de comparar."
        )
    logger.info("Referencia validada como competencia imediatamente anterior.")


# ============================================================
# REFERENCIA MENSAL AUTOMATICA (VIRADA DE COMPETENCIA)
# ============================================================

# CALCULO DO MES ANTERIOR
# Utilizado para determinar qual competencia precisa estar consolidada na referencia.
def mes_anterior(data: date) -> date:
    if data.month == 1:
        return date(data.year - 1, 12, 1)
    return date(data.year, data.month - 1, 1)


# REGRA DO CALENDARIO DE FECHAMENTO
# Fecha no dia 1; quando o dia 1 cai em domingo, usa segunda-feira, dia 2.
def data_fechamento_mensal(referencia_data: date) -> date:
    """Fecha no dia 1; se cair em domingo, fecha na segunda-feira."""
    primeiro_dia = date(referencia_data.year, referencia_data.month, 1)

    if primeiro_dia.weekday() == 6:  # domingo
        return date(referencia_data.year, referencia_data.month, 2)

    return primeiro_dia

# SELECAO DA PLANILHA POR COMPETENCIA
# Le e valida cada arquivo candidato e calcula a maior Data da Liberacao do mes desejado.
# Na virada mensal, criterio=data_liberacao prioriza o maior dia de conteudo;
# a modificacao do arquivo desempata. Na rotina diaria, criterio=modificacao
# prioriza a ultima versao alterada entre arquivos que contenham dados da competencia.
# Se algum candidato nao puder ser avaliado, falha de forma conservadora e nao fecha a referencia.
def localizar_planilha_da_competencia(
    pasta: Path,
    competencia: date,
    logger: logging.Logger,
    criterio: str = "data_liberacao",
) -> tuple[Path, pd.DataFrame, date]:
    """Seleciona uma Planilha* da competencia com criterio explicito.

    criterio='data_liberacao': usa a maior Data da Liberacao; modificacao
    desempata. E o criterio da virada mensal.
    criterio='modificacao': usa a ultima modificacao entre arquivos que
    contenham dados da competencia; e o criterio da rotina diaria.
    """
    if criterio not in {"data_liberacao", "modificacao"}:
        raise ValueError(f"Criterio de selecao desconhecido: {criterio}")
    candidatas: list[tuple[date, int, str, Path, pd.DataFrame]] = []
    arquivos = sorted(
        (item for item in pasta.iterdir()
         if item.is_file() and PADRAO_ARQUIVO.match(item.name)),
        key=lambda item: item.name.casefold(),
    )

    for item in arquivos:
        try:
            stat = item.stat()
            if stat.st_size <= 0:
                logger.warning("Arquivo vazio ignorado na selecao: %s", item.name)
                continue

            # A leitura valida tambem o formato e as colunas obrigatorias.
            liberados = ler_planilha_movimentacoes(item, logger)
            datas = pd.to_datetime(liberados["data_liberacao_dt"], errors="coerce")
            mascara = (
                datas.notna()
                & datas.dt.year.eq(competencia.year)
                & datas.dt.month.eq(competencia.month)
            )
            liberados_competencia = liberados.loc[mascara].copy()
            if liberados_competencia.empty:
                logger.info(
                    "Planilha %s nao possui registros LIBERADO em %02d/%04d.",
                    item.name, competencia.month, competencia.year,
                )
                continue

            maior_data = pd.to_datetime(
                liberados_competencia["data_liberacao_dt"], errors="coerce"
            ).max().date()
            candidatas.append((
                maior_data,
                stat.st_mtime_ns,
                item.name.casefold(),
                item,
                liberados_competencia,
            ))
            logger.info(
                "Planilha avaliada: %s | maior Data da Liberacao em %02d/%04d: %s",
                item.name, competencia.month, competencia.year,
                maior_data.strftime("%d/%m/%Y"),
            )
        except Exception as erro:
            # Falhar fechado: nao selecionar uma planilha antiga se outra
            # planilha candidata nao puder ser lida/avaliada com seguranca.
            raise RuntimeError(
                f"Nao foi possivel avaliar a planilha '{item.name}' para "
                f"{competencia:%m/%Y}. Nenhuma referencia sera alterada. "
                f"Detalhe: {type(erro).__name__}: {erro}"
            ) from erro

    if not candidatas:
        raise FileNotFoundError(
            f"Nenhuma Planilha* contem registros LIBERADO de {competencia:%m/%Y}. "
            "A referencia principal sera preservada."
        )

# Este ramo atende ao fechamento: o maior dia efetivamente liberado vence, mesmo que seja 28.
    if criterio == "data_liberacao":
        selecionada_info = max(
            candidatas, key=lambda item: (item[0], item[1], item[2])
        )
        logger.info(
            "Criterio de selecao: maior Data da Liberacao; modificacao usada como desempate."
        )
    else:
        selecionada_info = max(
            candidatas, key=lambda item: (item[1], item[0], item[2])
        )
        logger.info(
            "Criterio de selecao: arquivo com modificacao mais recente dentro da competencia."
        )

    maior_data, _, _, selecionada, dados_selecionados = selecionada_info
    modificado = datetime.fromtimestamp(selecionada.stat().st_mtime)
    logger.info(
        "Planilha selecionada para %02d/%04d: %s | maior Data da Liberacao: %s | modificada em: %s",
        competencia.month,
        competencia.year,
        selecionada.name,
        maior_data.strftime("%d/%m/%Y"),
        modificado.strftime("%d/%m/%Y %H:%M:%S"),
    )
    logger.info(
        "A selecao considerou %d planilha(s) com registros na competencia.",
        len(candidatas),
    )
    return selecionada, dados_selecionados, maior_data


# PROMOCAO DA NOVA REFERENCIA MENSAL
# Monta uma nova referencia apenas com empresas que tiveram movimento no mes fechado.
# Primeiro grava e valida um XLSX temporario; so depois arquiva a referencia vigente
# e substitui o arquivo principal. Isso reduz o risco de deixar uma referencia parcial.
def salvar_referencia_da_competencia(
    movimentos: pd.DataFrame,
    competencia: date,
    arquivo_origem: Path,
    data_corte: date,
    referencia_atual: date,
    logger: logging.Logger,
) -> None:
    """Promove a referência mensal no grão empresa + tipo de carga."""
    if movimentos.empty:
        raise ValueError(
            f"A planilha de fechamento de {competencia:%m/%Y} nao tem liberacoes validas. "
            "A referencia principal foi preservada."
        )

    arquivo_historico = PASTA_HISTORICO_REFERENCIAS / f"Referencia_{referencia_atual:%Y-%m}.xlsx"
    mes_rotulo = MESES_PT[competencia.month]
    coluna_quantidade = f"Quantidade consolidada ({mes_rotulo}/{competencia.year})"
    nova_ref = pd.DataFrame({
        "Empresa (Contrato)": movimentos["empresa_movimento"].astype(str),
        "Tipo da Carga": movimentos["tipo_carga"].astype(str),
        coluna_quantidade: movimentos["quantidade_liberada"].astype(float),
        "Dias de liberação observados": movimentos["dias_liberados"].astype(str),
        "Registros somados": movimentos["registros_liberados"].astype(int),
        "Data da última liberação": pd.to_datetime(movimentos["ultima_liberacao"], errors="coerce"),
        "Carteira": "",
        "Origem da referência": arquivo_origem.name,
    }).sort_values(["Empresa (Contrato)", "Tipo da Carga"], kind="stable")

    temporario = ARQUIVO_REFERENCIA.with_name(f".{ARQUIVO_REFERENCIA.stem}.tmp.xlsx")
    try:
        with pd.ExcelWriter(temporario, engine="openpyxl", datetime_format="DD/MM/YYYY") as writer:
            pd.DataFrame([
                ["AUTOMATIC OPERATIONAL REFERENCE | COMPANY + LOAD TYPE", ""],
                ["Competencia consolidada", f"{mes_rotulo}/{competencia.year}"],
                ["Planilha de origem", arquivo_origem.name],
                ["Dados considerados ate", data_corte.strftime("%d/%m/%Y")],
            ]).to_excel(writer, sheet_name=ABA_REFERENCIA, index=False, header=False)
            nova_ref.to_excel(writer, sheet_name=ABA_REFERENCIA, index=False, startrow=4)

        wb_ref = load_workbook(temporario)
        ws_ref = wb_ref[ABA_REFERENCIA]
        ws_ref.freeze_panes = "A6"
        ws_ref.auto_filter.ref = f"A5:H{len(nova_ref) + 5}"
        for celula in ws_ref[5]:
            celula.font = Font(bold=True, color="FFFFFF")
            celula.fill = PatternFill("solid", fgColor="1F4E78")
            celula.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws_ref.row_dimensions[5].height = 32
        larguras = {"A": 58, "B": 30, "C": 28, "D": 32, "E": 18, "F": 24, "G": 18, "H": 36}
        for coluna, largura in larguras.items():
            ws_ref.column_dimensions[coluna].width = largura
        wb_ref.save(temporario)

        teste = pd.read_excel(
            temporario,
            sheet_name=ABA_REFERENCIA,
            header=LINHA_CABECALHO_REFERENCIA,
            engine="openpyxl",
        )
        if len(teste) != len(nova_ref) or teste.empty:
            raise RuntimeError("A nova referencia nao passou na verificacao de linhas.")
        colunas_chave = {normalizar_texto(col) for col in teste.columns}
        if "tipo da carga" not in colunas_chave:
            raise RuntimeError("A nova referencia nao contém a coluna Tipo da Carga.")

        PASTA_HISTORICO_REFERENCIAS.mkdir(parents=True, exist_ok=True)
        if not arquivo_historico.exists():
            shutil.copy2(ARQUIVO_REFERENCIA, arquivo_historico)
            logger.info("Referencia anterior arquivada: %s", arquivo_historico)
        else:
            logger.info("Arquivo historico ja existe e sera preservado: %s", arquivo_historico)

        os.replace(temporario, ARQUIVO_REFERENCIA)
        logger.info(
            "Referencia principal atualizada para %02d/%04d com %d combinacoes empresa + tipo.",
            competencia.month, competencia.year, len(nova_ref),
        )
    finally:
        if temporario.exists():
            temporario.unlink()




# ORQUESTRACAO DO FECHAMENTO MENSAL
# Antes da comparacao diaria, verifica se a referencia esta atrasada em relacao ao mes anterior.
# Aguarda ate a primeira segunda-feira; se o computador estava desligado, faz catch-up
# na primeira execucao posterior. A competencia gravada na referencia impede repetir o fechamento.
# A sequencia e: selecionar fonte -> consolidar -> fechar comparacao -> salvar relatorio
# -> criar itens Menor e Nao pagou no Monday -> arquivar/promover a referencia.
def avancar_referencia_ate_competencia_anterior(
    pasta_origem: Path,
    hoje: date,
    logger: logging.Logger,
) -> tuple[pd.DataFrame, date | None]:
    """Fecha a(s) competencia(s) anterior(es) na primeira segunda do mes.

    Se o computador nao executar exatamente na primeira segunda-feira, a
    rotina faz o fechamento na primeira execucao posterior. A referencia
    vigente e usada como trava para nao repetir um fechamento ja concluido.
    """
    referencia, competencia_ref = carregar_referencia(logger)
    if competencia_ref is None:
        raise RuntimeError(
            "Nao foi possivel identificar a competencia da referencia principal. "
            "O fechamento mensal e a comparacao foram interrompidos."
        )

    alvo = mes_anterior(hoje)
    if competencia_ref > alvo:
        raise ValueError(
            f"A referencia ({competencia_ref:%m/%Y}) esta mais recente que o mes "
            f"anterior da data atual ({alvo:%m/%Y}). A comparacao foi interrompida."
        )

    data_fechamento = data_fechamento_mensal(hoje)

    if competencia_ref < alvo and hoje < data_fechamento:
        logger.info(
            "Referencia vigente: %02d/%04d. O fechamento de %02d/%04d "
            "sera iniciado a partir de %s. Comparacao atual adiada.",
            competencia_ref.month,
            competencia_ref.year,
            alvo.month,
            alvo.year,
            data_fechamento.strftime("%d/%m/%Y"),
        )
        return referencia, competencia_ref

    while competencia_ref < alvo:
        proxima_competencia = proximo_mes(competencia_ref)
        logger.info(
            "INICIO DO FECHAMENTO MENSAL | competencia=%02d/%04d | data de fechamento=%s",
            proxima_competencia.month,
            proxima_competencia.year,
            data_fechamento.strftime("%d/%m/%Y"),
        )

        arquivo_fechamento, liberados_fechamento, data_corte_fechamento = (
            localizar_planilha_da_competencia(
                pasta_origem, proxima_competencia, logger
            )
        )
        modificado = datetime.fromtimestamp(arquivo_fechamento.stat().st_mtime)

        movimentos_fechamento = consolidar_movimentacoes(
            liberados_fechamento,
            data_corte_fechamento,
            logger,
        )
        if movimentos_fechamento.empty:
            raise ValueError(
                f"A planilha selecionada de {proxima_competencia:%m/%Y} nao trouxe "
                "movimentacoes liberadas. A referencia principal foi preservada."
            )

        # Nao exigimos que a maior data seja o ultimo dia calendario. O usuario
        # definiu que vale a planilha com a maior Data da Liberacao encontrada.
        logger.info(
            "Fechamento de %02d/%04d usando dados ate %s. Essa e a maior data "
            "de liberacao encontrada entre as planilhas avaliadas.",
            proxima_competencia.month,
            proxima_competencia.year,
            data_corte_fechamento.strftime("%d/%m/%Y"),
        )

        # Finaliza o mes anterior usando a data de avaliacao no primeiro dia
        # do mes seguinte; assim, prazos previstos no ultimo dia ja encerraram.
        abas_fechamento, _, metadata_fechamento = montar_comparacao(
            referencia,
            movimentos_fechamento,
            data_corte_fechamento,
            logger,
            data_avaliacao=proximo_mes(proxima_competencia),
        )
        relatorio_fechamento = salvar_relatorio(
            abas_fechamento,
            metadata_fechamento,
            arquivo_fechamento,
            modificado,
            competencia_ref,
            logger,
        )
        logger.info("Relatorio final do fechamento salvo: %s", relatorio_fechamento)

        # Processa Menor e Não pagou do mês fechado antes de promover a referência.
        # Se houver candidatos e a integração não puder executar, não avança a
        # referência: a próxima execução poderá tentar novamente sem duplicar.
        resultado_monday_fechamento = integrar_monday_criar_itens(
            abas_fechamento,
            metadata_fechamento,
            logger,
        )
        if (
            resultado_monday_fechamento is None
            and any(
                not abas_fechamento.get(status, pd.DataFrame()).empty
                for status in ("Menor", "Não pagou")
            )
        ):
            raise RuntimeError(
                "Nao foi possivel concluir a integracao do Monday no fechamento. "
                "A referencia principal foi preservada para permitir nova tentativa."
            )

        salvar_referencia_da_competencia(
            movimentos_fechamento,
            proxima_competencia,
            arquivo_fechamento,
            data_corte_fechamento,
            competencia_ref,
            logger,
        )
        referencia, competencia_ref = carregar_referencia(logger)
        logger.info(
            "FECHAMENTO CONCLUIDO | nova referencia=%02d/%04d",
            competencia_ref.month if competencia_ref else 0,
            competencia_ref.year if competencia_ref else 0,
        )

    if competencia_ref != alvo:
        raise ValueError(
            "Nao foi possivel alinhar a referencia ao mes imediatamente anterior."
        )
    return referencia, competencia_ref


# ============================================================
# RELATORIO EXCEL
# ============================================================

# RESUMO EXECUTIVO DO RELATORIO
# Organiza metadados da execucao, origem, competencia, contagens e totais em uma tabela.
def montar_resumo(
    abas: dict[str, pd.DataFrame],
    metadata: dict[str, Any],
    arquivo_origem: Path,
    modificado_em: datetime,
    ref_competencia: date | None,
) -> pd.DataFrame:
    linhas = [
        ("Execução", "Data/hora", datetime.now().strftime("%d/%m/%Y %H:%M:%S")),
        ("Fonte", "Arquivo selecionado", arquivo_origem.name),
        ("Fonte", "Última modificação da planilha", modificado_em.strftime("%d/%m/%Y %H:%M:%S")),
        ("Período", "Competência analisada", metadata["competencia"]),
        ("Período", "Dados considerados até", metadata["data_corte"].strftime("%d/%m/%Y")),
        ("Período", "Data da avaliação dos prazos", metadata["data_avaliacao"].strftime("%d/%m/%Y")),
        ("Referência", "Arquivo", ARQUIVO_REFERENCIA.name),
        ("Referência", "Competência da referência", f"{MESES_PT[ref_competencia.month]}/{ref_competencia.year}" if ref_competencia else "Não identificada"),
        ("Combinações", "Empresa + tipo na referência", metadata["empresas_referencia"]),
        ("Combinações", "Combinações da referência com movimento", metadata["empresas_com_movimento"]),
        ("Combinações", "Combinações da referência sem movimento", metadata["empresas_sem_movimento"]),
        ("Combinações", "Novas cargas sem referência", metadata["novas_cargas"]),
        ("Combinações", "Total de combinações com movimento", metadata["total_combinacoes_com_movimento"]),
        ("Empresas", "Empresas distintas na referência", metadata["empresas_distintas_referencia"]),
        ("Empresas", "Empresas distintas com movimento", metadata["empresas_distintas_movimento"]),
        ("Movimentações", "Quantidade liberada - combinações referenciadas", metadata["total_liberado_referenciadas"]),
        ("Movimentações", "Quantidade liberada - novas cargas", metadata["total_liberado_novas"]),
        ("Movimentações", "Quantidade total liberada na competência", metadata["total_liberado"]),
    ]
    for status in ("Aguardando", "Menor", "Igual", "Maior", "Não pagou"):
        linhas.append(("Classificação", status, metadata["totais_status"].get(status, 0)))
    return pd.DataFrame(linhas, columns=["Grupo", "Indicador", "Valor"])




# FORMATACAO VISUAL DO ARQUIVO EXCEL
# Aplica cabecalhos, filtros, congelamento de paineis, larguras, formatos numericos
# e cores por classificacao. Esta etapa nao altera os valores calculados.
def aplicar_formatacao_excel(caminho: Path) -> None:
    wb = load_workbook(caminho)

    cor_titulo = "17365D"
    cor_cabecalho = "1F4E78"
    cor_borda = "D9E2F3"
    preenchimento_titulo = PatternFill("solid", fgColor=cor_titulo)
    preenchimento_cabecalho = PatternFill("solid", fgColor=cor_cabecalho)
    fonte_titulo = Font(name="Aptos Display", size=15, bold=True, color="FFFFFF")
    fonte_cabecalho = Font(name="Aptos", size=10, bold=True, color="FFFFFF")
    fonte_corpo = Font(name="Aptos", size=10, color="243247")
    borda_inferior = Border(bottom=Side(style="thin", color=cor_borda))

    for ws in wb.worksheets:
        ws.sheet_view.showGridLines = False
        ws.freeze_panes = "A2" if ws.title != "Resumo" else "A2"

        if ws.max_row >= 1:
            for cell in ws[1]:
                cell.fill = preenchimento_cabecalho
                cell.font = fonte_cabecalho
                cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                cell.border = borda_inferior
            ws.row_dimensions[1].height = 32

        if ws.max_row > 1 and ws.max_column > 0:
            ws.auto_filter.ref = ws.dimensions
            for row in ws.iter_rows(min_row=2):
                for cell in row:
                    cell.font = fonte_corpo
                    cell.alignment = Alignment(vertical="top", wrap_text=True)
                    cell.border = borda_inferior

        # Larguras controladas para evitar colunas gigantes.
        for coluna in ws.columns:
            letra = coluna[0].column_letter
            max_len = 0
            for cell in coluna[: min(ws.max_row, 120)]:
                if cell.value is not None:
                    max_len = max(max_len, len(str(cell.value)))
            ws.column_dimensions[letra].width = min(max(max_len + 2, 13), 42)

        # Datas e quantidades.
        for row in ws.iter_rows(min_row=2):
            for cell in row:
                if isinstance(cell.value, (datetime, date)):
                    cell.number_format = "dd/mm/yyyy"
                elif isinstance(cell.value, (int, float)):
                    cell.number_format = "#,##0.##"

    # Resumo com título e realce de metadados.
    ws = wb["Resumo"]
    ws.insert_rows(1, 2)
    ws.merge_cells("A1:C1")
    ws["A1"] = "RELATÓRIO DIÁRIO — RECONCILIAÇÃO OPERACIONAL"
    ws["A1"].fill = preenchimento_titulo
    ws["A1"].font = fonte_titulo
    ws["A1"].alignment = Alignment(vertical="center")
    ws.row_dimensions[1].height = 30
    for cell in ws[3]:
        cell.fill = preenchimento_cabecalho
        cell.font = fonte_cabecalho
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.freeze_panes = "A4"
    ws.auto_filter.ref = f"A3:C{ws.max_row}"
    ws.column_dimensions["A"].width = 20
    ws.column_dimensions["B"].width = 42
    ws.column_dimensions["C"].width = 38

    # Cores de situação na primeira coluna de cada aba de classificação.
    cores = {
        "Aguardando": "FFF2CC",
        "Menor": "FCE4D6",
        "Igual": "E2F0D9",
        "Maior": "DDEBF7",
        "Não pagou": "F4CCCC",
        ABA_NOVAS_CARGAS: "E4DFEC",
    }
    for nome, cor in cores.items():
        ws = wb[nome]
        if ws.max_row >= 2:
            for cell in ws[1]:
                cell.fill = PatternFill("solid", fgColor=cor)
                cell.font = Font(name="Aptos", size=10, bold=True, color="243247")

    wb.save(caminho)


# PUBLICACAO DO RELATORIO NA BIBLIOTECA SINCRONIZADA
# Cria a pasta do ano se necessario, usa o nome Relatorio_Mes.xlsx e grava primeiro
# em arquivo temporario. A substituicao final ocorre apenas apos a formatacao.
def salvar_relatorio(
    abas: dict[str, pd.DataFrame],
    metadata: dict[str, Any],
    arquivo_origem: Path,
    modificado_em: datetime,
    ref_competencia: date | None,
    logger: logging.Logger,
) -> Path:
    # Localiza a pasta compartilhada no OneDrive.
    pasta_compartilhada = localizar_pasta_compartilhada(logger)

    # Identifica o ano pela data de corte da competencia.
    ano = metadata["data_corte"].year

    # Cria automaticamente a pasta do ano, se necessario.
    report_folder_name = os.getenv("REPORT_FOLDER_NAME", "Reports").strip() or "Reports"
    pasta_ano = pasta_compartilhada / report_folder_name / str(ano)
    pasta_ano.mkdir(parents=True, exist_ok=True)

    # Nome do relatorio usando o mes por extenso.
    mes = MESES_PT_NOME[metadata["data_corte"].month]
    nome = f"Relatorio_{mes}.xlsx"

    destino = pasta_ano / nome
    temporario = pasta_ano / f".{destino.stem}.tmp.xlsx"

    logger.info("Pasta de destino dos relatorios: %s", pasta_ano)

    resumo = montar_resumo(abas, metadata, arquivo_origem, modificado_em, ref_competencia)
    ordem = ["Resumo", "Aguardando", "Menor", "Igual", "Maior", "Não pagou", ABA_NOVAS_CARGAS]

    try:
        with pd.ExcelWriter(temporario, engine="openpyxl", datetime_format="DD/MM/YYYY") as writer:
            resumo.to_excel(writer, sheet_name="Resumo", index=False)
            for nome_aba in ordem[1:]:
                abas[nome_aba].to_excel(writer, sheet_name=nome_aba, index=False)

        aplicar_formatacao_excel(temporario)
        os.replace(temporario, destino)
        logger.info("Relatorio mensal criado/atualizado: %s", destino)
        return destino
    finally:
        if temporario.exists():
            temporario.unlink()


# ============================================================
# MONDAY - CONSULTA E CRIACAO COM DEDUPLICACAO
# ============================================================

# RECUPERACAO SEGURA DA CREDENCIAL DO MONDAY
# Prioriza o Gerenciador de Credenciais do Windows (keyring); aceita variavel
# de ambiente como alternativa corporativa. O valor nunca deve ser escrito no log.
def obter_token_monday_local(logger: logging.Logger) -> str | None:
    """Recupera o token sem interacao, preferindo o Gerenciador de Credenciais.

    O token nao fica no codigo, em arquivo .env, no relatorio ou nos logs.
    O cadastro inicial e feito uma vez com --configurar-token-monday.
    """
    try:
        import keyring

        token = keyring.get_password(
            MONDAY_KEYRING_SERVICE,
            MONDAY_KEYRING_USERNAME,
        )
        if token and token.strip():
            logger.info(
                "Token do Monday recuperado do armazenamento seguro do Windows (valor oculto)."
            )
            return token.strip()
    except ImportError:
        logger.warning(
            "Biblioteca keyring nao instalada. Instale com: python -m pip install keyring"
        )
    except Exception as erro:
        logger.warning(
            "Nao foi possivel acessar o Gerenciador de Credenciais: %s",
            type(erro).__name__,
        )

    # Fallback opcional para ambientes corporativos que injetem a variavel
    # de ambiente no contexto do Agendador. Nunca imprime o valor.
    token = os.getenv("MONDAY_API_TOKEN", "").strip()
    if token:
        logger.info("Token do Monday recuperado da variavel de ambiente (valor oculto).")
        return token

    logger.warning(
        "Token do Monday nao configurado. Cadastre uma vez com: "
        r"python .\\src\\robo_comparacao.py --configurar-token-monday"
    )
    return None


# CADASTRO INICIAL DO TOKEN
# Solicita o token com entrada oculta, exige confirmacao e verifica que o backend
# do keyring e o armazenamento seguro do Windows antes de salvar.
def configurar_token_monday() -> int:
    """Solicita o token uma vez e grava-o no Gerenciador de Credenciais do Windows."""
    if os.name != "nt":
        print("Este cadastro foi preparado para o Gerenciador de Credenciais do Windows.")
        return 2

    try:
        import keyring
    except ImportError:
        print("Biblioteca keyring ausente. Execute: python -m pip install keyring")
        return 2

    try:
        backend = keyring.get_keyring()
        backend_nome = f"{backend.__class__.__module__}.{backend.__class__.__name__}"
        # Evita gravar a credencial em backend de arquivo ou texto simples.
        if "windows" not in backend_nome.lower() and "winvault" not in backend_nome.lower():
            print(
                "O backend seguro do Windows nao foi selecionado. "
                f"Backend detectado: {backend_nome}. Nenhum token foi armazenado."
            )
            return 2

        print("Cadastro inicial do token do Monday.")
        print("O token sera salvo no Gerenciador de Credenciais do Windows desta conta.")
        token = getpass.getpass("Cole o token pessoal do Monday (entrada oculta): ").strip()
        if not token:
            print("Nenhum token informado. Nada foi alterado.")
            return 1

        confirmar = getpass.getpass("Confirme o token (entrada oculta): ").strip()
        if token != confirmar:
            print("Os tokens nao coincidem. Nada foi armazenado.")
            return 1

        keyring.set_password(
            MONDAY_KEYRING_SERVICE,
            MONDAY_KEYRING_USERNAME,
            token,
        )
        recuperado = keyring.get_password(
            MONDAY_KEYRING_SERVICE,
            MONDAY_KEYRING_USERNAME,
        )
        if recuperado != token:
            print("Nao foi possivel validar a credencial armazenada.")
            return 1

        print("Token armazenado e validado no Gerenciador de Credenciais do Windows.")
        print("As proximas execucoes recuperarao o token automaticamente, sem solicita-lo.")
        return 0
    except Exception as erro:
        print(f"Falha ao armazenar a credencial ({type(erro).__name__}).")
        return 1


# REMOCAO DA CREDENCIAL LOCAL
# Apaga a credencial cadastrada para este robo sem revelar seu conteudo.
def remover_token_monday() -> int:
    """Remove a credencial local do Monday sem exibir seu conteudo."""
    try:
        import keyring
        keyring.delete_password(MONDAY_KEYRING_SERVICE, MONDAY_KEYRING_USERNAME)
        print("Credencial do Monday removida do Gerenciador de Credenciais.")
        return 0
    except Exception as erro:
        print(f"Nao foi possivel remover a credencial ({type(erro).__name__}).")
        return 1


# CAMADA DE COMUNICACAO COM A API DO MONDAY
# Centraliza a requisicao GraphQL, autenticacao, timeout, validacao TLS e tratamento de erros.
# O token so pode ser enviado ao endpoint oficial HTTPS do Monday.
def validar_endpoint_monday(url: str) -> str:
    """Reject non-official or insecure API URLs before attaching an API token."""
    try:
        parsed = urlsplit(url)
    except ValueError as erro:
        raise ValueError("URL da API Monday invalida.") from erro

    if (
        parsed.scheme != "https"
        or parsed.hostname != "api.monday.com"
        or parsed.port is not None
        or parsed.path.rstrip("/") != "/v2"
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError(
            "A integracao so pode enviar credenciais para https://api.monday.com/v2."
        )
    return "https://api.monday.com/v2"


def monday_graphql(
    token: str,
    query: str,
    variables: dict[str, Any] | None,
    logger: logging.Logger,
) -> dict[str, Any]:
    """Executa consultas e mutacoes GraphQL no Monday com TLS validado."""

    endpoint = validar_endpoint_monday(MONDAY_API_URL)

    import ssl
    import certifi

    # Utiliza os certificados confiaveis do Certifi,
    # mantendo a validacao da cadeia de certificados e do hostname.
    contexto_ssl = ssl.create_default_context(
        cafile=certifi.where()
    )

    corpo = json.dumps(
        {"query": query, "variables": variables or {}},
        ensure_ascii=False,
    ).encode("utf-8")

    requisicao = urllib.request.Request(
        endpoint,
        data=corpo,
        headers={
            "Authorization": token,
            "Content-Type": "application/json",
            "API-Version": MONDAY_API_VERSION,
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(
            requisicao,
            context=contexto_ssl,
            timeout=45,
        ) as resposta:
            payload = json.loads(resposta.read().decode("utf-8"))

    except urllib.error.HTTPError as erro:
        corpo_erro = erro.read().decode("utf-8", errors="replace")
        # Nao imprime headers nem token. O corpo da API nao deve conter o token.
        raise RuntimeError(
            f"Monday API respondeu HTTP {erro.code}: {corpo_erro[:1200]}"
        ) from None

    except urllib.error.URLError as erro:
        raise RuntimeError(
            f"Falha de conexao com a API do Monday: {erro.reason}"
        ) from None

    except TimeoutError:
        raise RuntimeError(
            "Tempo limite ao consultar a API do Monday."
        ) from None

    erros = payload.get("errors") or []
    if erros:
        mensagens = [str(item.get("message", item)) for item in erros]
        raise RuntimeError(
            "Erro GraphQL do Monday: " + " | ".join(mensagens)[:1500]
        )

    if not isinstance(payload.get("data"), dict):
        raise RuntimeError(
            "Resposta do Monday nao contem o objeto 'data' esperado."
        )

    return payload["data"]

# CHAVES DE DEDUPLICACAO DOS ITENS
# A identidade operacional e a combinacao estruturada empresa + tipo + competencia.
# O nome continua sendo usado como compatibilidade e fallback, mas nao e a unica fonte.
def normalizar_nome_item_monday(valor: object) -> str:
    texto = normalizar_texto(valor).upper()
    texto = re.sub(r"[^A-Z0-9]", " ", texto)
    return re.sub(r"\s+", " ", texto).strip()


def _normalizar_componente_chave_monday(valor: object) -> str:
    """Normaliza um componente de identidade sem depender de caixa/acentos/pontuacao."""
    texto = normalizar_texto(valor)
    texto = re.sub(r"[^a-z0-9]+", " ", texto)
    return re.sub(r"\s+", " ", texto).strip()


def _normalizar_competencia_monday(valor: object) -> str | None:
    """Retorna MM/AAAA padronizado ou None quando a competencia nao e reconhecida."""
    texto = str(valor or "").strip()
    encontrado = re.fullmatch(r"(0?[1-9]|1[0-2])\s*/\s*(\d{4})", texto)
    if not encontrado:
        return None
    return f"{int(encontrado.group(1)):02d}/{encontrado.group(2)}"


def _extrair_tipo_coluna_item_monday(item: dict[str, Any]) -> str:
    """Le o texto da coluna Tipo de Carga retornado pela API do Monday."""
    valores = item.get("column_values") or []
    if isinstance(valores, dict):
        valores = list(valores.values())
    for valor in valores:
        if not isinstance(valor, dict):
            continue
        if str(valor.get("id") or "") != MONDAY_LOAD_TYPE_COLUMN_ID:
            continue
        opcoes = valor.get("values") or []
        if opcoes:
            rotulos = [
                str(opcao.get("label") or "").strip()
                for opcao in opcoes
                if isinstance(opcao, dict) and str(opcao.get("label") or "").strip()
            ]
            if len(rotulos) > 1:
                raise RuntimeError(
                    "Um item existente no Monday possui mais de um Tipo de Carga selecionado. "
                    "A chave empresa + tipo + competencia fica ambigua; revise o item antes de continuar."
                )
            if rotulos:
                return rotulos[0]
        texto = str(valor.get("text") or "").strip()
        if texto:
            # O Dropdown pode aceitar multiplas opcoes. Se text vier separado por virgula,
            # nao assumir que seja um unico tipo; o valor tipado `values` e a fonte preferida.
            return texto
    return ""


def _interpretar_item_existente_monday(item: dict[str, Any]) -> dict[str, Any] | None:
    """Extrai empresa, tipo e competencia de um item existente.

    O tipo vem preferencialmente da coluna Dropdown. Para itens criados por versoes
    recentes, pode ser recuperado do titulo. Titulos antigos sem tipo sao marcados
    como legados ambiguos, para impedir criacoes potencialmente duplicadas.
    """
    nome = str(item.get("name") or "").strip()
    if not nome:
        return None

    correspondencia = re.search(
        r"(?P<mes>0?[1-9]|1[0-2])\s*/\s*(?P<ano>\d{4})\s*$",
        nome,
    )
    if not correspondencia:
        return None

    competencia = f"{int(correspondencia.group('mes')):02d}/{correspondencia.group('ano')}"
    prefixo = nome[:correspondencia.start()].strip(" \t—–-:|")
    empresa_no_nome = prefixo
    tipo_no_nome = ""
    tipo_coluna = _extrair_tipo_coluna_item_monday(item)

    # Quando o Dropdown esta preenchido, procura o separador cujo sufixo inteiro
    # corresponde ao rótulo. Isso tambem preserva tipos compostos, por exemplo
    # "CARGA — SALARIO", sem confundir o segundo travessao com outro campo.
    separadores = (" — ", " – ", " - ")
    separador_encontrado = False
    if tipo_coluna:
        tipo_coluna_chave = _normalizar_componente_chave_monday(tipo_coluna)
        for separador in separadores:
            posicoes = [
                correspondencia_sep.start()
                for correspondencia_sep in re.finditer(re.escape(separador), prefixo)
            ]
            for posicao in reversed(posicoes):
                sufixo = prefixo[posicao + len(separador):].strip()
                if _normalizar_componente_chave_monday(sufixo) == tipo_coluna_chave:
                    empresa_no_nome = prefixo[:posicao].strip()
                    tipo_no_nome = sufixo
                    separador_encontrado = True
                    break
            if separador_encontrado:
                break

    # Sem um sufixo confirmado pelo Dropdown, aceita o ultimo campo do titulo
    # como tipo. Se o Dropdown estiver preenchido e divergir, a integracao falha
    # de forma segura em vez de criar um segundo item para a mesma carga.
    if not separador_encontrado:
        for separador in separadores:
            if separador in prefixo:
                empresa_no_nome, tipo_no_nome = prefixo.rsplit(separador, 1)
                empresa_no_nome = empresa_no_nome.strip()
                tipo_no_nome = tipo_no_nome.strip()
                break

    chave_empresa = normalizar_empresa(empresa_no_nome)
    if not chave_empresa:
        return None

    if tipo_no_nome and tipo_coluna:
        if _normalizar_componente_chave_monday(tipo_no_nome) != _normalizar_componente_chave_monday(tipo_coluna):
            raise RuntimeError(
                "Item existente no Monday possui divergencia entre o Tipo de Carga do titulo "
                f"e o Dropdown: '{nome}'. Nenhuma criacao sera executada ate a revisao desse item."
            )

    tipo = tipo_coluna or tipo_no_nome
    if not tipo:
        return {
            "tipo": "legado_sem_tipo",
            "empresa": chave_empresa,
            "competencia": competencia,
            "nome": nome,
            "id": str(item.get("id") or ""),
        }

    chave = (
        chave_empresa,
        _normalizar_componente_chave_monday(tipo),
        competencia,
    )
    return {
        "tipo": "combinacao",
        "chave": chave,
        "nome": nome,
        "id": str(item.get("id") or ""),
    }


def _chave_deduplicacao_monday(empresa: object, tipo: object, competencia: object) -> tuple[str, str, str]:
    """Monta a chave canonica empresa + tipo de carga + competencia."""
    competencia_normalizada = _normalizar_competencia_monday(competencia)
    chave_empresa = normalizar_empresa(empresa)
    chave_tipo = _normalizar_componente_chave_monday(tipo)
    if not chave_empresa or not chave_tipo or not competencia_normalizada:
        raise ValueError("Nao foi possivel montar a chave empresa + tipo + competencia do Monday.")
    return chave_empresa, chave_tipo, competencia_normalizada


# LEITURA EXCLUSIVA DO GRUPO ANALISE NO MONDAY
# Consulta os metadados do quadro, mas lê os itens somente do grupo configurado.
# Utiliza paginação para buscar todos os itens desse grupo.
def consultar_quadro_monday(
    token: str,
    board_id: str,
    logger: logging.Logger,
) -> dict[str, Any]:
    """Lê metadados do quadro e itens somente do grupo configurado."""
    query_inicio = """
    query ($boardId: ID!, $groupIds: [String], $columnIds: [String!]) {
      boards(ids: [$boardId]) {
        id
        name
        columns(ids: $columnIds) {
          id
          title
          type
          settings
        }
        groups(ids: $groupIds) {
          id
          title
          items_page(limit: 500) {
            cursor
            items {
              id
              name
              column_values(ids: $columnIds) {
                id
                text
                value
                ... on DropdownValue { values { id label } }
              }
            }
          }
        }
      }
    }
    """
    dados = monday_graphql(
        token,
        query_inicio,
        {
            "boardId": str(board_id),
            "groupIds": [MONDAY_GROUP_ID],
            "columnIds": [
                MONDAY_LAST_LOAD_DATE_COLUMN_ID,
                MONDAY_LOAD_TYPE_COLUMN_ID,
            ],
        },
        logger,
    )
    quadros = dados.get("boards") or []
    if not quadros:
        raise RuntimeError(
            f"Quadro {board_id} nao encontrado ou sem permissao de leitura para este token."
        )

    quadro = quadros[0]
    grupos = quadro.get("groups") or []
    if not grupos:
        raise RuntimeError(
            "Configured review group was not found. External integration was stopped."
        )
    grupo_analise = grupos[0]
    if str(grupo_analise.get("id")) != str(MONDAY_GROUP_ID):
        raise RuntimeError("A consulta retornou um grupo diferente do configurado. Integração bloqueada.")

    pagina = grupo_analise.get("items_page") or {}
    itens = list(pagina.get("items") or [])
    cursor = pagina.get("cursor")
    query_proxima = """
    query ($cursor: String!, $columnIds: [String!]) {
      next_items_page(limit: 500, cursor: $cursor) {
        cursor
        items {
          id
          name
          column_values(ids: $columnIds) {
            id
            text
            value
            ... on DropdownValue { values { id label } }
          }
        }
      }
    }
    """
    paginas = 1
    while cursor:
        dados_pagina = monday_graphql(
            token,
            query_proxima,
            {"cursor": cursor, "columnIds": [MONDAY_LOAD_TYPE_COLUMN_ID]},
            logger,
        )
        proxima = dados_pagina.get("next_items_page") or {}
        itens.extend(proxima.get("items") or [])
        cursor = proxima.get("cursor")
        paginas += 1
        if paginas > 100:
            raise RuntimeError("Paginacao do grupo configurado excedeu 100 paginas.")

    quadro["all_items_read"] = itens
    logger.info("Quadro consultado: %s (ID %s).", quadro.get("name"), quadro.get("id"))
    logger.info("Grupo consultado: %s (ID %s).", grupo_analise.get("title"), grupo_analise.get("id"))
    logger.info("Itens ativos lidos exclusivamente no grupo configurado: %d em %d pagina(s).", len(itens), paginas)
    return quadro




# INTEGRACAO COM O MONDAY
# Considera exclusivamente a aba Menor e monta Empresa — Tipo — MM/AAAA.
# Consulta itens somente do grupo configurado para deduplicar por empresa + tipo + competencia.
# Cria no mesmo grupo e preenche a data individual e a coluna Tipo de Carga.
# A API pode criar opcoes ausentes no Dropdown com create_labels_if_missing.
# Valida quadro, grupo e coluna antes de qualquer criacao.
# Ao final, grava um JSON local de auditoria.
def _mapa_labels_coluna(coluna: dict[str, Any]) -> dict[str, str]:
    """Mapeia o nome normalizado para o rótulo exato existente no Monday."""
    settings = coluna.get("settings") or {}
    if isinstance(settings, str):
        try:
            settings = json.loads(settings)
        except json.JSONDecodeError:
            settings = {}
    labels = settings.get("labels", []) if isinstance(settings, dict) else []
    mapa: dict[str, str] = {}
    if isinstance(labels, dict):
        labels = list(labels.values())
    if isinstance(labels, list):
        for item in labels:
            if isinstance(item, dict):
                nome = item.get("label") or item.get("name")
                ativo = str(item.get("is_deactivated", False)).strip().casefold() in {"true", "1", "yes"}
            else:
                nome = item
                ativo = False
            if nome and not ativo:
                mapa[normalizar_texto(nome)] = str(nome)
    return mapa


def _valor_coluna_tipo_carga(coluna: dict[str, Any], tipo: str) -> Any:
    tipo_coluna = str(coluna.get("type") or "").casefold()
    if tipo_coluna != "dropdown":
        raise RuntimeError(
            "A coluna Tipo de Carga precisa ser do tipo Dropdown para o preenchimento previsto. "
            f"Tipo encontrado: {tipo_coluna or 'desconhecido'}. Nenhum item foi criado."
        )
    return {"labels": [tipo]}


def integrar_monday_criar_itens(
    abas: dict[str, pd.DataFrame],
    metadata: dict[str, Any],
    logger: logging.Logger,
) -> dict[str, Any] | None:
    """Cria no grupo configurado itens Menor e Não pagou por empresa + tipo + competência.

    Para Menor, envia a última data real de liberação. Para Não pagou, deixa
    a coluna de data vazia, pois ainda não existe liberação naquela competência.
    Se a empresa enviar o arquivo posteriormente, a nova classificação é
    refletida somente no relatório; a deduplicação impede novo item no Monday.
    """
    if not MONDAY_CREATE_ITEMS_ENABLED:
        logger.info("Integracao externa desabilitada; nenhum item sera criado no Monday.")
        return {"mode": "disabled", "created": 0, "skipped": 0}

    required_settings = {
        "MONDAY_BOARD_ID": MONDAY_BOARD_ID,
        "MONDAY_BOARD_NAME": MONDAY_BOARD_NAME,
        "MONDAY_GROUP_ID": MONDAY_GROUP_ID,
        "MONDAY_GROUP_TITLE": MONDAY_GROUP_TITLE,
        "MONDAY_LAST_LOAD_DATE_COLUMN_ID": MONDAY_LAST_LOAD_DATE_COLUMN_ID,
        "MONDAY_LOAD_TYPE_COLUMN_ID": MONDAY_LOAD_TYPE_COLUMN_ID,
    }
    missing_settings = [name for name, value in required_settings.items() if not value]
    if missing_settings:
        raise RuntimeError(
            "Monday integration is enabled but configuration is incomplete: "
            + ", ".join(missing_settings)
        )

    competencia = str(metadata["competencia"])
    fontes_candidatos = (
        ("Menor", True),
        ("Não pagou", False),
    )
    candidatos: list[dict[str, Any]] = []
    chaves_candidatos: set[tuple[str, str, str]] = set()
    candidatos_por_situacao = {"Menor": 0, "Não pagou": 0}

    for situacao, exige_data_liberacao in fontes_candidatos:
        candidatos_df = abas.get(situacao, pd.DataFrame())
        if candidatos_df.empty:
            continue

        obrigatorias = {"Empresa", "Tipo de Carga"}
        if exige_data_liberacao:
            obrigatorias.add("Última liberação")
        faltantes = obrigatorias.difference(candidatos_df.columns)
        if faltantes:
            raise RuntimeError(
                f"A aba {situacao} não contém campos obrigatórios para o Monday: {sorted(faltantes)}"
            )

        for _, linha in candidatos_df.iterrows():
            empresa = str(linha["Empresa"]).strip()
            tipo = str(linha["Tipo de Carga"]).strip()
            if not empresa or not tipo:
                raise RuntimeError(
                    f"Candidato {situacao} sem empresa ou tipo de carga. "
                    "A integração foi bloqueada antes de qualquer criação."
                )

            data_ultima_liberacao: str | None = None
            if exige_data_liberacao:
                data_ultima = pd.to_datetime(linha["Última liberação"], errors="coerce")
                if pd.isna(data_ultima):
                    raise RuntimeError(
                        "Candidato Menor sem Última liberação válida. "
                        "A integração foi bloqueada antes de qualquer criação."
                    )
                data_ultima_liberacao = data_ultima.date().isoformat()

            nome_item = f"{empresa} — {tipo} — {competencia}"
            chave = _chave_deduplicacao_monday(empresa, tipo, competencia)
            if chave not in chaves_candidatos:
                candidatos.append({
                    "nome_item": nome_item,
                    "empresa": empresa,
                    "tipo_carga": tipo,
                    "situacao": situacao,
                    "data_ultima_liberacao": data_ultima_liberacao,
                    "chave_deduplicacao": chave,
                })
                chaves_candidatos.add(chave)
                candidatos_por_situacao[situacao] += 1

    logger.info("=" * 72)
    logger.info("MONDAY - ITENS POR EMPRESA + TIPO DE CARGA")
    logger.info("Quadro configurado: %s (ID %s)", MONDAY_BOARD_NAME, MONDAY_BOARD_ID)
    logger.info("Grupo exclusivo de destino: %s (ID %s)", MONDAY_GROUP_TITLE, MONDAY_GROUP_ID)
    logger.info(
        "Candidatos Menor: %d | Não pagou: %d | Total: %d",
        candidatos_por_situacao["Menor"],
        candidatos_por_situacao["Não pagou"],
        len(candidatos),
    )

    if not candidatos:
        logger.info("Nenhuma combinação Menor ou Não pagou para criar no Monday.")
        return {
            "modo": "CRIACAO_REAL_EMPRESA_TIPO_COMPETENCIA",
            "board_id": MONDAY_BOARD_ID,
            "group_id": MONDAY_GROUP_ID,
            "competencia": competencia,
            "candidatos": 0,
            "candidatos_por_situacao": candidatos_por_situacao,
            "itens_criados": 0,
            "itens_ja_existentes_ignorados": 0,
            "criados": [],
            "ignorados": [],
        }

    token = obter_token_monday_local(logger)
    if not token:
        logger.warning("Integracao Monday nao executada por falta de token.")
        return None

    quadro = consultar_quadro_monday(token, MONDAY_BOARD_ID, logger)
    nome_real = str(quadro.get("name") or "")
    if normalizar_texto(nome_real) != normalizar_texto(MONDAY_BOARD_NAME):
        raise RuntimeError(
            "O ID configurado retornou um quadro diferente do esperado. "
            f"Esperado: '{MONDAY_BOARD_NAME}'; encontrado: '{nome_real}'. Nenhuma criacao autorizada."
        )

    grupos = quadro.get("groups") or []
    grupo_alvo = next(
        (grupo for grupo in grupos if str(grupo.get("id")) == str(MONDAY_GROUP_ID)),
        None,
    )
    if not grupo_alvo or normalizar_texto(grupo_alvo.get("title", "")) != normalizar_texto(MONDAY_GROUP_TITLE):
        raise RuntimeError("Grupo configurado não foi validado. Nenhuma criação autorizada.")

    colunas = quadro.get("columns") or []
    coluna_data = next(
        (coluna for coluna in colunas if str(coluna.get("id")) == str(MONDAY_LAST_LOAD_DATE_COLUMN_ID)),
        None,
    )
    if not coluna_data or str(coluna_data.get("type")) != "date":
        raise RuntimeError("A coluna 'data da ultima carga' não foi validada como Date. Nenhum item será criado.")

    coluna_tipo = next(
        (
            coluna for coluna in colunas
            if str(coluna.get("id")) == MONDAY_LOAD_TYPE_COLUMN_ID
        ),
        None,
    )
    if not coluna_tipo:
        raise RuntimeError(
            f"Coluna Tipo de Carga (ID {MONDAY_LOAD_TYPE_COLUMN_ID}) não encontrada. "
            "Nenhum item será criado."
        )
    if normalizar_texto(coluna_tipo.get("title", "")) != normalizar_texto(
        MONDAY_LOAD_TYPE_COLUMN_TITLE
    ):
        raise RuntimeError(
            "O ID configurado para Tipo de Carga retornou outra coluna. "
            "Nenhum item será criado."
        )

    tipo_coluna = str(coluna_tipo.get("type") or "").casefold()
    if tipo_coluna != "dropdown":
        raise RuntimeError(
            "A coluna Tipo de Carga não é do tipo Dropdown. "
            f"Tipo encontrado: {tipo_coluna or 'desconhecido'}. Nenhum item será criado."
        )

    labels_coluna = _mapa_labels_coluna(coluna_tipo)
    tipos_sem_opcao = sorted({
        item["tipo_carga"] for item in candidatos
        if normalizar_texto(item["tipo_carga"]) not in labels_coluna
    })
    if tipos_sem_opcao:
        logger.warning(
            "Tipos ainda não cadastrados no Dropdown serão criados pela API junto com o primeiro item de cada tipo: %s",
            tipos_sem_opcao,
        )

    # Tenta primeiro os tipos que ainda não existem no Dropdown. Assim, se o
    # token não tiver permissão para alterar a estrutura do quadro, a primeira
    # criação falha antes de criar itens de tipos já cadastrados.
    candidatos.sort(
        key=lambda item: normalizar_texto(item["tipo_carga"]) in labels_coluna
    )

    board_id = str(quadro["id"])
    group_id = str(grupo_alvo["id"])
    itens_existentes = quadro.get("all_items_read") or []
    nomes_existentes = {
        normalizar_nome_item_monday(item.get("name", ""))
        for item in itens_existentes
        if item.get("name")
    }
    chaves_existentes: set[tuple[str, str, str]] = set()
    legados_sem_tipo: list[dict[str, str]] = []
    for item_existente in itens_existentes:
        identidade = _interpretar_item_existente_monday(item_existente)
        if not identidade:
            continue
        if identidade["tipo"] == "combinacao":
            chaves_existentes.add(identidade["chave"])
        elif identidade["tipo"] == "legado_sem_tipo":
            legados_sem_tipo.append(identidade)

    # Um item antigo Empresa — MM/AAAA nao identifica qual carga representava.
    # Nao e seguro criar SALARIO/VALE/etc por cima sem resolver essa ambiguidade.
    legados_ambiguos = [
        legado
        for legado in legados_sem_tipo
        if any(
            candidato["chave_deduplicacao"][0] == legado["empresa"]
            and candidato["chave_deduplicacao"][2] == legado["competencia"]
            for candidato in candidatos
        )
    ]
    if legados_ambiguos:
        exemplos = "; ".join(
            f"{item['nome']} (ID {item['id'] or 'nao informado'})"
            for item in legados_ambiguos[:10]
        )
        raise RuntimeError(
            "Foram encontrados itens antigos no grupo configurado sem Tipo de Carga para a mesma "
            "empresa e competência. A deduplicação por carga fica ambígua; nenhuma criação "
            f"foi executada. Revise/arquive esses itens manualmente: {exemplos}"
        )

    mutation_criar = """
    mutation (
        $boardId: ID!,
        $groupId: String!,
        $itemName: String!,
        $columnValues: JSON!
    ) {
        create_item(
            board_id: $boardId,
            group_id: $groupId,
            item_name: $itemName,
            column_values: $columnValues,
            create_labels_if_missing: true
        ) {
            id
            name
        }
    }
    """

    criados: list[dict[str, Any]] = []
    ignorados: list[str] = []
    logger.info("Grupo validado: %s (ID %s)", grupo_alvo.get("title"), group_id)
    logger.info("Coluna Tipo de Carga validada: %s (ID %s; tipo %s)", coluna_tipo.get("title"), coluna_tipo.get("id"), tipo_coluna)

    for item in candidatos:
        nome_item = item["nome_item"]
        chave = item["chave_deduplicacao"]
        chave_nome = normalizar_nome_item_monday(nome_item)
        if chave in chaves_existentes or chave_nome in nomes_existentes:
            ignorados.append(nome_item)
            logger.info(
                "MONDAY | IGNORADO_JA_EXISTE | situacao=%s | empresa=%s | tipo=%s | competencia=%s | %s",
                item["situacao"], item["empresa"], item["tipo_carga"], competencia, nome_item,
            )
            continue

        tipo_para_enviar = labels_coluna.get(
            normalizar_texto(item["tipo_carga"]), item["tipo_carga"]
        )
        valores_colunas = {
            str(coluna_tipo["id"]): _valor_coluna_tipo_carga(coluna_tipo, tipo_para_enviar),
        }
        if item["data_ultima_liberacao"]:
            valores_colunas[MONDAY_LAST_LOAD_DATE_COLUMN_ID] = {
                "date": item["data_ultima_liberacao"]
            }

        dados_criacao = monday_graphql(
            token,
            mutation_criar,
            {
                "boardId": board_id,
                "groupId": group_id,
                "itemName": nome_item,
                "columnValues": json.dumps(valores_colunas, ensure_ascii=False),
            },
            logger,
        )
        item_criado = dados_criacao.get("create_item")
        if not isinstance(item_criado, dict) or not item_criado.get("id"):
            raise RuntimeError("Monday nao confirmou a criacao do item: " + nome_item)

        chaves_existentes.add(chave)
        nomes_existentes.add(chave_nome)
        registro = {
            "id": str(item_criado["id"]),
            "item_name": str(item_criado.get("name") or nome_item),
            "empresa": item["empresa"],
            "tipo_carga": item["tipo_carga"],
            "situacao": item["situacao"],
            "data_ultima_liberacao": item["data_ultima_liberacao"],
            "chave_deduplicacao": "|".join(item["chave_deduplicacao"]),
        }
        criados.append(registro)
        logger.info(
            "MONDAY | ITEM_CRIADO | situacao=%s | %s | ID=%s",
            item["situacao"], registro["item_name"], registro["id"],
        )

    conteudo_plano = {
        "modo": "CRIACAO_REAL_EMPRESA_TIPO_COMPETENCIA",
        "board_id": board_id,
        "board_name": nome_real,
        "group_id": group_id,
        "group_title": grupo_alvo.get("title"),
        "competencia": competencia,
        "candidatos": len(candidatos),
        "candidatos_por_situacao": candidatos_por_situacao,
        "itens_criados": len(criados),
        "itens_ja_existentes_ignorados": len(ignorados),
        "coluna_data_id": MONDAY_LAST_LOAD_DATE_COLUMN_ID,
        "coluna_tipo_id": coluna_tipo.get("id"),
        "criados": criados,
        "ignorados": ignorados,
    }

    pasta_controle = PASTA_PROJETO / "controle"
    pasta_controle.mkdir(parents=True, exist_ok=True)
    caminho_execucao = pasta_controle / f"monday_execucao_{metadata['data_corte']:%Y-%m}.json"
    temporario = caminho_execucao.with_suffix(".tmp")
    temporario.write_text(json.dumps(conteudo_plano, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporario, caminho_execucao)

    logger.info("Itens criados nesta execucao: %d", len(criados))
    logger.info("Itens ignorados por ja existirem: %d", len(ignorados))
    logger.info("Registro da execucao salvo em: %s", caminho_execucao)
    logger.info("Data da última liberação enviada quando disponível; itens Não pagou ficam sem data. Tipo de Carga enviado em todos os itens.")
    logger.info("Pagamentos posteriores atualizam somente o relatório; o item do Monday não é alterado.")
    logger.info("=" * 72)
    return conteudo_plano



# ============================================================
# EXECUCAO PRINCIPAL
# ============================================================

# PONTO DE ENTRADA DA AUTOMACAO
# Coordena: localizacao da biblioteca -> virada mensal (se devida) -> selecao da planilha atual
# -> copia local -> validacao da referencia -> consolidacao/comparacao -> relatorio -> Monday.
# Qualquer excecao nao tratada e registrada no log e retorna codigo de erro ao Windows/VS Code.
def main() -> int:
    """Executa o fechamento mensal quando devido e a comparacao da competencia atual."""
    logger = configurar_logs()
    hoje = date.today()
    competencia_atual = date(hoje.year, hoje.month, 1)
    logger.info("=" * 72)
    logger.info("OPERATIONAL RECONCILIATION ROBOT - MONTHLY CLOSE AND DAILY COMPARISON")
    logger.info("Data operacional: %s", hoje.strftime("%d/%m/%Y"))
    logger.info("Competencia operacional: %02d/%04d", competencia_atual.month, competencia_atual.year)
    logger.info("=" * 72)

    try:
        pasta_compartilhada = localizar_pasta_compartilhada(logger)
        pasta_planilhas = pasta_compartilhada / "Planilhas"
        if not pasta_planilhas.is_dir():
            raise FileNotFoundError(
                f"Pasta de entrada nao encontrada: {pasta_planilhas}"
            )
        logger.info("Pasta de entrada das planilhas: %s", pasta_planilhas)

        # Primeiro garante que a referencia esteja alinhada ao mes anterior.
        # O fechamento e liberado na primeira segunda-feira ou na primeira
        # execucao posterior caso o computador estivesse desligado.
        referencia, ref_competencia = avancar_referencia_ate_competencia_anterior(
            pasta_planilhas,
            hoje,
            logger,
        )
        alvo_referencia = mes_anterior(hoje)
        if ref_competencia != alvo_referencia:
            logger.warning(
                "Comparacao adiada: referencia vigente %s; referencia necessaria %s. "
                "Nenhum relatorio diario ou item do mes atual sera produzido.",
                ref_competencia.strftime("%m/%Y") if ref_competencia else "nao identificada",
                alvo_referencia.strftime("%m/%Y"),
            )
            return 0

        # Seleciona a planilha da competencia atual pela maior Data da Liberacao.
        try:
            arquivo_origem, liberados, data_corte = localizar_planilha_da_competencia(
                pasta_planilhas,
                competencia_atual,
                logger,
                criterio="data_liberacao",
            )
        except FileNotFoundError:
            logger.warning(
                "A referencia de %02d/%04d esta pronta, mas ainda nao existe "
                "planilha com registros LIBERADO de %02d/%04d. Comparacao aguardando entrada.",
                ref_competencia.month,
                ref_competencia.year,
                competencia_atual.month,
                competencia_atual.year,
            )
            return 0

        modificado_em = datetime.fromtimestamp(arquivo_origem.stat().st_mtime)
        copia = copiar_planilha(arquivo_origem, logger)
        logger.info("Copia local da fonte confirmada: %s", copia)

        if data_corte > hoje:
            raise ValueError(
                f"A maior Data da Liberacao valida ({data_corte}) esta no futuro "
                "em relacao a data operacional do computador."
            )
        if (data_corte.year, data_corte.month) != (competencia_atual.year, competencia_atual.month):
            raise ValueError(
                "A planilha selecionada nao pertence a competencia atual. "
                "A comparacao foi interrompida para evitar usar dados de outro mes."
            )

        validar_competencia_referencia(ref_competencia, data_corte, logger)
        movimentos = consolidar_movimentacoes(liberados, data_corte, logger)
        # O corte dos dados indica ate quando existem liberacoes na planilha.
        # A avaliacao dos prazos deve usar a data operacional da execucao,
        # inclusive quando nenhuma nova liberacao ocorreu no proprio dia.
        abas, _, metadata = montar_comparacao(
            referencia,
            movimentos,
            data_corte,
            logger,
            data_avaliacao=hoje,
        )

        if data_corte < hoje:
            logger.warning(
                "Dados da competencia atual estao disponiveis somente ate %s. "
                "O relatorio sera identificado com esse corte real.",
                data_corte.strftime("%d/%m/%Y"),
            )

        relatorio = salvar_relatorio(
            abas,
            metadata,
            arquivo_origem,
            modificado_em,
            ref_competencia,
            logger,
        )
        resultado_monday = integrar_monday_criar_itens(abas, metadata, logger)

        logger.info("=" * 72)
        logger.info("EXECUCAO CONCLUIDA")
        logger.info("Dados considerados ate: %s", data_corte.strftime("%d/%m/%Y"))
        logger.info("Combinacoes empresa + tipo na referencia: %d", metadata["empresas_referencia"])
        logger.info("Novas cargas (empresa + tipo) sem referencia: %d", metadata["novas_cargas"])
        logger.info("Relatorio salvo: %s", relatorio)
        if resultado_monday is None:
            logger.warning("Integracao Monday nao foi executada.")
        else:
            logger.info(
                "Monday: %d item(ns) criado(s), %d ignorado(s).",
                resultado_monday["itens_criados"],
                resultado_monday["itens_ja_existentes_ignorados"],
            )
        logger.info("Referencia principal vigente: %s", ARQUIVO_REFERENCIA)
        logger.info("Envio por e-mail: fora do escopo desta versao.")
        logger.info("Classificacoes Menor e Nao pagou sao encaminhadas ao Monday.")
        logger.info("Pagamentos posteriores atualizam somente o relatorio; o Monday nao e alterado.")
        logger.info("=" * 72)
        return 0

    except Exception:
        logger.exception("ERRO NA COMPARACAO, FECHAMENTO OU INTEGRACAO")
        return 1


if __name__ == "__main__":
# Permite cadastrar/remover a credencial sem iniciar a rotina diaria de comparacao.
    if "--configurar-token-monday" in sys.argv:
        raise SystemExit(configurar_token_monday())
    if "--remover-token-monday" in sys.argv:
        raise SystemExit(remover_token_monday())
    raise SystemExit(main())
