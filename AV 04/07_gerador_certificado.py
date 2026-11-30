"""
Projeto Aplicado I - UniSENAI Santa Catarina
AV 04: Finalização da Construção do MVP e Geração do Executável
Empresa parceira: Schulz S.A.
Grupo: Otávio Modolon Neto, Thiago Neves Gomes, Lucas Antunes Severino

Módulo integrado de ingestão (ETL) e gerador de certificados de calibração.

O que este arquivo faz:
    1. Lê a planilha de entrada (.xlsx ou .xlsm) com as abas Tecnicos,
       Equipamentos e Medicoes.
    2. Aplica as regras de higienização da AV 01 (marcadores de ausência,
       códigos com pontuação, temperatura em texto, datas, vírgula decimal,
       nomenclatura das características e caracteres inválidos).
    3. Grava os registros no SQLite usando as classes da AV 03
       (04_classes.py). Linha com problema é recusada e vai para o relatório
       de importação, sem interromper as demais.
    4. Consulta a calibração com JOIN entre medicao, equipamento e tecnico,
       recalcula o status de cada medição e emite o certificado com o
       resultado final APROVADO ou REPROVADO.

Interface:
    Sem argumentos, abre a janela de operação (tkinter). Com argumentos,
    funciona pelo terminal, o que permite testar no VS Code:

        python 07_gerador_certificado.py --novo-banco --importar planilha_entrada_exemplo.xlsx
        python 07_gerador_certificado.py --listar
        python 07_gerador_certificado.py --emitir 7031208 2026-08-13
        python 07_gerador_certificado.py --emitir-todos

Depende só da biblioteca padrão do Python 3.8 ou superior. A planilha é lida
com zipfile e xml, sem pacote externo, para que o executável não tenha
dependência a instalar.
"""

import argparse
import html
import importlib
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import unicodedata
import webbrowser
import zipfile
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta
from pathlib import Path

NOME_APLICACAO = "Schulz Calibração - Emissão de Certificados (MVP)"
VERSAO = "1.0 (AV 04)"


# ---------------------------------------------------------------------
# Pastas: código-fonte no VS Code ou executável gerado pelo PyInstaller
# ---------------------------------------------------------------------

