@echo off
rem Un seul fichier a lancer : il cherche Python, puis ouvre le menu de lancer.py.
rem Avec des mots apres le nom, il va droit au but :
rem   LANCER.bat tout              toute la bibliotheque
rem   LANCER.bat tout 146 658      ces numeros du Pokedex seulement
rem   LANCER.bat voir              la visionneuse
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set "PY="
py -3 --version >nul 2>&1 && set "PY=py -3"
if not defined PY (
  python --version >nul 2>&1 && set "PY=python"
)
if not defined PY (
  echo Python 3 introuvable. Installe-le depuis python.org en cochant
  echo "Add python.exe to PATH", puis relance ce fichier.
  pause
  exit /b 1
)
%PY% "%~dp0lancer.py" %*
set "CODE=%errorlevel%"
pause
exit /b %CODE%
