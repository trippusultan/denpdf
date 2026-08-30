@echo off
echo [denpdf] stopping services...
taskkill /FI "WINDOWTITLE eq denpdf-pg" /T /F >nul 2>&1
taskkill /FI "WINDOWTITLE eq denpdf-engine" /T /F >nul 2>&1
taskkill /FI "WINDOWTITLE eq denpdf-studio" /T /F >nul 2>&1
echo [denpdf] done