def pasta_base():
    """Pasta onde ficam o banco e os certificados emitidos.

    No executável é a pasta do próprio .exe, e não a pasta temporária onde
    o PyInstaller descompacta os arquivos, que é apagada ao fechar.
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def pasta_recursos():
    """Pasta onde estão 03_banco.sql e 04_classes.py (dentro do .exe ou não)."""
    return Path(getattr(sys, "_MEIPASS", pasta_base()))


def _carregar_classes():
    """Carrega o 04_classes.py da AV 03.

    O nome começa com número, por isso o import é feito pelo importlib. Se
    o módulo não estiver no caminho de importação, é carregado pelo arquivo.
    """
    try:
        return importlib.import_module("04_classes")
    except ModuleNotFoundError:
        caminho = pasta_recursos() / "04_classes.py"
        especificacao = importlib.util.spec_from_file_location("04_classes", caminho)
        modulo = importlib.util.module_from_spec(especificacao)
        especificacao.loader.exec_module(modulo)
        sys.modules["04_classes"] = modulo
        return modulo


classes = _carregar_classes()
Tecnico = classes.Tecnico
Equipamento = classes.Equipamento
Medicao = classes.Medicao
BancoDados = classes.BancoDados
ErroValidacao = classes.ErroValidacao
ErroBanco = classes.ErroBanco


# ---------------------------------------------------------------------
# Leitura da planilha .xlsx sem biblioteca externa
# ---------------------------------------------------------------------

class ErroPlanilha(Exception):
    """Arquivo que não é uma planilha válida ou sem as abas esperadas."""


class LeitorXlsx:
    """Lê os valores das células de um arquivo .xlsx/.xlsm.

    O .xlsx é um arquivo zip com XMLs dentro. Os textos ficam em
    sharedStrings.xml e cada aba em worksheets/sheetN.xml. Fórmulas não são
    recalculadas: vale o último valor salvo pelo Excel.
    """

    NS = {
        "m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
        "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
        "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
    }

    def __init__(self, caminho):
        self.caminho = Path(caminho)
        if not self.caminho.exists():
            raise ErroPlanilha(f"arquivo não encontrado: {self.caminho}")
        try:
            self._zip = zipfile.ZipFile(self.caminho)
        except zipfile.BadZipFile:
            raise ErroPlanilha(
                f"{self.caminho.name} não é uma planilha .xlsx válida "
                "(salve no Excel como 'Pasta de Trabalho do Excel')") from None
        try:
            self._textos = self._ler_textos_compartilhados()
            self._abas = self._ler_abas()
        except (KeyError, ET.ParseError):
            self._zip.close()
            raise ErroPlanilha(f"{self.caminho.name} não é uma planilha do Excel") from None

    def fechar(self):
        self._zip.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.fechar()
        return False

    def _xml(self, nome):
        return ET.fromstring(self._zip.read(nome))

    def _ler_textos_compartilhados(self):
        if "xl/sharedStrings.xml" not in self._zip.namelist():
            return []
        raiz = self._xml("xl/sharedStrings.xml")
        textos = []
        for si in raiz.findall("m:si", self.NS):
            # Texto com formatação mista vem dividido em vários <t>.
            textos.append("".join(t.text or "" for t in si.iter(f"{{{self.NS['m']}}}t")))
        return textos

    def _ler_abas(self):
        livro = self._xml("xl/workbook.xml")
        relacoes = self._xml("xl/_rels/workbook.xml.rels")
        alvos = {r.get("Id"): r.get("Target") for r in relacoes.findall("rel:Relationship", self.NS)}
        abas = {}
        for aba in livro.findall("m:sheets/m:sheet", self.NS):
            alvo = alvos[aba.get(f"{{{self.NS['r']}}}id")].lstrip("/")
            if not alvo.startswith("xl/"):
                alvo = "xl/" + alvo
            abas[aba.get("name")] = alvo
        return abas

    @property
    def abas(self):
        return list(self._abas)

    @staticmethod
    def _coluna(referencia):
        """'C12' -> 2 (índice da coluna, começando em zero)."""
        indice = 0
        for letra in re.match(r"[A-Z]+", referencia).group():
            indice = indice * 26 + (ord(letra) - 64)
        return indice - 1

    def linhas(self, nome_aba):
        """Devolve [(número da linha no Excel, [valores])]."""
        raiz = self._xml(self._abas[nome_aba])
        resultado = []
        for linha in raiz.iter(f"{{{self.NS['m']}}}row"):
            valores = []
            for celula in linha.findall("m:c", self.NS):
                coluna = self._coluna(celula.get("r"))
                while len(valores) < coluna:
                    valores.append(None)
                valores.append(self._valor(celula))
            resultado.append((int(linha.get("r")), valores))
        return resultado

    def _valor(self, celula):
        tipo = celula.get("t")
        if tipo == "inlineStr":
            return "".join(t.text or "" for t in celula.iter(f"{{{self.NS['m']}}}t"))
        v = celula.find("m:v", self.NS)
        if v is None or v.text is None:
            return None
        if tipo == "s":
            return self._textos[int(v.text)]
        if tipo in ("str", "e"):        # resultado de fórmula em texto, ou erro (#VALUE!)
            return v.text
        if tipo == "b":
            return v.text == "1"
        try:
            return float(v.text)
        except ValueError:
            return v.text


# ---------------------------------------------------------------------
# Regras de higienização da AV 01
# ---------------------------------------------------------------------

def sem_acento(texto):
    return "".join(c for c in unicodedata.normalize("NFKD", texto)
                   if not unicodedata.combining(c))


class Higienizacao:
    """Funções de saneamento aplicadas a cada célula antes da gravação.

    Cada correção feita é contada por tipo, e o total aparece no relatório
    da importação.
    """

    # Formas de "não tem valor" encontradas nas planilhas da Schulz (A01),
    # mais os erros de fórmula do Excel, que também não são dado.
    MARCADORES_NULOS = {
        "", "-", "--", "---", "------", "00/00/0000", "0000-00-00",
        "nao consta", "nao informado", "nao se aplica", "n/a", "na", "nd",
        "#value!", "#name?", "#n/a", "#ref!", "#div/0!", "#num!", "#null!",
    }

    _CARACTERES_INVALIDOS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f​﻿]")

    def __init__(self):
        self.correcoes = {}

    def _contar(self, tipo):
        self.correcoes[tipo] = self.correcoes.get(tipo, 0) + 1

    # --- texto ---------------------------------------------------------

    def texto(self, valor):
        """Texto limpo, ou None quando a célula representa ausência."""
        if valor is None:
            return None
        if isinstance(valor, bool):
            return "sim" if valor else "nao"
        if isinstance(valor, float):
            # O Excel guarda 10234 como 10234.0; matrícula e código são texto.
            return str(int(valor)) if valor.is_integer() else repr(valor)
        original = str(valor)
        limpo = self._CARACTERES_INVALIDOS.sub("", original)
        limpo = limpo.replace(" ", " ")
        limpo = re.sub(r"\s+", " ", limpo).strip()
        if limpo != original.strip():
            self._contar("caracteres inválidos ou espaços extras removidos")
        chave = sem_acento(limpo).lower()
        if chave in self.MARCADORES_NULOS or re.fullmatch(r"-+", chave):
            if original != "":
                self._contar("marcador de ausência convertido em nulo")
            return None
        return limpo

    def codigo(self, valor):
        """Código de equipamento só com dígitos: 500.011 e 500011 são o mesmo (A13)."""
        texto = self.texto(valor)
        if texto is None:
            return None
        digitos = "".join(c for c in texto if c.isdigit())
        if digitos != texto:
            self._contar("código com pontuação padronizado")
        return digitos or None

    def nomenclatura(self, valor):
        """Característica em maiúsculas, sem acento e com sublinhado: POSICAO_FURO_2."""
        texto = self.texto(valor)
        if texto is None:
            return None
        padrao = re.sub(r"[^A-Z0-9]+", "_", sem_acento(texto).upper()).strip("_")
        if padrao != texto:
            self._contar("nomenclatura de característica padronizada")
        return padrao or None

    def dominio(self, valor):
        """Valor de lista (função, tipo) em minúsculas e sem acento."""
        texto = self.texto(valor)
        if texto is None:
            return None
        return sem_acento(texto).lower()

    def sim_nao(self, valor):
        texto = self.dominio(valor)
        return texto in ("sim", "s", "1", "x", "true", "verdadeiro")

    # --- números -------------------------------------------------------

    def numero(self, valor):
        """Número a partir de célula numérica ou de texto como '0,0124' ou '20,4°'."""
        if valor is None or isinstance(valor, bool):
            return None
        if isinstance(valor, (int, float)):
            return float(valor)
        texto = self.texto(valor)
        if texto is None:
            return None
        limpo = re.sub(r"[°ºCcmM\s]", "", texto)
        if "," in limpo:
            limpo = limpo.replace(".", "").replace(",", ".")
            self._contar("número com vírgula decimal convertido")
        if limpo != texto and "," not in texto:
            self._contar("unidade removida do número (°C, mm)")
        try:
            return float(limpo)
        except ValueError:
            raise ErroValidacao(f"valor numérico inválido: {texto}") from None

    def inteiro(self, valor, padrao=None):
        numero = self.numero(valor)
        if numero is None:
            return padrao
        if not float(numero).is_integer():
            raise ErroValidacao(f"esperado número inteiro: {valor}")
        return int(numero)

    # --- datas ---------------------------------------------------------

    def data(self, valor):
        """Data em AAAA-MM-DD a partir de data do Excel ou de texto (A12)."""
        if valor is None or isinstance(valor, bool):
            return None
        if isinstance(valor, float):
            # Data do Excel: dias desde 30/12/1899.
            self._contar("data do Excel convertida para AAAA-MM-DD")
            return (date(1899, 12, 30) + timedelta(days=int(valor))).isoformat()
        texto = self.texto(valor)
        if texto is None:
            return None
        texto = texto.split(" ")[0]
        for formato in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y"):
            try:
                convertida = datetime.strptime(texto, formato).date().isoformat()
            except ValueError:
                continue
            if convertida != texto:
                self._contar("data convertida para AAAA-MM-DD")
            return convertida
        raise ErroValidacao(f"data inválida: {valor}")

    def hora(self, valor):
        """Hora em HH:MM:SS a partir de fração do dia do Excel ou de texto."""
        if valor is None or isinstance(valor, bool):
            return None
        if isinstance(valor, float):
            segundos = round((valor % 1) * 86400)
            return f"{segundos // 3600:02d}:{segundos % 3600 // 60:02d}:{segundos % 60:02d}"
        texto = self.texto(valor)
        if texto is None:
            return None
        partes = re.fullmatch(r"(\d{1,2})[:h](\d{2})(?::(\d{2}))?", texto)
        if not partes:
            raise ErroValidacao(f"hora inválida: {valor}")
        h, m, s = partes.groups()
        return f"{int(h):02d}:{int(m):02d}:{int(s or 0):02d}"

    def num_certificado(self, valor):
        """Número do certificado no formato 00091/2026."""
        texto = self.texto(valor)
        if texto is None:
            return None
        partes = re.fullmatch(r"(\d{1,5})\s*/\s*(\d{4})", texto)
        if not partes:
            raise ErroValidacao(f"número de certificado fora do formato NNNNN/AAAA: {texto}")
        numero = f"{int(partes.group(1)):05d}/{partes.group(2)}"
        if numero != texto:
            self._contar("número de certificado padronizado")
        return numero


# ---------------------------------------------------------------------
# Ingestão (ETL): planilha -> higienização -> SQLite
# ---------------------------------------------------------------------

class RelatorioImportacao:
    """Contagem por aba e lista de linhas recusadas, com o motivo."""

    def __init__(self, arquivo):
        self.arquivo = Path(arquivo).name
        self.inicio = datetime.now()
        self.abas = {}
        self.ocorrencias = []
        self.correcoes = {}

    def aba(self, nome):
        return self.abas.setdefault(nome, {"lidas": 0, "gravadas": 0,
                                           "ja_cadastradas": 0, "recusadas": 0})

    def recusar(self, aba, linha, motivo):
        self.aba(aba)["recusadas"] += 1
        self.ocorrencias.append((aba, linha, motivo))

    @property
    def total_recusadas(self):
        return sum(c["recusadas"] for c in self.abas.values())

    def texto(self):
        linhas = [
            "RELATÓRIO DE IMPORTAÇÃO",
            f"Planilha: {self.arquivo}",
            f"Data: {self.inicio:%d/%m/%Y %H:%M:%S}",
            "",
            f"{'Aba':<14}{'Lidas':>7}{'Gravadas':>10}{'Já cadastradas':>16}{'Recusadas':>11}",
        ]
        for nome, c in self.abas.items():
            linhas.append(f"{nome:<14}{c['lidas']:>7}{c['gravadas']:>10}"
                          f"{c['ja_cadastradas']:>16}{c['recusadas']:>11}")
        linhas += ["", "Correções de higienização aplicadas:"]
        if self.correcoes:
            for tipo, qtd in sorted(self.correcoes.items(), key=lambda x: -x[1]):
                linhas.append(f"  {qtd:>4}  {tipo}")
        else:
            linhas.append("  nenhuma")
        linhas += ["", "Linhas recusadas:"]
        if self.ocorrencias:
            for aba, linha, motivo in self.ocorrencias:
                linhas.append(f"  {aba}, linha {linha}: {motivo}")
        else:
            linhas.append("  nenhuma")
        return "\n".join(linhas)


class ImportadorPlanilha:
    """Leva a planilha de entrada para as tabelas tecnico, equipamento e medicao.

    A ordem importa: técnicos e equipamentos primeiro, porque a medição
    aponta para eles por chave estrangeira.
    """

    ABAS = ("tecnicos", "equipamentos", "medicoes")

    COLUNAS = {
        "tecnicos": ("matricula", "nome", "setor", "funcao", "pode_assinar"),
        "equipamentos": ("codigo", "tag", "denominacao", "tipo", "fabricante",
                         "modelo", "num_serie", "resolucao_mm",
                         "num_certificado_padrao", "data_ult_calibracao",
                         "data_prox_calibracao"),
        "medicoes": ("codigo_instrumento", "codigo_padrao", "matricula_executante",
                     "solicitante", "data_execucao", "hora", "temperatura",
                     "caracteristica", "sequencia", "valor_nominal",
                     "tol_superior", "tol_inferior", "valor_medido",
                     "num_certificado"),
    }

    OBRIGATORIAS = {
        "tecnicos": ("nome", "funcao"),
        "equipamentos": ("codigo", "denominacao", "tipo"),
        "medicoes": ("codigo_instrumento", "codigo_padrao", "matricula_executante",
                     "data_execucao", "caracteristica", "valor_nominal",
                     "tol_superior", "tol_inferior", "valor_medido"),
    }

    def __init__(self, banco):
        self.banco = banco
        self.h = Higienizacao()

    @staticmethod
    def _chave(texto):
        return re.sub(r"[^a-z0-9]+", "_", sem_acento(str(texto or "")).lower()).strip("_")

    def importar(self, caminho):
        relatorio = RelatorioImportacao(caminho)
        with LeitorXlsx(caminho) as leitor:
            abas = {self._chave(nome): nome for nome in leitor.abas}
            faltando = [a for a in self.ABAS if a not in abas]
            if faltando:
                raise ErroPlanilha(
                    "a planilha precisa das abas Tecnicos, Equipamentos e Medicoes; "
                    f"faltando: {', '.join(faltando)}")
            for aba in self.ABAS:
                registros = self._registros(leitor, abas[aba], aba)
                tratar = getattr(self, f"_gravar_{aba}")
                for numero_linha, campos in registros:
                    relatorio.aba(aba)["lidas"] += 1
                    try:
                        situacao = tratar(campos)
                        relatorio.aba(aba)[situacao] += 1
                    except (ErroValidacao, ErroBanco) as erro:
                        relatorio.recusar(aba, numero_linha, str(erro))
        relatorio.correcoes = dict(self.h.correcoes)
        return relatorio

    def _registros(self, leitor, nome_aba, aba):
        """Localiza o cabeçalho e devolve cada linha como dicionário."""
        linhas = leitor.linhas(nome_aba)
        esperadas = self.COLUNAS[aba]
        for posicao, (_, valores) in enumerate(linhas):
            chaves = [self._chave(v) for v in valores]
            if set(self.OBRIGATORIAS[aba]) <= set(chaves):
                indice = {c: i for i, c in enumerate(chaves) if c in esperadas}
                break
        else:
            raise ErroPlanilha(
                f"aba {nome_aba}: cabeçalho não encontrado; colunas obrigatórias: "
                f"{', '.join(self.OBRIGATORIAS[aba])}")
        registros = []
        for numero_linha, valores in linhas[posicao + 1:]:
            campos = {c: (valores[i] if i < len(valores) else None) for c, i in indice.items()}
            # Linha só com espaços ou marcadores não é registro (189 células com
            # " " simulando vazio na aba Registro, Entrega 01).
            if all(self.h.texto(v) is None for v in campos.values()):
                continue
            registros.append((numero_linha, campos))
        return registros

    def _obrigatorio(self, valor, campo):
        if valor is None:
            raise ErroValidacao(f"campo obrigatório sem valor: {campo}")
        return valor

    # --- técnicos ------------------------------------------------------

    def _buscar_tecnico(self, matricula=None, nome=None, funcao=None):
        if matricula:
            return self.banco.buscar_tecnico_por_matricula(matricula)
        linhas = self.banco._consultar(
            "SELECT * FROM tecnico WHERE lower(nome) = lower(?) AND funcao = ?",
            (nome, funcao))
        return Tecnico.de_linha(linhas[0]) if linhas else None

    def _gravar_tecnicos(self, c):
        tecnico = Tecnico(nome=self.h.texto(c.get("nome")),
                          funcao=self.h.dominio(c.get("funcao")) or "",
                          matricula=self.h.codigo(c.get("matricula")),
                          setor=self.h.texto(c.get("setor")),
                          pode_assinar=self.h.sim_nao(c.get("pode_assinar")))
        if self._buscar_tecnico(tecnico.matricula, tecnico.nome, tecnico.funcao):
            return "ja_cadastradas"
        self.banco.inserir_tecnico(tecnico)
        return "gravadas"

    # --- equipamentos --------------------------------------------------

    def _gravar_equipamentos(self, c):
        codigo = self._obrigatorio(self.h.codigo(c.get("codigo")), "código do equipamento")
        equipamento = Equipamento(
            codigo=codigo,
            denominacao=self.h.texto(c.get("denominacao")),
            tipo=self.h.dominio(c.get("tipo")) or "",
            tag=self.h.texto(c.get("tag")),
            fabricante=self.h.texto(c.get("fabricante")),
            modelo=self.h.texto(c.get("modelo")),
            num_serie=self.h.texto(c.get("num_serie")),
            resolucao_mm=self.h.numero(c.get("resolucao_mm")),
            num_certificado_padrao=self.h.texto(c.get("num_certificado_padrao")),
            data_ult_calibracao=self.h.data(c.get("data_ult_calibracao")),
            data_prox_calibracao=self.h.data(c.get("data_prox_calibracao")))
        if self._buscar_equipamento(equipamento.codigo):
            return "ja_cadastradas"
        self.banco.inserir_equipamento(equipamento)
        return "gravadas"

    def _buscar_equipamento(self, codigo):
        linhas = self.banco._consultar("SELECT * FROM equipamento WHERE codigo = ?", (codigo,))
        return Equipamento.de_linha(linhas[0]) if linhas else None

    # --- medições ------------------------------------------------------

    def _gravar_medicoes(self, c):
        cod_inst = self._obrigatorio(self.h.codigo(c.get("codigo_instrumento")),
                                     "código do instrumento")
        cod_pad = self._obrigatorio(self.h.codigo(c.get("codigo_padrao")), "código do padrão")
        matricula = self._obrigatorio(self.h.codigo(c.get("matricula_executante")),
                                      "matrícula do executante")

        instrumento = self._buscar_equipamento(cod_inst)
        if instrumento is None:
            raise ErroValidacao(f"instrumento {cod_inst} não cadastrado na aba Equipamentos")
        padrao = self._buscar_equipamento(cod_pad)
        if padrao is None:
            raise ErroValidacao(f"padrão {cod_pad} não cadastrado na aba Equipamentos")
        executante = self.banco.buscar_tecnico_por_matricula(matricula)
        if executante is None:
            raise ErroValidacao(f"executante de matrícula {matricula} não cadastrado")

        solicitante_id = None
        nome_solicitante = self.h.texto(c.get("solicitante"))
        if nome_solicitante:
            solicitante = self._buscar_tecnico(nome=nome_solicitante, funcao="solicitante")
            if solicitante is None:
                raise ErroValidacao(f"solicitante '{nome_solicitante}' não cadastrado")
            solicitante_id = solicitante.id_tecnico

        data = self._obrigatorio(self.h.data(c.get("data_execucao")), "data de execução")
        hora = self.h.hora(c.get("hora"))
        data_execucao = f"{data} {hora}" if hora else data

        temperatura = c.get("temperatura")
        temperatura = self.h.texto(temperatura) if isinstance(temperatura, str) else temperatura

        medicao = Medicao(
            equipamento_id=instrumento.id_equipamento,
            padrao_id=padrao.id_equipamento,
            tecnico_id=executante.id_tecnico,
            solicitante_id=solicitante_id,
            num_certificado=self.h.num_certificado(c.get("num_certificado")),
            data_execucao=data_execucao,
            temperatura_c=temperatura,     # a classe converte '20,4°' em 20.4 (A25)
            caracteristica=self._obrigatorio(self.h.nomenclatura(c.get("caracteristica")),
                                             "característica"),
            sequencia_medicao=self.h.inteiro(c.get("sequencia"), padrao=1),
            valor_nominal=self._obrigatorio(self.h.numero(c.get("valor_nominal")), "valor nominal"),
            tol_superior=self._obrigatorio(self.h.numero(c.get("tol_superior")), "tolerância superior"),
            tol_inferior=self._obrigatorio(self.h.numero(c.get("tol_inferior")), "tolerância inferior"),
            valor_medido=self._obrigatorio(self.h.numero(c.get("valor_medido")), "valor medido"))
        # inserir_medicao confere a vigência do padrão antes do INSERT.
        try:
            self.banco.inserir_medicao(medicao)
        except ErroBanco as erro:
            if "duplicado" in str(erro):
                raise ErroBanco(
                    f"medição {medicao.caracteristica} #{medicao.sequencia_medicao} de "
                    f"{_data_br(data_execucao)} já está gravada (registro duplicado)") from erro
            raise
        return "gravadas"


# ---------------------------------------------------------------------
# Motor de emissão de certificados
# ---------------------------------------------------------------------

class Certificado:
    """Resultado de uma emissão: dados consultados, status e arquivos gerados."""

    def __init__(self, numero, cabecalho, medicoes, signatario):
        self.numero = numero
        self.cabecalho = cabecalho
        self.medicoes = medicoes            # lista de objetos Medicao
        self.signatario = signatario
        self.emitido_em = datetime.now()
        self.arquivo_html = None
        self.arquivo_pdf = None

    @property
    def reprovadas(self):
        return [m for m in self.medicoes if m.status == Medicao.REPROVADO]

    @property
    def resultado(self):
        """A calibração é aprovada só se todas as medições estiverem aprovadas."""
        return Medicao.REPROVADO if self.reprovadas else Medicao.APROVADO

    def resumo(self):
        c = self.cabecalho
        linhas = [
            f"Certificado nº {self.numero}",
            f"Instrumento: {c['instrumento']} | código {c['codigo_instrumento']} | TAG {c['tag'] or '-'}",
            f"Executado em {_data_br(c['data_execucao'])} por {c['executante']}",
            f"Padrão: {c['padrao']} ({c['codigo_padrao']}), válido até {_data_br(c['validade_padrao'])}",
            f"Medições: {len(self.medicoes)} | aprovadas: {len(self.medicoes) - len(self.reprovadas)}"
            f" | reprovadas: {len(self.reprovadas)}",
        ]
        for m in self.reprovadas:
            linhas.append(f"  REPROVADA: {m.caracteristica} #{m.sequencia_medicao} medido "
                          f"{m.valor_medido:.4f}, limites {m.limite_inferior:.3f} a "
                          f"{m.limite_superior:.3f}")
        linhas.append(f"RESULTADO DA CALIBRAÇÃO: {self.resultado}")
        return "\n".join(linhas)


def _data_br(texto):
    if not texto:
        return "-"
    texto = str(texto)
    try:
        d = date.fromisoformat(texto[:10])
    except ValueError:
        return texto
    hora = texto[11:16]
    return f"{d:%d/%m/%Y}" + (f" {hora}" if hora else "")


class GeradorCertificado:
    """Consulta o SQLite e emite o certificado de uma calibração.

    Uma calibração é o conjunto de medições do mesmo instrumento na mesma
    data de execução.
    """

    CONSULTA = """
        SELECT inst.id               AS instrumento_id,
               inst.codigo           AS codigo_instrumento,
               inst.tag              AS tag,
               inst.denominacao      AS instrumento,
               inst.fabricante       AS fabricante_instrumento,
               inst.modelo           AS modelo_instrumento,
               inst.num_serie        AS serie_instrumento,
               inst.resolucao_mm     AS resolucao_mm,
               pad.codigo            AS codigo_padrao,
               pad.denominacao       AS padrao,
               pad.fabricante        AS fabricante_padrao,
               pad.modelo            AS modelo_padrao,
               pad.num_serie         AS serie_padrao,
               pad.num_certificado_padrao AS certificado_padrao,
               pad.data_prox_calibracao   AS validade_padrao,
               exe.nome              AS executante,
               exe.matricula         AS matricula_executante,
               sol.nome              AS solicitante,
               m.*
          FROM medicao m
          JOIN equipamento inst ON inst.id = m.equipamento_id
          JOIN equipamento pad  ON pad.id  = m.padrao_id
          JOIN tecnico exe      ON exe.id  = m.tecnico_id
     LEFT JOIN tecnico sol      ON sol.id  = m.solicitante_id
         WHERE m.equipamento_id = ? AND m.data_execucao = ?
         ORDER BY m.caracteristica, m.sequencia_medicao"""

    def __init__(self, banco, pasta_saida):
        self.banco = banco
        self.pasta_saida = Path(pasta_saida)

    def listar_calibracoes(self):
        return self.banco._consultar("""
            SELECT inst.id AS instrumento_id, inst.codigo, inst.tag, inst.denominacao,
                   m.data_execucao, MAX(m.num_certificado) AS num_certificado,
                   COUNT(*) AS medicoes,
                   SUM(CASE WHEN m.status = 'REPROVADO' THEN 1 ELSE 0 END) AS reprovadas
              FROM medicao m
              JOIN equipamento inst ON inst.id = m.equipamento_id
          GROUP BY inst.id, m.data_execucao
          ORDER BY m.data_execucao, inst.codigo""")

    def localizar(self, codigo, data):
        """Acha a calibração pelo código do instrumento e pela data (AAAA-MM-DD)."""
        codigo = "".join(ch for ch in str(codigo) if ch.isdigit())
        for c in self.listar_calibracoes():
            if c["codigo"] == codigo and c["data_execucao"].startswith(str(data)):
                return c["instrumento_id"], c["data_execucao"]
        raise ErroValidacao(f"nenhuma calibração do instrumento {codigo} em {data}")

    def proximo_numero(self, ano):
        linhas = self.banco._consultar(
            "SELECT num_certificado FROM medicao WHERE num_certificado LIKE ?", (f"%/{ano}",))
        maior = max((int(l["num_certificado"].split("/")[0]) for l in linhas), default=0)
        return f"{maior + 1:05d}/{ano}"

    def _signatario(self):
        linhas = self.banco._consultar(
            "SELECT * FROM tecnico WHERE funcao = 'signatario' AND pode_assinar = 1 "
            "ORDER BY id LIMIT 1")
        return Tecnico.de_linha(linhas[0]) if linhas else None

    def emitir(self, instrumento_id, data_execucao, gerar_pdf=True):
        linhas = self.banco._consultar(self.CONSULTA, (instrumento_id, data_execucao))
        if not linhas:
            raise ErroValidacao("calibração sem medições gravadas")

        # O status é recalculado pela classe Medicao a partir dos valores
        # gravados, e não copiado da coluna status: o certificado segue a
        # regra metrológica, não o que foi digitado.
        medicoes = [Medicao.de_linha(l) for l in linhas]

        numero = linhas[0]["num_certificado"]
        if not numero:
            numero = self.proximo_numero(datetime.now().year)
            self.banco.registrar_certificado(instrumento_id, data_execucao, numero)

        certificado = Certificado(numero, dict(linhas[0]), medicoes, self._signatario())
        self.pasta_saida.mkdir(parents=True, exist_ok=True)
        base = f"Certificado_{numero.replace('/', '-')}_{certificado.cabecalho['codigo_instrumento']}"
        certificado.arquivo_html = self.pasta_saida / f"{base}.html"
        certificado.arquivo_html.write_text(self._html(certificado), encoding="utf-8")
        if gerar_pdf:
            certificado.arquivo_pdf = gerar_pdf_do_html(certificado.arquivo_html)
        return certificado

    # --- documento -----------------------------------------------------

    @staticmethod
    def _n(valor, casas=3):
        if valor is None:
            return "-"
        return f"{valor:.{casas}f}".replace(".", ",")

    def _html(self, cert):
        c = cert.cabecalho
        e = html.escape
        n = self._n

        def campo(rotulo, valor):
            return f"<tr><th>{e(rotulo)}</th><td>{e(str(valor) if valor not in (None, '') else '-')}</td></tr>"

        linhas_tabela = []
        for m in cert.medicoes:
            classe = "ok" if m.status == Medicao.APROVADO else "nok"
            linhas_tabela.append(
                f"<tr class='{classe}'><td class='esq'>{e(m.caracteristica)}</td>"
                f"<td>{m.sequencia_medicao}</td><td>{n(m.valor_nominal)}</td>"
                f"<td>{n(m.tol_inferior)}</td><td>{n(m.tol_superior)}</td>"
                f"<td>{n(m.limite_inferior)}</td><td>{n(m.limite_superior)}</td>"
                f"<td>{n(m.valor_medido, 4)}</td><td>{n(m.erro, 4)}</td>"
                f"<td class='st'>{m.status}</td></tr>")

        temperatura = f"{c['temperatura_c']:.1f} °C".replace(".", ",") if c["temperatura_c"] is not None else "-"
        resolucao = f"{c['resolucao_mm']} mm".replace(".", ",") if c["resolucao_mm"] else "-"
        padrao_desc = " ".join(x for x in (c["padrao"], c["fabricante_padrao"], c["modelo_padrao"]) if x)
        assinatura = (f"{e(cert.signatario.nome)}<br><small>Signatário autorizado</small>"
                      if cert.signatario else "<small>Signatário não cadastrado</small>")
        classe_res = "ok" if cert.resultado == Medicao.APROVADO else "nok"

        return f"""<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8">
