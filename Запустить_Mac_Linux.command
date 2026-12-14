#!/bin/bash
cd "$(dirname "$0")"
if command -v python3 >/dev/null 2>&1; then
    python3 OfficeLibrary.pyw
else
    echo "Установите Python 3 с https://www.python.org/downloads/"
    read -p "Нажмите Enter..."
fi
