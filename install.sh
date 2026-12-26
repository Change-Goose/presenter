#!/bin/bash

echo "Nice"
echo "You are Cool"
echo "because you not only use,you host presenter"

echo "we install now the requirements"

sudo apt update

sudo apt install python3 -y
sudo apt install ca-certificates -y
sudo apt install openssl -y
sudo apt install certbot -y
sudo apt install wget -y
sudo apt install python3-matrix-nio -y

echo "that was all requirements"
echo "now we make folders"

sudo mkdir -p /.presenter
cd /.presenter
sudo mkdir -p ./legal
sudo mkdir -p ./web
sudo mkdir -p ./projects

echo "now we download files with wget"
sudo wget -O configurate.py https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/configurate.py
sudo wget -O feed.py https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/feed.py
sudo wget -O GitHub.png https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/GitHub.png
sudo wget -O icon.png https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/icon.png
sudo wget -O matrix.py https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/matrix.py
sudo wget -O matrix_setup.py https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/matrix_setup.py
sudo wget -O odp.py https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/odp.py
sudo wget -O praesi.py https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/praesi.py
sudo wget -O updater.py https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/updater.py
sudo wget -O UPDATES.md https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/UPDATES.md
sudo wget -O version.txt https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/version.txt
sudo wget -O wake.html https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/wake.html
sudo wget wake.json https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/wake.json
sudo wget tls.json https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/tls.json

echo "we downloade more files"