<title>Certificado de Calibração nº {e(cert.numero)}</title>
<style>
  @page {{ size: A4; margin: 15mm; }}
  body {{ font-family: Arial, Helvetica, sans-serif; font-size: 10pt; color: #111; max-width: 190mm; margin: 0 auto; }}
  h1 {{ font-size: 15pt; margin: 0; }}
  h2 {{ font-size: 10.5pt; background: #1f3864; color: #fff; padding: 3px 6px; margin: 14px 0 4px; }}
  .topo {{ display: flex; justify-content: space-between; align-items: flex-end; border-bottom: 2px solid #1f3864; padding-bottom: 6px; }}
  .num {{ font-size: 12pt; font-weight: bold; text-align: right; }}
  table {{ border-collapse: collapse; width: 100%; }}
  .dados th {{ text-align: left; width: 32%; font-weight: normal; color: #444; padding: 2px 4px; }}
  .dados td {{ padding: 2px 4px; }}
  .duas {{ display: flex; gap: 16px; }} .duas > div {{ flex: 1; }}
  .res th, .res td {{ border: 1px solid #999; padding: 3px 4px; text-align: right; font-size: 9pt; }}
  .res th {{ background: #e7ebf3; text-align: center; }}
  .res td.esq {{ text-align: left; }} .res td.st {{ text-align: center; font-weight: bold; }}
  tr.nok td {{ background: #fde2e2; }} tr.nok td.st {{ color: #a10000; }} tr.ok td.st {{ color: #0b6b1d; }}
  .final {{ margin-top: 14px; padding: 10px; text-align: center; font-size: 14pt; font-weight: bold; border: 2px solid; }}
  .final.ok {{ color: #0b6b1d; border-color: #0b6b1d; background: #e6f4e8; }}
  .final.nok {{ color: #a10000; border-color: #a10000; background: #fde2e2; }}
  .notas {{ font-size: 8.5pt; color: #333; margin-top: 10px; }}
  .assin {{ display: flex; justify-content: space-around; margin-top: 36px; text-align: center; }}
  .assin div {{ border-top: 1px solid #000; width: 40%; padding-top: 4px; }}
  .rodape {{ font-size: 7.5pt; color: #666; margin-top: 18px; border-top: 1px solid #ccc; padding-top: 4px; }}
</style></head><body>
<div class="topo">
  <div><h1>CERTIFICADO DE CALIBRAÇÃO</h1>Schulz S.A. · Laboratório de Metrologia</div>
  <div class="num">Nº {e(cert.numero)}<br><small>Emitido em {cert.emitido_em:%d/%m/%Y}</small></div>
</div>

<div class="duas">
<div><h2>Instrumento calibrado</h2><table class="dados">
{campo("Denominação", c["instrumento"])}
{campo("Código", c["codigo_instrumento"])}
{campo("TAG", c["tag"])}
{campo("Fabricante / modelo", " ".join(x for x in (c["fabricante_instrumento"], c["modelo_instrumento"]) if x))}
{campo("Nº de série", c["serie_instrumento"])}
{campo("Resolução", resolucao)}
{campo("Solicitante", c["solicitante"])}
</table></div>
<div><h2>Padrão utilizado</h2><table class="dados">
{campo("Padrão", padrao_desc)}
{campo("Código", c["codigo_padrao"])}
{campo("Nº de série", c["serie_padrao"])}
{campo("Certificado do padrão", c["certificado_padrao"])}
{campo("Válido até", _data_br(c["validade_padrao"]))}
{campo("Data da calibração", _data_br(c["data_execucao"]))}
{campo("Temperatura ambiente", temperatura)}
</table></div>
</div>

<h2>Resultados da calibração (valores em mm)</h2>
<table class="res">
<tr><th>Característica</th><th>Seq.</th><th>Nominal</th><th>Tol. inf.</th><th>Tol. sup.</th>
<th>Lim. inf.</th><th>Lim. sup.</th><th>Medido</th><th>Erro</th><th>Status</th></tr>
{"".join(linhas_tabela)}
</table>

<div class="final {classe_res}">RESULTADO DA CALIBRAÇÃO: {cert.resultado}<br>
<small style="font-size:10pt;font-weight:normal">{len(cert.medicoes)} medições ·
{len(cert.medicoes) - len(cert.reprovadas)} aprovadas · {len(cert.reprovadas)} reprovadas</small></div>

<div class="notas">
Critério: a medição é APROVADA quando o valor medido está entre o limite inferior
(nominal + tolerância inferior) e o limite superior (nominal + tolerância superior).
A calibração é APROVADA somente se todas as medições estiverem aprovadas.
O padrão utilizado estava com a calibração vigente na data de execução.
</div>

<div class="assin">
  <div>{e(c["executante"])}<br><small>Executante · matrícula {e(c["matricula_executante"] or "-")}</small></div>
  <div>{assinatura}</div>
</div>

<div class="rodape">Documento gerado automaticamente a partir do banco SQLite pelo MVP
{e(NOME_APLICACAO)}, versão {e(VERSAO)}. Projeto Aplicado I, UniSENAI Santa Catarina.</div>
</body></html>
"""


def _localizar_navegador():
    """Edge ou Chrome, usados em modo invisível para salvar o certificado em PDF."""
    candidatos = []
    if os.name == "nt":
        for base in (os.environ.get("PROGRAMFILES(X86)"), os.environ.get("PROGRAMFILES"),
                     os.environ.get("LOCALAPPDATA")):
            if base:
                candidatos += [Path(base) / "Microsoft/Edge/Application/msedge.exe",
                               Path(base) / "Google/Chrome/Application/chrome.exe"]
    for nome in ("msedge", "google-chrome", "chromium", "chrome"):
        achado = shutil.which(nome)
        if achado:
            candidatos.append(Path(achado))
    return next((c for c in candidatos if c.exists()), None)


def gerar_pdf_do_html(arquivo_html):
    """Converte o certificado em PDF. Sem navegador, fica só o HTML."""
    navegador = _localizar_navegador()
    if navegador is None:
        return None
    arquivo_pdf = Path(arquivo_html).with_suffix(".pdf")
    comando = [str(navegador), "--headless", "--disable-gpu", "--no-pdf-header-footer",
               "--print-to-pdf-no-header", f"--print-to-pdf={arquivo_pdf}",
               Path(arquivo_html).resolve().as_uri()]
    if os.name != "nt":
        comando.insert(1, "--no-sandbox")
    opcoes = {"creationflags": 0x08000000} if os.name == "nt" else {}   # sem janela de console
    try:
        subprocess.run(comando, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       timeout=60, check=False, **opcoes)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return arquivo_pdf if arquivo_pdf.exists() else None


# ---------------------------------------------------------------------
# Aplicação: une banco, importador e gerador
# ---------------------------------------------------------------------

class Aplicacao:
    def __init__(self, caminho_banco=None, pasta_saida=None):
        base = pasta_base()
        self.caminho_banco = Path(caminho_banco or base / "certificados.db")
        self.pasta_saida = Path(pasta_saida or base / "certificados_emitidos")
        self.script_ddl = pasta_recursos() / "03_banco.sql"

    def abrir_banco(self, novo=False):
        """Abre o banco; cria as tabelas se for novo ou se o arquivo não existir."""
        precisa_criar = novo or not self.caminho_banco.exists()
        self.caminho_banco.parent.mkdir(parents=True, exist_ok=True)
        banco = BancoDados(str(self.caminho_banco)).conectar()
        if precisa_criar:
            banco.criar_estrutura(self.script_ddl)
        return banco

    def importar(self, caminho_planilha):
        with self.abrir_banco() as banco:
            relatorio = ImportadorPlanilha(banco).importar(caminho_planilha)
        self.pasta_saida.mkdir(parents=True, exist_ok=True)
        nome = f"Importacao_{relatorio.inicio:%Y%m%d_%H%M%S}.txt"
        (self.pasta_saida / nome).write_text(relatorio.texto(), encoding="utf-8")
        return relatorio

    def listar(self):
        with self.abrir_banco() as banco:
            return [dict(l) for l in GeradorCertificado(banco, self.pasta_saida).listar_calibracoes()]

    def emitir(self, instrumento_id, data_execucao, gerar_pdf=True):
        with self.abrir_banco() as banco:
            return GeradorCertificado(banco, self.pasta_saida).emitir(
                instrumento_id, data_execucao, gerar_pdf)

    def emitir_por_codigo(self, codigo, data, gerar_pdf=True):
        with self.abrir_banco() as banco:
            gerador = GeradorCertificado(banco, self.pasta_saida)
            return gerador.emitir(*gerador.localizar(codigo, data), gerar_pdf)


# ---------------------------------------------------------------------
# Interface gráfica (tkinter)
# ---------------------------------------------------------------------

def abrir_arquivo(caminho):
    if os.name == "nt":
        os.startfile(str(caminho))
    else:
        webbrowser.open(Path(caminho).resolve().as_uri())


class JanelaPrincipal:
    COLUNAS = ("codigo", "tag", "instrumento", "data", "medicoes", "reprovadas",
               "situacao", "certificado")

    def __init__(self, app):
        import tkinter as tk
        from tkinter import ttk, filedialog, messagebox, scrolledtext
        self.tk, self.ttk = tk, ttk
        self.filedialog, self.messagebox = filedialog, messagebox
        self.app = app

        self.raiz = tk.Tk()
        self.raiz.title(NOME_APLICACAO)
        self.raiz.geometry("980x620")
        self.raiz.minsize(820, 520)

        menu = tk.Menu(self.raiz)
        menu_banco = tk.Menu(menu, tearoff=0)
        menu_banco.add_command(label="Criar banco novo (apaga os dados)", command=self.novo_banco)
        menu_banco.add_separator()
        menu_banco.add_command(label="Sair", command=self.raiz.destroy)
        menu.add_cascade(label="Banco", menu=menu_banco)
        menu_ajuda = tk.Menu(menu, tearoff=0)
        menu_ajuda.add_command(label="Sobre", command=self.sobre)
        menu.add_cascade(label="Ajuda", menu=menu_ajuda)
        self.raiz.config(menu=menu)

        topo = ttk.Frame(self.raiz, padding=10)
        topo.pack(fill="x")
        ttk.Label(topo, text="Emissão de Certificados de Calibração",
                  font=("Segoe UI", 14, "bold")).pack(anchor="w")
        ttk.Label(topo, text=f"Banco de dados: {app.caminho_banco}").pack(anchor="w")

        botoes = ttk.Frame(self.raiz, padding=(10, 0))
        botoes.pack(fill="x")
        ttk.Button(botoes, text="1. Importar planilha...", command=self.importar).pack(side="left")
        ttk.Button(botoes, text="2. Emitir certificado", command=self.emitir).pack(side="left", padx=6)
        ttk.Button(botoes, text="Atualizar lista", command=self.atualizar).pack(side="left")
        ttk.Button(botoes, text="Abrir pasta de certificados",
                   command=self.abrir_pasta).pack(side="right")

        quadro = ttk.LabelFrame(self.raiz, text="Calibrações gravadas no banco", padding=6)
        quadro.pack(fill="both", expand=True, padx=10, pady=8)
        self.tabela = ttk.Treeview(quadro, columns=self.COLUNAS, show="headings", height=10)
        titulos = ("Código", "TAG", "Instrumento", "Data de execução", "Medições",
                   "Reprovadas", "Situação", "Certificado")
        larguras = (80, 80, 230, 130, 70, 80, 100, 100)
        for coluna, titulo, largura in zip(self.COLUNAS, titulos, larguras):
            self.tabela.heading(coluna, text=titulo)
            self.tabela.column(coluna, width=largura,
                               anchor="w" if coluna == "instrumento" else "center")
        self.tabela.tag_configure("REPROVADO", foreground="#a10000")
        self.tabela.tag_configure("APROVADO", foreground="#0b6b1d")
        self.tabela.bind("<Double-1>", lambda _e: self.emitir())
        rolagem = ttk.Scrollbar(quadro, orient="vertical", command=self.tabela.yview)
        self.tabela.configure(yscrollcommand=rolagem.set)
        self.tabela.pack(side="left", fill="both", expand=True)
        rolagem.pack(side="right", fill="y")

        self.resultado = tk.Label(self.raiz, text="Selecione uma calibração e clique em "
                                  "'Emitir certificado'.", font=("Segoe UI", 12, "bold"),
                                  anchor="w", padx=10)
        self.resultado.pack(fill="x")

        quadro_log = ttk.LabelFrame(self.raiz, text="Mensagens", padding=6)
        quadro_log.pack(fill="both", padx=10, pady=(4, 10))
        self.log = scrolledtext.ScrolledText(quadro_log, height=9, font=("Consolas", 9))
        self.log.pack(fill="both", expand=True)

        self.atualizar()
        self.escrever("Pronto. Comece importando a planilha de entrada.")

    def escrever(self, texto):
        self.log.insert("end", texto + "\n")
        self.log.see("end")

    def atualizar(self):
        self.tabela.delete(*self.tabela.get_children())
        try:
            calibracoes = self.app.listar()
        except (ErroBanco, ErroValidacao) as erro:
            self.escrever(f"ERRO: {erro}")
            return
        for c in calibracoes:
            situacao = Medicao.REPROVADO if c["reprovadas"] else Medicao.APROVADO
            self.tabela.insert("", "end", iid=f"{c['instrumento_id']}|{c['data_execucao']}",
                               tags=(situacao,),
                               values=(c["codigo"], c["tag"] or "-", c["denominacao"],
                                       _data_br(c["data_execucao"]), c["medicoes"],
                                       c["reprovadas"], situacao,
                                       c["num_certificado"] or "a emitir"))

    def importar(self):
        caminho = self.filedialog.askopenfilename(
            title="Selecione a planilha de entrada",
            filetypes=[("Planilhas Excel", "*.xlsx *.xlsm"), ("Todos os arquivos", "*.*")])
        if not caminho:
            return
        try:
            relatorio = self.app.importar(caminho)
        except (ErroPlanilha, ErroBanco, OSError) as erro:
            self.messagebox.showerror("Importação", str(erro))
            self.escrever(f"ERRO na importação: {erro}")
            return
        self.escrever(relatorio.texto())
        self.atualizar()
        gravadas = sum(c["gravadas"] for c in relatorio.abas.values())
        self.messagebox.showinfo(
            "Importação concluída",
            f"{gravadas} registros gravados e {relatorio.total_recusadas} linhas recusadas.\n"
            "O detalhe está no quadro de mensagens e na pasta de certificados.")

    def emitir(self):
        selecionada = self.tabela.selection()
        if not selecionada:
            self.messagebox.showwarning("Emitir certificado", "Selecione uma calibração na lista.")
            return
        instrumento_id, data_execucao = selecionada[0].split("|", 1)
        self.raiz.config(cursor="watch")
        self.raiz.update()
        try:
            cert = self.app.emitir(int(instrumento_id), data_execucao)
        except (ErroBanco, ErroValidacao) as erro:
            self.messagebox.showerror("Emitir certificado", str(erro))
            return
        finally:
            self.raiz.config(cursor="")
        aprovado = cert.resultado == Medicao.APROVADO
        self.resultado.config(text=f"Certificado nº {cert.numero}: {cert.resultado}",
                              fg="#0b6b1d" if aprovado else "#a10000")
        self.escrever("\n" + cert.resumo())
        arquivo = cert.arquivo_pdf or cert.arquivo_html
        self.escrever(f"Arquivo gerado: {arquivo}")
        self.atualizar()
        abrir_arquivo(arquivo)

    def abrir_pasta(self):
        self.app.pasta_saida.mkdir(parents=True, exist_ok=True)
        abrir_arquivo(self.app.pasta_saida)

    def novo_banco(self):
        if not self.messagebox.askyesno(
                "Criar banco novo",
                "Todos os técnicos, equipamentos e medições gravados serão apagados.\n"
                "Deseja continuar?", icon="warning"):
            return
        self.app.abrir_banco(novo=True).fechar()
        self.atualizar()
        self.escrever("Banco recriado a partir do 03_banco.sql.")

    def sobre(self):
        self.messagebox.showinfo("Sobre", f"{NOME_APLICACAO}\nVersão {VERSAO}\n\n"
                                 "Projeto Aplicado I - UniSENAI Santa Catarina\n"
                                 "Otávio Modolon Neto, Thiago Neves Gomes,\nLucas Antunes Severino")

    def executar(self):
        self.raiz.mainloop()


# ---------------------------------------------------------------------
# Modo terminal (testes no VS Code)
# ---------------------------------------------------------------------

def _imprimir_lista(app):
    calibracoes = app.listar()
    if not calibracoes:
        print("Nenhuma calibração gravada.")
        return
    print(f"{'Código':<9} {'TAG':<10} {'Instrumento':<26} {'Execução':<17} "
          f"{'Med.':>4} {'Repr.':>5}  {'Situação':<10} Certificado")
    for c in calibracoes:
        situacao = Medicao.REPROVADO if c["reprovadas"] else Medicao.APROVADO
        print(f"{c['codigo']:<9} {(c['tag'] or '-'):<10} {c['denominacao'][:26]:<26} "
              f"{_data_br(c['data_execucao']):<17} {c['medicoes']:>4} {c['reprovadas']:>5}  "
              f"{situacao:<10} {c['num_certificado'] or 'a emitir'}")


def _imprimir_certificado(cert):
    print(cert.resumo())
    print(f"Arquivo: {cert.arquivo_pdf or cert.arquivo_html}")


def modo_terminal(args):
    app = Aplicacao(args.banco, args.saida)
    if args.novo_banco:
        app.abrir_banco(novo=True).fechar()
        print(f"Banco criado: {app.caminho_banco}")
    if args.importar:
        relatorio = app.importar(args.importar)
        print(relatorio.texto())
        print()
    if args.listar:
        _imprimir_lista(app)
        print()
    if args.emitir:
        _imprimir_certificado(app.emitir_por_codigo(*args.emitir, gerar_pdf=not args.sem_pdf))
        print()
    if args.emitir_todos:
        for c in app.listar():
            _imprimir_certificado(app.emitir(c["instrumento_id"], c["data_execucao"],
                                             gerar_pdf=not args.sem_pdf))
            print()


def main(argv=None):
    # No executável sem console, sys.stdout é None e um print derrubaria o programa.
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")

    parser = argparse.ArgumentParser(description=NOME_APLICACAO)
    parser.add_argument("--banco", help="caminho do certificados.db")
    parser.add_argument("--saida", help="pasta dos certificados emitidos")
    parser.add_argument("--novo-banco", action="store_true", help="recria as tabelas (apaga os dados)")
    parser.add_argument("--importar", metavar="PLANILHA", help="importa a planilha de entrada")
    parser.add_argument("--listar", action="store_true", help="lista as calibrações gravadas")
    parser.add_argument("--emitir", nargs=2, metavar=("CODIGO", "DATA"),
                        help="emite o certificado do instrumento na data AAAA-MM-DD")
    parser.add_argument("--emitir-todos", action="store_true", help="emite todos os certificados")
    parser.add_argument("--sem-pdf", action="store_true", help="gera só o HTML")
    args = parser.parse_args(argv)

    terminal = any((args.novo_banco, args.importar, args.listar, args.emitir, args.emitir_todos))
    try:
        if terminal:
            modo_terminal(args)
            return 0
        try:
            import tkinter  # noqa: F401
        except ImportError:
            print("tkinter não disponível; use as opções de terminal (--help).")
            return 1
        JanelaPrincipal(Aplicacao(args.banco, args.saida)).executar()
        return 0
    except (ErroPlanilha, ErroBanco, ErroValidacao, OSError) as erro:
        print(f"ERRO: {erro}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
