@echo off
REM =====================================================================
REM Projeto Aplicado I - UniSENAI Santa Catarina - AV 04
REM Geracao do executavel Schulz_Calibracao.exe (PyInstaller)
REM Grupo: Otavio Modolon Neto, Thiago Neves Gomes, Lucas Antunes Severino
REM
REM Uso: dois cliques neste arquivo, na pasta do repositorio.
REM Requisito: Python 3.8 ou superior instalado no Windows.
REM =====================================================================
setlocal
cd /d "%~dp0"

echo.
echo === 1/5 Localizando o Python ===
set "PY="
where python >nul 2>nul && set "PY=python"
if not defined PY (where py >nul 2>nul && set "PY=py")
if not defined PY (
    echo Python nao encontrado. Instale pelo python.org marcando "Add python.exe to PATH".
    goto erro
)
%PY% --version

echo.
echo === 2/5 Instalando o PyInstaller ===
%PY% -m pip install --upgrade pyinstaller > build_log.txt 2>&1 || goto erro_log

echo.
echo === 3/5 Gerando o executavel (pode levar alguns minutos) ===
%PY% -m PyInstaller --noconfirm --clean --onefile --windowed ^
    --name Schulz_Calibracao ^
    --hidden-import 04_classes ^
    --add-data "03_banco.sql;." ^
    --add-data "04_classes.py;." ^
    07_gerador_certificado.py >> build_log.txt 2>&1 || goto erro_log

if not exist "executavel" mkdir "executavel"
copy /y "dist\Schulz_Calibracao.exe" "executavel\" >nul || goto erro
copy /y "planilhas_teste\planilha_entrada_exemplo.xlsx" "executavel\" >nul

echo.
echo === 4/5 Testando o executavel com a planilha de exemplo ===
if exist "executavel\teste_build" rmdir /s /q "executavel\teste_build"
start "" /wait "executavel\Schulz_Calibracao.exe" --banco "executavel\teste_build\certificados_teste.db" --saida "executavel\teste_build" --novo-banco --importar "executavel\planilha_entrada_exemplo.xlsx" --emitir-todos

(
    echo EVIDENCIA DE BUILD - Schulz_Calibracao.exe
    echo Data: %DATE% %TIME%
    echo Computador: %COMPUTERNAME%
    %PY% --version
    %PY% -m PyInstaller --version
    echo.
    echo Executavel gerado:
    dir "executavel\Schulz_Calibracao.exe" | find "Schulz_Calibracao.exe"
    echo.
    echo Arquivos emitidos pelo executavel no teste:
    dir /b "executavel\teste_build"
) > "executavel\evidencia_build.txt"
type "executavel\evidencia_build.txt"
if not exist "executavel\teste_build\Certificado_00091-2026_7031208.html" (
    echo O executavel foi gerado, mas o teste nao emitiu os certificados.
    goto erro
)

echo.
echo === 5/5 Montando o ZIP da entrega ===
powershell -NoProfile -Command "$ErrorActionPreference='Stop'; $d='Entrega_04_PA_I'; if (Test-Path $d) {Remove-Item $d -Recurse -Force}; New-Item -ItemType Directory $d | Out-Null; Copy-Item 'Entrega_04_PA_I.pdf','link_repositorio.txt' $d; Copy-Item 'executavel' (Join-Path $d 'executavel') -Recurse; Copy-Item 'resultados_testes' (Join-Path $d 'resultados_testes') -Recurse; Compress-Archive -Path (Join-Path $d '*') -DestinationPath 'Entrega_04_PA_I.zip' -Force; Remove-Item $d -Recurse -Force" || goto erro

echo.
echo Pronto.
echo   Executavel: executavel\Schulz_Calibracao.exe
echo   ZIP para o AVA: Entrega_04_PA_I.zip
echo.
pause
exit /b 0

:erro_log
echo.
echo Falha. Ultimas linhas do build_log.txt:
powershell -NoProfile -Command "Get-Content build_log.txt -Tail 25"
:erro
echo.
echo A geracao nao terminou. Veja as mensagens acima.
pause
exit /b 1
