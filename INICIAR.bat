@echo off
chcp 65001 >nul
title Mosaicos S2GM
cd /d "%~dp0"
python app.py
if errorlevel 1 pause
