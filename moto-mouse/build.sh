#!/bin/sh
# Builds MotoMouse.exe with Mono, and puts it in Moto-Mouse.zip with what it needs
set -e
cd "$(dirname "$0")"
out=$(mktemp -d)
mkdir "$out/Moto Mouse"
mcs -langversion:5 -sdk:4.8-api -optimize -target:winexe -win32icon:icon.ico -r:System.Windows.Forms.dll -r:System.Drawing.dll -out:"$out/Moto Mouse/MotoMouse.exe" MotoMouse.cs
cp phone-relay.jar README.md "$out/Moto Mouse/"
python3 -c "import shutil, sys; shutil.make_archive('Moto-Mouse', 'zip', sys.argv[1], 'Moto Mouse')" "$out"
