@echo off
REM Reglas de cortafuegos del proyecto (ejecutar CMD COMO ADMINISTRADOR).
REM Uso:  firewall_windows.bat abrir | bloquear | estado | quitar
REM Puertos: UDP 5005 (lecturas), TCP 5006 (eventos/comandos), TCP 8080 (HTTP), TCP 1883 (MQTT)
chcp 65001 >nul
if "%1"=="abrir" goto abrir
if "%1"=="bloquear" goto bloquear
if "%1"=="estado" goto estado
if "%1"=="quitar" goto quitar
echo Uso: %0 abrir ^| bloquear ^| estado ^| quitar
exit /b 1

:abrir
call :quitar_silencioso
netsh advfirewall firewall add rule name="Redes-UDP-5005" dir=in action=allow protocol=UDP localport=5005 profile=private
netsh advfirewall firewall add rule name="Redes-TCP-5006" dir=in action=allow protocol=TCP localport=5006 profile=private
netsh advfirewall firewall add rule name="Redes-HTTP-8080" dir=in action=allow protocol=TCP localport=8080 profile=private
netsh advfirewall firewall add rule name="Redes-MQTT-1883" dir=in action=allow protocol=TCP localport=1883 profile=private
goto estado

:bloquear
call :quitar_silencioso
REM Bloquea TCP 5006 y UDP 5005; el resto se mantiene abierto
netsh advfirewall firewall add rule name="Redes-BLOQUEO-TCP-5006" dir=in action=block protocol=TCP localport=5006
netsh advfirewall firewall add rule name="Redes-BLOQUEO-UDP-5005" dir=in action=block protocol=UDP localport=5005
netsh advfirewall firewall add rule name="Redes-HTTP-8080" dir=in action=allow protocol=TCP localport=8080 profile=private
goto estado

:estado
netsh advfirewall firewall show rule name=all | findstr /R /C:"Redes-"
exit /b 0

:quitar
call :quitar_silencioso
echo Reglas Redes-* eliminadas.
exit /b 0

:quitar_silencioso
for %%R in (Redes-UDP-5005 Redes-TCP-5006 Redes-HTTP-8080 Redes-MQTT-1883 Redes-BLOQUEO-TCP-5006 Redes-BLOQUEO-UDP-5005) do netsh advfirewall firewall delete rule name="%%R" >nul 2>&1
exit /b 0
