@echo off
REM Monitoreo de conexiones y puertos del proyecto (CMD normal).
chcp 65001 >nul
echo === Puertos en escucha del proyecto ===
netstat -ano | findstr /R /C:":5005 " /C:":5006 " /C:":8080 " /C:":1883 "
echo.
echo === Conexiones TCP establecidas ===
netstat -ano -p tcp | findstr ESTABLISHED | findstr /R /C:":5006" /C:":8080" /C:":1883"
echo.
echo === Estadisticas por protocolo ===
netstat -s -p udp
echo.
echo === Proceso dueno de cada puerto (use el PID de arriba) ===
echo tasklist /FI "PID eq NUMERO"
