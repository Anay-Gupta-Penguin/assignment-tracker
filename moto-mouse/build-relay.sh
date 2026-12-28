#!/bin/sh
# Builds phone-relay.jar from PhoneRelay.java. Needs a JDK and Android's dx (dalvik-exchange on Ubuntu).
set -e
cd "$(dirname "$0")"
out=$(mktemp -d)
javac --release 8 -Xlint:-options -d "$out" PhoneRelay.java
(cd "$out" && dalvik-exchange --dex --output=classes.dex *.class && jar cfM relay.jar classes.dex)
mv "$out/relay.jar" phone-relay.jar
rm -r "$out"
