#!/bin/sh
# Equivalente Linux (como root). Uso: ./firewall_linux.sh bloquear | abrir | estado
case "$1" in
  bloquear) iptables -A INPUT -p tcp --dport 5006 -j DROP; iptables -A INPUT -p udp --dport 5005 -j DROP ;;
  abrir)    iptables -D INPUT -p tcp --dport 5006 -j DROP; iptables -D INPUT -p udp --dport 5005 -j DROP ;;
  estado)   iptables -L INPUT -n --line-numbers ;;
  *) echo "Uso: $0 bloquear|abrir|estado" ;;
esac
