# Projeto Aplicado I — Automação da Emissão de Certificados de Calibração

Aplicação para a automação da emissão de certificados de calibração do laboratório de metrologia da **Schulz S.A.**, desenvolvida na unidade curricular Projeto Aplicado I do Centro Universitário UniSENAI Santa Catarina. O repositório reúne as quatro entregas: levantamento e regras de higienização (AV 01), banco SQLite (AV 02), classes em Python (AV 03) e o MVP final com ingestão de planilhas, emissão de certificados e executável para Windows (AV 04).

**Grupo:** Otávio Modolon Neto, Thiago Neves Gomes, Lucas Antunes Severino
**Docentes:** Prof. MSc. Hugo Menezes Barra e Prof. Rodrigo Losina

## O problema

O laboratório executa entre 600 e 700 calibrações por mês. A máquina de medição grava o resultado em TXT, o cadastro do instrumento fica no software de gestão, e a ponte entre as duas fontes é uma planilha de onze abas preenchida à mão por um segundo metrologista.

O levantamento da Entrega 01 catalogou 34 anomalias nesse processo, 18 delas de severidade alta, concentradas em três frentes: a forma de representar dado ausente, a divergência de identificadores entre as fontes e as fórmulas incorretas dentro da planilha. Este banco substitui a planilha como lugar de guardar o dado.

## Estrutura do banco

Três tabelas, conforme o roteiro da entrega:

| Tabela | O que guarda |
|---|---|
| `tecnico` | Pessoas e setores que participam da calibração — executante, solicitante e signatário, distinguidos pela coluna `funcao`. Identificação pela matrícula, não pelo nome. |
| `equipamento` | Instrumento calibrado e padrão de calibração, separados pela coluna `tipo`. O padrão guarda as próprias datas de calibração, o que permite verificar a vigência por consulta. |
| `medicao` | Uma linha por característica e por execução, com valor nominal, tolerâncias, valor medido, erro e status. Quatro chaves estrangeiras ligam a medição ao instrumento, ao padrão, ao executante e ao solicitante. |

Gravar o resultado como linha, e não como coluna, remove dois limites da planilha atual: o de 35 características por calibração e o de duas execuções por característica.

## Arquivos

| Arquivo | Conteúdo |
|---|---|
| `01_estrutura.md` | Organização dos dados e justificativa da não duplicação |
| `02_dicionario.md` | Dicionário de dados com 34 campos nas três tabelas |
| `03_banco.sql` | Script DDL executável em SQLite |
| `Entrega_02_PA_I.pdf` | Documento explicativo da AV 02 |
| `04_classes.py` | AV 03: classes `Tecnico`, `Equipamento`, `Medicao` e `BancoDados` em Python |
| `05_main.py` | AV 03: script de demonstração do MVP com INSERT, SELECT com JOIN e UPDATE |
| `06_mvp_parte1.md` | AV 03: documentação técnica do MVP, Parte 1 |
| `Entrega_03_PA_I.pdf` | Documento explicativo da AV 03 |
| `07_gerador_certificado.py` | AV 04: ingestão da planilha (ETL), higienização, emissão do certificado e interface de operação |
| `08_mvp_final_manual.md` | AV 04: arquitetura final, guia de build, manual do usuário, plano de testes e conclusões |
| `build_exe.bat` | AV 04: gera o `Schulz_Calibracao.exe`, testa e monta o ZIP da entrega |
| `planilhas_teste/` | AV 04: planilha de entrada usada nos testes |
| `resultados_testes/` | AV 04: certificados emitidos e saída dos casos de teste |
| `imagens/` | AV 04: figuras do manual |
| `Entrega_04_PA_I.pdf` | Documento consolidado da AV 04 |

## MVP, Parte 1 (AV 03)

As classes em Python ligam o banco às regras de negócio: o status de cada característica (APROVADO ou REPROVADO) é calculado pela classe `Medicao` a partir das tolerâncias, e a medição só é gravada se o padrão estiver com a calibração em dia. Para rodar a demonstração, com Python 3.8 ou superior:

```bash
python 05_main.py
```

O script cria o `certificados.db`, grava os dados de teste, exibe o relatório de calibração no terminal e mostra os registros inválidos sendo recusados. Detalhes no `06_mvp_parte1.md`.

## MVP final (AV 04)

O `07_gerador_certificado.py` junta as entregas anteriores em uma aplicação: lê a planilha de entrada (abas Tecnicos, Equipamentos e Medicoes), aplica as regras de higienização da AV 01, grava no SQLite com as classes da AV 03, consulta a calibração com JOIN e emite o certificado em HTML e PDF com o resultado APROVADO ou REPROVADO. Só usa a biblioteca padrão do Python.

Abrir a janela de operação:

```bash
python 07_gerador_certificado.py
```

Testar pelo terminal:

```bash
python 07_gerador_certificado.py --novo-banco --importar planilhas_teste/planilha_entrada_exemplo.xlsx --listar
python 07_gerador_certificado.py --emitir 7031208 2026-08-13
python 07_gerador_certificado.py --emitir-todos
```

Gerar o executável no Windows: dois cliques em `build_exe.bat`. O resultado fica em `executavel/Schulz_Calibracao.exe`. Guia completo e manual do usuário no `08_mvp_final_manual.md`.

## Criar só o banco (AV 02)

Com o SQLite instalado, na pasta do repositório:

```bash
sqlite3 certificados.db < 03_banco.sql
```

Para conferir as tabelas criadas:

```bash
sqlite3 certificados.db ".tables"
```

O script começa com `PRAGMA foreign_keys = ON`, necessário porque o SQLite não aplica chave estrangeira por padrão. Esse comando vale por conexão, então a aplicação que for usar o banco precisa executá-lo também.

Os comandos `DROP TABLE IF EXISTS` no início permitem reexecutar o script sobre um banco já criado. **Isso apaga os dados existentes.**

## Verificação

O script foi executado e o banco submetido a seis testes:

| Nº | Teste | Resultado |
|---|---|---|
| T01 | Executar o script em banco vazio | Três tabelas criadas |
| T02 | Medição apontando para equipamento e técnico inexistentes | Recusada |
| T03 | Mesma característica duas vezes na mesma execução | Recusada |
| T04 | Status fora da lista prevista | Recusado |
| T05 | Equipamento com código já existente | Recusado |
| T06 | Terceira execução da mesma característica | Aceita |

## Limitações

Com três tabelas, o número do certificado, a data de execução e a temperatura são dados do evento da calibração, mas ficam repetidos em todas as linhas da mesma calibração. No modelo relacional completo esses campos pertencem a uma entidade `CALIBRACAO` própria, e a separação está prevista para a implementação final do sistema.

O MVP lê a planilha de entrada padronizada; a leitura direta do relatório TXT da máquina de medição e o cálculo da incerteza expandida (U e k) ficam para uma próxima etapa. Detalhes na seção 6 do `08_mvp_final_manual.md`.
